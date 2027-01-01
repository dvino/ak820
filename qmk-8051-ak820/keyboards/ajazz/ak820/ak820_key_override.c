// SPDX-License-Identifier: GPL-2.0-or-later
#include "quantum.h"
#include "ak820_key_override.h"
#include "dynamic_keymap.h"

#define NONE 255
#define ENABLED 0x80
#define ACTIVATIONS 7
/* Only validated, active triggers need an XRAM cache. After the page
 * flush, all other fields are read directly from the same CODE address
 * as ak820_flash_read(). A fault on any page invalidates the cache. */
static uint8_t triggers[VIAL_KEY_OVERRIDE_ENTRIES];
#ifdef __SDCC_mcs51
#    include "ak820_extensions.h"
#    include "ak820_tapping.h"
#    include "ak820_nvm.h"
#    define KO_MEMORY __code
#    define entries ((const __code vial_key_override_entry_t *)(AK820_NVM_BASE + AK820_KEY_OVERRIDE_ADDR))
#else
#    define KO_MEMORY
static vial_key_override_entry_t entries[VIAL_KEY_OVERRIDE_ENTRIES];
#endif
uint8_t ak820_override_source = NONE;
static uint8_t trigger, active = NONE;
/* This engine never dispatches records, reports or callbacks. Helpers share
 * one synchronous context instead of model-large parameter spill slots. */
static uint8_t current_mods, current_layer;
#if defined(__SDCC_mcs51)
static __bit enabled = true, blocked, hidden;
#else
static bool enabled = true, blocked, hidden;
#endif

/* Inline this tiny predicate: a model-large helper spills its argument and
 * saves registers at each of the three call sites. */
#define basic(key) ((key) >= KC_A && (key) <= KC_EXSEL)
/* Validator inputs are bytes; do not use this for the 16-bit event key. */
#define basic_byte(key) ((uint8_t)((key) - KC_A) <= (KC_EXSEL - KC_A))
ak820_key_override_result_t ak820_key_override_valid(const vial_key_override_entry_t AK820_STATE_MEM *e) {
    const uint8_t AK820_STATE_MEM *bytes = (const uint8_t AK820_STATE_MEM *)e;
    /* Vial sends the entire row at each edit, including an empty trigger,
     * no selected activations and all 16 layer bits. Keep intermediate rows
     * readable; only a usable trigger with an active layer can own a key. */
    if (bytes[1] || (bytes[0] && !basic_byte(bytes[0])) || (bytes[9] & 0x40)) return false;
    /* A modifier usage contributes a bit alongside the optional QK_MODS prefix. */
    if ((bytes[2] & 0xf8) == 0xe0) return bytes[3] < 32 && bytes[3] != 16;
    if (bytes[2] | bytes[3])
        return bytes[3] < 32 && (basic_byte(bytes[2]) || (!bytes[2] && (bytes[3] & 15)));
    return true;
}
/* A mask containing both sides means either side, as in upstream QMK. */
#ifdef __SDCC_mcs51
/* DPL = validated index. Carry = eligible. Preserve all bank registers.
 * Fold left and right nibbles after masking, so requiring both sides
 * of one modifier still means either side. */
_Static_assert(offsetof(vial_key_override_entry_t, layers) == 4, "override layer offset");
static ak820_key_override_result_t eligible(uint8_t index) __naked {
    index;
    __asm
        mov a,dpl
        mov b,#10
        mul ab
        add a,#0x18
        push ar1
        push ar4
        mov r1,a
        mov dptr,#_current_layer
        movx a,@dptr
        cjne a,#6,00001$
    00001$:
        jnc 00007$
        inc a
        mov b,a
        mov dptr,#_current_mods
        movx a,@dptr
        mov r4,a
        mov dpl,r1
        mov dph,#0xde
        mov a,#4
        movc a,@a+dptr
        sjmp 00003$
    00002$:
        rr a
    00003$:
        djnz b,00002$
        jnb acc.0,00007$
        mov a,#7
        movc a,@a+dptr
        anl a,r4
        jnz 00007$
        mov a,#6
        movc a,@a+dptr
        jz 00006$
        mov r1,a
        mov a,#9
        movc a,@a+dptr
        jnb acc.3,00004$
        mov a,r1
        anl a,r4
        jnz 00006$
        sjmp 00007$
    00004$:
        mov a,r1
        anl a,r4
        mov r4,a
        swap a
        orl a,r4
        mov r4,a
        mov a,r1
        swap a
        orl a,r1
        xrl a,r4
        jnz 00007$
    00006$:
        setb c
        sjmp 00008$
    00007$:
        clr c
    00008$:
        pop ar4
        pop ar1
        ret
    __endasm;
}
#else
static ak820_key_override_result_t eligible(uint8_t index) {
    const vial_key_override_entry_t KO_MEMORY *e = &entries[index];
    uint8_t low = e->trigger_mods & 15, high = e->trigger_mods >> 4;
    if (current_layer >= 6 || !(((uint8_t)e->layers >> current_layer) & 1u) ||
        (current_mods & e->negative_mod_mask)) return false;
    if (e->options & 8) return !(low | high) || (current_mods & e->trigger_mods);
    return ((current_mods & low) | ((current_mods >> 4) & high)) == (low | high);
}
#endif
#ifdef __SDCC_mcs51
/* Called from the edge path with bank registers live. */
static void deactivate(void) __naked {
    __asm
        mov dptr,#_active
        movx a,@dptr
        cjne a,#0xff,00001$
        ret
    00001$:
        mov b,#10
        mul ab
        mov dptr,#0xde21
        movc a,@a+dptr
        jnb acc.4,00002$
        setb _hidden
    00002$:
        mov dptr,#_active
        mov a,#0xff
        movx @dptr,a
        ret
    __endasm;
}
#else
static void deactivate(void) {
    if (active != NONE && (entries[active].options & 16)) hidden = true;
    active = NONE;
}
#endif
void ak820_key_override_cancel(void) {
    ak820_override_source = active = NONE;
    current_mods = 0;
    blocked = hidden = false;
}
/* Tap Dance shares a flash page with the first four rules. Even a write
 * to another module can invalidate the rows read directly from CODE.
 * Drop the replacement immediately. Consume the original release, if any,
 * without projecting an unrequested trigger or releasing another owner. */
#ifdef __SDCC_mcs51
__bit ak820_override_report_due;
#endif
void ak820_key_override_storage_fault(void) {
#ifdef __SDCC_mcs51
    if (ak820_override_source != NONE) ak820_override_report_due = true;
#endif
    active = NONE;
    hidden = true;
    for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) triggers[i] = 0;
}
void ak820_key_override_reload(void) {
    ak820_key_override_cancel();
    for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) {
#ifdef __SDCC_mcs51
        static vial_key_override_entry_t row;
        triggers[i] = 0;
        if (!ak820_nvm_ok()) continue;
#else
#    define row entries[i]
        triggers[i] = 0;
#endif
        /* The compact getter zeroes malformed stored rows. */
        if (!dynamic_keymap_get_key_override(i, &row) && (row.options & ENABLED) &&
            (row.options & ACTIVATIONS) && ((uint8_t)row.layers & 0x3f)) triggers[i] = row.trigger;
#ifndef __SDCC_mcs51
#    undef row
#endif
    }
}
#ifdef __SDCC_mcs51
/* All eight rows fit in one CODE page. R0 indexes the trigger cache,
 * R2/R3 hold modifier press/release edges, R5 is zero on a trigger press.
 * eligible() preserves all eight registers and returns its result in carry. */
_Static_assert(AK820_NVM_BASE + AK820_KEY_OVERRIDE_ADDR == 0xde18 &&
               VIAL_KEY_OVERRIDE_ENTRIES == 8 && sizeof(vial_key_override_entry_t) == 10 &&
               offsetof(vial_key_override_entry_t, trigger_mods) == 6 &&
               offsetof(vial_key_override_entry_t, negative_mod_mask) == 7 &&
               offsetof(vial_key_override_entry_t, options) == 9, "override activation layout");
static void activate(uint8_t changed) __naked {
    changed;
    __asm
        jnb _enabled,00000$
        jb _blocked,00000$
        jnb _hidden,00010$
    00000$:
        ret
    00010$:
        mov b,dpl
        mov dptr,#_ak820_override_source
        movx a,@dptr
        cjne a,#0xff,00001$
        ret
    00001$:
        mov dptr,#_active
        movx a,@dptr
        cjne a,#0xff,00000$
        mov a,b
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        push ar5
        mov r5,a
        mov dptr,#_current_mods
        movx a,@dptr
        anl a,r5
        mov r2,a
        xrl a,r5
        mov r3,a
        mov dptr,#_trigger
        movx a,@dptr
        mov r1,a
        mov r0,#0
    00002$:
        mov a,r0
        add a,#_triggers
        mov dpl,a
        clr a
        addc a,#(_triggers >> 8)
        mov dph,a
        movx a,@dptr
        cjne a,ar1,00007$
        mov a,r0
        mov b,#10
        mul ab
        add a,#0x18
        mov dpl,a
        mov dph,#0xde
        mov a,#9
        movc a,@a+dptr
        mov b,a
        mov a,r5
        jnz 00003$
        jnb b.0,00007$
        sjmp 00006$
    00003$:
        jnb b.1,00004$
        mov a,#6
        movc a,@a+dptr
        anl a,r2
        jnz 00006$
    00004$:
        jnb b.2,00007$
        mov a,#7
        movc a,@a+dptr
        anl a,r3
        jz 00007$
    00006$:
        mov dpl,r0
        lcall _eligible
        jnc 00007$
        mov dptr,#_active
        mov a,r0
        movx @dptr,a
        sjmp 00008$
    00007$:
        inc r0
        cjne r0,#8,00002$
    00008$:
        pop ar5
        pop ar4
        pop ar3
        pop ar2
        pop ar1
        pop ar0
        ret
    __endasm;
}
#else
static void activate(uint8_t changed) {
    if (!enabled || ak820_override_source == NONE || blocked || hidden || active != NONE) return;
    for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) {
        const vial_key_override_entry_t KO_MEMORY *e = &entries[i];
        if (triggers[i] == trigger && (!changed ? (e->options & 1) :
            (((e->options & 2) && (e->trigger_mods & current_mods & changed)) ||
             ((e->options & 4) && (e->negative_mod_mask & changed & ~current_mods)))) && eligible(i)) {
            active = i;
            return;
        }
    }
}
#endif
#ifdef __SDCC_mcs51
/* Store the new context before checking the active rule. B carries the XOR
 * of old and new modifiers. No edge can supersede an eligible active rule.
 * All three helpers preserve R0..R7. The inactive path uses no stack. */
void ak820_key_override_sync(uint8_t mods, uint8_t layer) __naked {
    mods; layer;
    __asm
        mov b,dpl
        mov dptr,#_current_mods
        movx a,@dptr
        xrl a,b
        xch a,b
        movx @dptr,a
        mov dptr,#_ak820_key_override_sync_PARM_2
        movx a,@dptr
        mov dptr,#_current_layer
        movx @dptr,a
        mov dptr,#_active
        movx a,@dptr
        cjne a,#0xff,00002$
    00001$:
        mov a,b
        jz 00004$
        mov dpl,a
        ljmp _activate
    00002$:
        push b
        mov dpl,a
        lcall _eligible
        jc 00003$
        lcall _deactivate
        pop b
        sjmp 00001$
    00003$:
        pop b
    00004$:
        ret
    __endasm;
}
#else
void ak820_key_override_sync(uint8_t mods, uint8_t layer) {
    uint8_t changed = current_mods ^ mods;
    current_mods = mods; current_layer = layer;
    if (active != NONE && !eligible(active)) deactivate();
    /* Layer changes can deactivate a rule, but only a modifier edge
     * can activate another one in the absence of a trigger press. */
    if (changed) activate(changed);
}
#endif
ak820_key_override_result_t ak820_key_override_process(keyrecord_t AK820_STATE_MEM *record, uint8_t mods, uint8_t layer) {
    uint16_t key;
    uint8_t id;
    ak820_key_override_sync(mods, layer);
    key = record->keycode;
    if (key >= QK_KEY_OVERRIDE_TOGGLE && key <= QK_KEY_OVERRIDE_OFF) {
        if (record->event.pressed) {
            if (key == QK_KEY_OVERRIDE_ON) enabled = true;
            else if (key == QK_KEY_OVERRIDE_OFF) enabled = false;
            else enabled = !enabled;
            if (!enabled) { deactivate(); blocked = true; }
        }
        return false;
    }
#ifdef __SDCC_mcs51
    id = ak820_tapping_source_ptr(&record->event.key);
    if (id == NONE) return true;
#else
    if (record->event.key.row < MATRIX_ROWS && record->event.key.col < MATRIX_COLS)
        id = record->event.key.row * MATRIX_COLS + record->event.key.col;
    else if (!record->event.key.col && (record->event.key.row == 253 || record->event.key.row == 252))
        id = MATRIX_ROWS * MATRIX_COLS + 253 - record->event.key.row;
    else return true;
#endif
    if (ak820_override_source == id) {
        if (!record->event.pressed) ak820_key_override_cancel();
        return false;
    }
    if (!record->event.pressed) return true;
    if (active != NONE && !(entries[active].options & 32) && !(key >= KC_LEFT_CTRL && key <= KC_RIGHT_GUI)) {
        deactivate(); blocked = true;
    }
    if (ak820_override_source != NONE || !enabled || !basic(key)) return true;
    for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) {
        if (triggers[i] == (uint8_t)key) {
            ak820_override_source = id; trigger = key; hidden = blocked = false;
            activate(0);
            return false;
        }
    }
    return true;
}
uint8_t ak820_key_override_key(void) {
    if (ak820_override_source == NONE || hidden) return 0;
    if (active == NONE) return trigger;
    uint8_t key = (uint8_t)entries[active].replacement;
    return key < KC_LEFT_CTRL ? key : 0;
}
uint8_t ak820_key_override_mods(uint8_t mods) {
    uint8_t replacement;
    if (active == NONE) return mods;
    uint16_t code = entries[active].replacement;
    replacement = code >> 8;
    if (replacement & 16) replacement = (replacement & 15) << 4;
    if ((uint8_t)code >= KC_LEFT_CTRL) replacement |= 1u << (code & 7);
    return (mods & ~entries[active].suppressed_mods) | replacement;
}
ak820_key_override_result_t ak820_key_override_enabled(void) { return enabled; }
