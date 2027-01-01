// SPDX-License-Identifier: GPL-2.0-or-later
#include "quantum.h"
#include "ak820_tapping.h"
#ifdef AK820_COMPACT_AUTOSHIFT
#    include "ak820_autoshift.h"
#endif
#ifdef AK820_QMK_SETTINGS
#    include "ak820_settings.h"
#    define AK820_TAPPING_TERM ak820_settings_tapping_term()
#else
#    define AK820_TAPPING_TERM 200
#endif
#include "encoder.h"
#ifdef VIAL_ENABLE
#    include "vial.h"
#endif
#include "dynamic_keymap.h"

#define SOURCES (MATRIX_ROWS * MATRIX_COLS + 2 * NUM_ENCODERS)
#define SOURCE_ACTIVE AK820_SOURCE_ACTIVE
#define SOURCE_BLOCKED AK820_SOURCE_BLOCKED
#define SOURCE_HELD 4
#define SOURCE_ONESHOT 8
#define SOURCE_ONESHOT_USED 16
#define SOURCE_STATE_MASK AK820_SOURCE_FLAGS
_Static_assert(SOURCE_ONESHOT_USED * 2u - 1u == SOURCE_STATE_MASK, "tapping flag mask");
_Static_assert(SOURCE_BLOCKED == (SOURCE_ACTIVE << 1), "cancel active-to-blocked shift");
#define NONE 255
#ifdef AK820_COMPACT_ONESHOT
static ak820_flag_t oneshot_unmarked;
uint8_t ak820_oneshot_mods, ak820_oneshot_consumed;
uint8_t ak820_oneshot_target = NONE;
#endif
_Static_assert(SOURCES < NONE, "tap source index width");
_Static_assert(MAX_LAYER == 6, "tap layer domain");
_Static_assert(QK_MOD_TAP == 0x2000 && QK_LAYER_TAP_MAX == 0x4fff, "dual-role byte namespace");
/* Only one dual-role key can await a decision at a time. */
/* ACTIVE tracks admission until its accepted release. HELD is the resolved
 * dual-role owner. BLOCKED survives cancellation until the physical release.
 * A release clears ACTIVE before downstream hooks; cancellation must not
 * infer a still-pressed source from HELD alone. */
/* Bits 0..4 hold independent tapping flags. Tap Dance uses the high
 * three bits for its latest slot. Both engines run in the foreground. */
#define SOURCE_STATE_BYTES SOURCES
uint8_t ak820_source_state[SOURCE_STATE_BYTES];
#define source_state_get(id) (ak820_source_state[(id)] & SOURCE_STATE_MASK)
#define source_state_set(id, state) (ak820_source_state[(id)] = (ak820_source_state[(id)] & (uint8_t)~SOURCE_STATE_MASK) | ((state) & SOURCE_STATE_MASK))
/* A direct byte keeps the frequent pending-source checks compact. */
#ifdef __SDCC_mcs51
static __data uint8_t pending = NONE;
#else
static uint8_t pending = NONE;
#endif
#ifndef AK820_CLASSIC_INPUT
static uint16_t pending_time, pending_code;
#else
static keyrecord_t dual;
#    define pending_time dual.event.time
#    define pending_code dual.keycode
/* The same uninterrupted physical gesture counts TT, OSL, OSM and quick
 * taps. Source IDs include both encoder directions. Idle ticks expire
 * history, so a 16-bit timer wrap does not resurrect an old gesture. */
static uint8_t recent = NONE, taps;
static uint16_t oneshot_hold_time;
static void oneshot_use_held(void);
static uint16_t recent_time, recent_code;
static uint8_t os_layer_source = NONE, locked_mods;
static uint32_t os_layer_time;
static ak820_flag_t os_layer_used, os_layer_locked, os_disabled;

/* Keep QMK's One Shot enable bit (bit 10) separate from the ten Magic
 * selectors. The compact settings record owns only those selectors. */
void ak820_oneshot_init(void) {
    os_disabled = !(eeprom_read_byte(AK820_OS_FLAGS) & 4);
}

static void clear_os_layer(void) {
    ak820_os_layer = 0;
    os_layer_source = NONE;
    os_layer_locked = false;
    ak820_layer_refresh();
}
static void set_oneshot(bool disable) {
    if (disable == os_disabled || !ak820_nvm_ok()) return;
    uint8_t flags = eeprom_read_byte(AK820_OS_FLAGS);
    eeprom_update_byte(AK820_OS_FLAGS, disable ? flags & ~4u : flags | 4u);
    ak820_nvm_flush();
    if (!ak820_nvm_ok()) return;
    os_disabled = disable;
    if (!disable) return;
    /* Already consumed modifiers belong to the key holding them. Clear
     * only queued/locked owners and let physical holds retire normally. */
    oneshot_use_held();
    if (os_layer_source == NONE) clear_os_layer();
    else os_layer_used = true;
    if (locked_mods | ak820_oneshot_mods) {
        unregister_mods(locked_mods | ak820_oneshot_mods);
        locked_mods = ak820_oneshot_mods = 0;
    }
}
static void save_default_layer(uint8_t mask) {
    if (!ak820_nvm_ok()) return;
    eeconfig_update_default_layer(mask);
    ak820_nvm_flush();
    if (ak820_nvm_ok()) default_layer_set(mask);
}
#ifdef VIAL_ENABLE
/* Only FD 0A/0B with selector 24 or 25 reaches this handler. Preserve
 * every other header bit, including both neighbors of the One Shot bit.
 * GET returns the saved layer even if a DF key changed the live layer. */
#ifdef __SDCC_mcs51
/* Entered after access_field validated FD and the full selector. Use
 * only A/B/DPTR before the normal C calls. R0..R7 are caller-saved.
 * The one-hot check is shared by the read and write paths. */
_Static_assert(vial_qmk_settings_get == 10 && vial_qmk_settings_set == 11 && MAX_LAYER == 6, "header ABI");
extern __xdata uint8_t raw_buffer[32];
int8_t ak820_header_setting(void) __naked {
    __asm
        lcall _ak820_nvm_ok
        mov a,dpl
        jz 00805$
        mov dptr,#(_raw_buffer + 1)
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        xch a,b
        cjne a,#10,00801$
        jnb b.0,00802$
        mov c,_os_disabled
        cpl c
        clr a
        rlc a
        sjmp 00804$
    00801$:
        cjne a,#11,00805$
        jnb _vial_unlocked,00805$
        inc dptr
        inc dptr
        movx a,@dptr
        jnb b.0,00803$
        cjne a,#2,00807$
    00807$:
        jnc 00805$
        xrl a,#1
        mov dpl,a
        lcall _set_oneshot
        sjmp 00806$
    00802$:
        lcall _eeconfig_read_default_layer
        mov a,dpl
        setb b.7
        sjmp 00808$
    00803$:
        clr b.7
    00808$:
        mov dpl,a
        jz 00805$
        anl a,#0xc0
        jnz 00805$
        mov a,dpl
        dec a
        anl a,dpl
        jnz 00805$
        mov a,dpl
        jb b.7,00804$
        lcall _save_default_layer
    00806$:
        lcall _ak820_nvm_ok
        dec dpl
        ret
    00804$:
        mov dptr,#(_raw_buffer + 1)
        movx @dptr,a
        mov dpl,#0
        ret
    00805$:
        mov dpl,#0xff
        ret
    __endasm;
}
#else
int8_t ak820_header_setting(uint8_t AK820_STATE_MEM *packet) {
    if (!ak820_nvm_ok()) return -1;
    bool os = packet[2] == 25;
    bool write = packet[1] == vial_qmk_settings_set;
    if (write && !vial_unlocked) return -1;
    uint8_t value = write ? packet[4] : (os ? !os_disabled : eeconfig_read_default_layer());
    if (os ? value > 1 : (!value || value > 32 || (value & (value - 1)))) return -1;
    if (!write) packet[1] = value;
    else if (os) set_oneshot(!value);
    else save_default_layer(value);
    return ak820_nvm_ok() ? 0 : -1;
}
#endif
#endif
static void toggle_lock(uint8_t mask) {
    if (ak820_os_layer == mask) clear_os_layer();
    if (ak820_locked & mask) layer_and((uint8_t)~mask);
    else {
        ak820_locked |= mask;
        layer_or(mask);
    }
}
#ifdef __SDCC_mcs51
/* DPTR is the keycode. R2 is the source, R3 the pressed flag, R4 the
 * layer mask and R5 the group (8 = LM). The same one-hot loop serves
 * LLCK and layer keycodes. Only leaf settings getters see a live mask.
 * Carry set passes a key through to the ordinary action handler. */
_Static_assert(OS_ON == 0x7c5a && OS_OFF == 0x7c5b && OS_TOGG == 0x7c5c &&
               QK_LAYER_LOCK == 0x7c7b && QK_LAYER_MOD == 0x5000 && QK_TO == 0x5200 &&
               QK_PERSISTENT_DEF_LAYER_MAX == 0x52ff && MAX_LAYER == 6, "layer keycode ranges");
/* A generated control has no physical source to own. Only OS_ON,
 * OS_OFF, OS_TOGG and LLCK may reach this press-only path. Reuse the
 * physical operations without entering the source-indexed layer engine. */
void ak820_gesture_control(uint8_t key) __naked {
    (void)key;
    __asm
        mov a,dpl
        cjne a,#0x7b,00902$
        mov dptr,#_layer_state
        movx a,@dptr
        mov dpl,a
        lcall _biton
        mov b,dpl
        inc b
        clr a
        setb c
    00901$:
        rlc a
        djnz b,00901$
        mov dpl,a
        ljmp _toggle_lock
    00902$:
        add a,#-0x5a
        cjne a,#2,00903$
        mov c,_os_disabled
        cpl c
        clr a
        rlc a
    00903$:
        mov dpl,a
        ljmp _set_oneshot
    __endasm;
}
static ak820_predicate_t layers(uint16_t code, uint8_t id, bool down) __naked {
    (void)code; (void)id; (void)down;
    __asm
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        push ar5
        push ar6
        push ar7
        mov r4,dpl
        mov r5,dph
        mov dptr,#_layers_PARM_2
        movx a,@dptr
        mov r2,a
        mov dptr,#_layers_PARM_3
        movx a,@dptr
        mov r3,a
        cjne r5,#0x7c,00823$
        cjne r4,#0x7b,00821$
        sjmp 00822$
    00821$:
        mov a,r4
        add a,#-0x5a
        add a,#-3
        jc 00825$
    00822$:
        mov a,r3
        jz 00826$
        mov dpl,r4
        lcall _ak820_gesture_control
        sjmp 00826$
    00823$:
        mov a,r4
        rl a
        rl a
        rl a
        anl a,#7
        cjne r5,#0x50,00827$
        mov r5,#8
        sjmp 00829$
    00827$:
        cjne r5,#0x51,00828$
    00826$:
        ljmp 00848$
    00825$:
        ljmp 00849$
    00828$:
        cjne r5,#0x52,00825$
        mov r5,a
        cjne r5,#5,00831$
        sjmp 00825$
    00831$:
        mov a,r4
        anl a,#31
    00829$:
        cjne a,#6,00832$
    00832$:
        jnc 00826$
        inc a
        mov b,a
        clr a
        setb c
    00833$:
        rlc a
        djnz b,00833$
        mov r4,a
        cjne r5,#1,00836$
        sjmp 00837$
    00836$:
        cjne r5,#8,00838$
        sjmp 00837$
    00838$:
        cjne r5,#6,00841$
    00837$:
        mov a,r3
        jz 00839$
        mov dptr,#_ak820_locked
        movx a,@dptr
        anl a,r4
        jz 00839$
        mov a,r2
        add a,#_ak820_source_state
        mov dpl,a
        clr a
        addc a,#(_ak820_source_state >> 8)
        mov dph,a
        mov a,#2
        movx @dptr,a
        mov dpl,r4
        lcall _toggle_lock
        sjmp 00826$
    00839$:
        cjne r5,#6,00825$
        mov dptr,#_ak820_tt_held
        movx a,@dptr
        xrl a,r4
        movx @dptr,a
        mov a,r3
        jnz 00840$
        mov dptr,#_recent
        movx a,@dptr
        xrl a,r2
        jnz 00840$
        push ar4
        lcall _ak820_settings_tapping_toggle
        pop ar4
        mov b,dpl
        mov dptr,#_taps
        movx a,@dptr
        jz 00840$
        cjne a,b,00840$
        clr a
        movx @dptr,a
        mov dpl,r4
        lcall _layer_xor
        ljmp 00848$
    00840$:
        lcall _ak820_layer_refresh
        ljmp 00848$
    00841$:
        cjne r5,#4,00846$
        mov a,r3
        jz 00843$
        mov dptr,#_ak820_os_layer
        jnb _os_layer_locked,00842$
        movx a,@dptr
        xrl a,r4
        jz 00844$
    00842$:
        mov a,r4
        movx @dptr,a
        mov dptr,#_os_layer_source
        mov a,r2
        movx @dptr,a
        mov c,_os_disabled
        mov _os_layer_used,c
        clr _os_layer_locked
        sjmp 00840$
    00843$:
        mov dptr,#_os_layer_source
        movx a,@dptr
        xrl a,r2
        jnz 00848$
        mov a,#255
        movx @dptr,a
        jnb _os_layer_used,00845$
    00844$:
        lcall _clear_os_layer
        sjmp 00848$
    00845$:
        mov dptr,#_recent
        movx a,@dptr
        xrl a,r2
        jnz 00850$
        lcall _ak820_settings_oneshot_toggle
        mov b,dpl
        mov dptr,#_taps
        movx a,@dptr
        cjne a,b,00850$
        anl a,#0xfe
        jz 00850$
        clr a
        movx @dptr,a
        setb _os_layer_locked
        sjmp 00848$
    00850$:
        lcall _timer_read32
        mov r2,dpl
        mov r3,dph
        mov r4,a
        mov dptr,#_os_layer_time
        mov a,r2
        movx @dptr,a
        inc dptr
        mov a,r3
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
        inc dptr
        mov a,r4
        movx @dptr,a
        sjmp 00848$
    00846$:
        mov a,r3
        cjne r5,#7,00847$
        jnz 00848$
        mov dpl,r4
        lcall _save_default_layer
        sjmp 00848$
    00847$:
        cjne r5,#0,00849$
        jz 00849$
        lcall _clear_os_layer
    00849$:
        setb c
        sjmp 00851$
    00848$:
        clr c
    00851$:
        pop ar7
        pop ar6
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
void ak820_gesture_control(uint8_t key) {
    if (key == (uint8_t)QK_LAYER_LOCK) toggle_lock((uint8_t)(1u << get_highest_layer(layer_state)));
    else set_oneshot(key == (uint8_t)OS_TOGG ? !os_disabled : key == (uint8_t)OS_OFF);
}

static ak820_predicate_t layers(uint16_t code, uint8_t id, bool down) {
    uint8_t layer = code & 31;
    if (code >= OS_ON && code <= OS_TOGG) {
        if (down) set_oneshot(code == OS_TOGG ? !os_disabled : code == OS_OFF);
        return false;
    }
    if (code == QK_LAYER_LOCK) {
        if (down) toggle_lock((uint8_t)(1u << get_highest_layer(layer_state)));
        return false;
    }
    if (code < QK_LAYER_MOD || code > QK_PERSISTENT_DEF_LAYER_MAX) return true;
    if (code < QK_TO) layer = (code >> 5) & 15;
    uint8_t group = code < QK_TO ? 8 : (uint8_t)code >> 5;
    if (group == 5) return true; /* OSM encodes a modifier mask in these bits. */
    if (layer >= MAX_LAYER) return false;
    uint8_t mask = (uint8_t)(1u << layer);
    if (group == 8 || group == 1 || group == 6) {
        /* Suppress the matching release only when this press unlocked a
         * layer. Owners acquired before LLCK still retire normally. */
        if (down && (ak820_locked & mask)) {
            ak820_source_state[id] = SOURCE_BLOCKED;
            toggle_lock(mask);
            return false;
        }
        if (group != 6) return true;
        ak820_tt_held ^= mask;
        if (!down && id == recent && taps && taps == ak820_settings_tapping_toggle()) {
            taps = 0;
            layer_xor(mask);
        } else ak820_layer_refresh();
        return false;
    }
    if (group == 4) {
        if (down) {
            if (os_layer_locked && ak820_os_layer == mask) clear_os_layer();
            else {
                ak820_os_layer = mask;
                os_layer_source = id;
                os_layer_used = os_disabled;
                os_layer_locked = false;
                ak820_layer_refresh();
            }
        } else if (id == os_layer_source) {
            os_layer_source = NONE;
            if (os_layer_used) clear_os_layer();
            else if (id == recent && taps > 1 && taps == ak820_settings_oneshot_toggle()) {
                os_layer_locked = true;
                taps = 0;
            } else os_layer_time = timer_read32();
        }
        return false;
    }
    if (group == 7) {
        if (!down) save_default_layer(mask);
        return false;
    }
    if (group == 0 && down) clear_os_layer();
    return true;
}
#endif
#endif




#ifdef __SDCC_mcs51
_Static_assert(MATRIX_ROWS == 16 && MATRIX_COLS == 8 && NUM_ENCODERS == 1, "source geometry");
_Static_assert(KEYLOC_ENCODER_CW == 253 && KEYLOC_ENCODER_CCW == 252, "encoder positions");
_Static_assert(offsetof(keypos_t, col) == 0 && offsetof(keypos_t, row) == 1, "key position layout");
/* DPH:DPL is row:column. Only column zero is valid on encoder rows.
 * Neither entry touches R0..R7. The pointer entry loads the same pair. */
uint8_t ak820_source_id(uint16_t position) __naked {
    position;
    __asm
        mov a,dph
        anl a,#0xf0
        jnz 00001$
        mov a,dpl
        anl a,#0xf8
        jnz 00003$
        mov a,dph
        rl a
        rl a
        rl a
        orl a,dpl
        mov dpl,a
        ret
    00001$:
        mov a,dpl
        jnz 00003$
        mov a,dph
        cjne a,#253,00002$
        mov dpl,#128
        ret
    00002$:
        cjne a,#252,00003$
        mov dpl,#129
        ret
    00003$:
        mov dpl,#255
        ret
    __endasm;
}
uint8_t ak820_tapping_source_ptr(const keypos_t AK820_STATE_MEM *key) __naked {
    key;
    __asm
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov dph,a
        mov dpl,b
        ljmp _ak820_source_id
    __endasm;
}
#    define source_of(key) ak820_tapping_source_ptr(&(key))
#else
uint8_t ak820_source_id(uint16_t position) {
    uint8_t row = position >> 8, col = position;
    if (row < MATRIX_ROWS && col < MATRIX_COLS) return row * MATRIX_COLS + col;
    if (col < NUM_ENCODERS) {
        if (row == KEYLOC_ENCODER_CW) return MATRIX_ROWS * MATRIX_COLS + col;
        if (row == KEYLOC_ENCODER_CCW) return MATRIX_ROWS * MATRIX_COLS + NUM_ENCODERS + col;
    }
    return NONE;
}
#    define source_of(key) ak820_source_id(((uint16_t)(key).row << 8) | (key).col)
#endif
#ifdef AK820_COMPACT_ONESHOT
uint8_t ak820_tapping_source(keypos_t key) { return ak820_source_id(((uint16_t)key.row << 8) | key.col); }
#endif
static void hold(uint16_t code, bool pressed) {
    if (code < QK_LAYER_TAP) {
        uint8_t mods = (code >> 8) & 31;
        if (mods & 16) mods <<= 4;
        if (pressed) register_mods(mods);
        else unregister_mods(mods);
    } else {
        uint8_t layer = (code >> 8) & 15;
        if (pressed) layer_hold_on(layer);
        else layer_hold_off(layer);
    }
}
#ifdef AK820_CLASSIC_INPUT
static void commit_pending(void);
/* Only physical producers enter this queue. A macro can synchronously call
 * action_exec(), but cannot recurse into a matrix scan or an encoder turn.
 * Do not resolve a queued press until the earlier LT has chosen its layer. */
#define WAITING 16u
#define PERMISSIVE 1
#define HOLD_OTHER 2
#define RETRO 4
#define CHORDAL 8
static keyevent_t waiting[WAITING];
static uint8_t head, count, retro = NONE;
static uint16_t flow_time;
static ak820_flag_t flow_valid, may_defer;
#define QUEUED(i) waiting[(uint8_t)((head + (i)) & (WAITING - 1))]
_Static_assert((WAITING & (WAITING - 1)) == 0, "ring capacity");

#ifdef __SDCC_mcs51
/* Read each event once. R0:R1 hold its address, then the event time;
 * R2 is the source, R3 the edge, R4:R5 the keycode and R6:R7 the term.
 * The two word getters and the source decoder preserve all eight registers,
 * as does get_mods under the board's callee-saves contract. Flow Tap is
 * observed only on presses. Expiry at 500 ms is handled in before(). */
_Static_assert(offsetof(keyrecord_t, keycode) == 7 && offsetof(keyevent_t, type) == 4 && TICK_EVENT == 0, "gesture ABI");
_Static_assert(QK_ONE_SHOT_LAYER == 0x5280 && QK_LAYER_TAP_TOGGLE_MAX == 0x52df, "gesture keycodes");
_Static_assert(KC_A == 4 && KC_Z == 29 && KC_SPACE == 44 && KC_SEMICOLON == 51 &&
               KC_COMMA == 54 && KC_SLASH == 56, "Flow Tap usages");
_Static_assert(KC_LCTL == 0xe0 && KC_RGUI == 0xe7 && QK_MOMENTARY == 0x5220 &&
               QK_TRI_LAYER_LOWER == 0x7c77 && QK_TRI_LAYER_UPPER == 0x7c78 &&
               SOURCE_HELD == 4, "Flow Tap release filter");
static ak820_flag_t flow_tap;
static uint8_t prepare_gesture(const keyrecord_t AK820_STATE_MEM *record) __naked {
    record;
    __asm
        push ar0
        push ar1
        push ar3
        push ar4
        push ar5
        mov r0,dpl
        mov r1,dph
        inc dptr
        inc dptr
        inc dptr
        inc dptr
        movx a,@dptr
        jz 00001$
        inc dptr
        movx a,@dptr
        mov r3,a
        inc dptr
        inc dptr
        movx a,@dptr
        mov r4,a
        inc dptr
        movx a,@dptr
        mov r5,a
        lcall _ak820_settings_flow_tap_term
        mov a,dpl
        orl a,dph
        jnz 00002$
        mov a,r5
        add a,#0xe0
        jc 00002$
    00001$:
        mov dpl,#255
        ljmp 00030$
    00002$:
        push ar2
        push ar6
        push ar7
        mov r6,dpl
        mov r7,dph
        mov dpl,r0
        mov dph,r1
        lcall _ak820_tapping_source_ptr
        mov a,dpl
        cjne a,#255,00003$
        ljmp 00020$
    00003$:
        mov r2,a
        mov dpl,r0
        mov dph,r1
        inc dptr
        inc dptr
        movx a,@dptr
        mov r0,a
        inc dptr
        movx a,@dptr
        mov r1,a
        clr _flow_tap
        mov a,r6
        orl a,r7
        jnz 00021$
        ljmp 00009$
    00021$:
        ; A modifier or held layer release does not end a typing streak.
        ; Ignore it without refreshing the previous typing timestamp.
        mov a,r3
        jnz 00027$
        mov a,r5
        jnz 00022$
        mov a,r4
        anl a,#0xf8
        cjne a,#0xe0,00027$
        sjmp 00026$
    00022$:
        cjne a,#0x52,00023$
        mov a,r4
        anl a,#0xe0
        cjne a,#0x20,00028$
        sjmp 00026$
    00028$:
        add a,#-128
        jnc 00027$
        add a,#-96
        jnc 00026$
        sjmp 00027$
    00023$:
        cjne a,#0x7c,00024$
        mov a,r4
        add a,#-119
        add a,#-2
        jnc 00026$
        sjmp 00027$
    00024$:
        add a,#-32
        jc 00025$
        mov a,r4
        jz 00026$
        sjmp 00027$
    00025$:
        add a,#-48
        jc 00027$
        mov a,r2
        add a,#_ak820_source_state
        mov dpl,a
        clr a
        addc a,#(_ak820_source_state >> 8)
        mov dph,a
        movx a,@dptr
        jnb acc.2,00027$
    00026$:
        ljmp 00019$
    00027$:
        mov a,r5
        add a,#0xb0
        jc 00009$
        mov a,r4
        add a,#-4
        jnc 00009$
        add a,#-26
        jnc 00007$
        mov a,r4
        cjne a,#44,00004$
        sjmp 00007$
    00004$:
        cjne a,#51,00005$
        sjmp 00007$
    00005$:
        add a,#-54
        jnc 00009$
        add a,#-3
        jc 00009$
    00007$:
        ; Replace the timestamp while forming the unsigned interval.
        mov dptr,#_flow_time
        movx a,@dptr
        mov b,a
        mov a,r0
        movx @dptr,a
        clr c
        subb a,b
        push acc
        inc dptr
        movx a,@dptr
        mov b,a
        mov a,r1
        movx @dptr,a
        subb a,b
        mov b,a
        pop acc
        clr c
        subb a,r6
        mov a,b
        subb a,r7
        anl c,_flow_valid
        setb _flow_valid
        jnc 00010$
        mov a,r3
        jz 00010$
        lcall _get_mods
        mov a,dpl
        anl a,#0x9d
        jnz 00010$
        setb _flow_tap
        sjmp 00010$
    00009$:
        clr _flow_valid
    00010$:
        mov a,r3
        jz 00019$
        mov a,r5
        add a,#-32
        jnc 00019$
        add a,#-48
        jnc 00013$
        mov a,r5
        cjne a,#0x52,00019$
        mov a,r4
        jnb acc.7,00019$
        add a,#0x20
        jc 00019$
    00013$:
        mov dptr,#_recent
        movx a,@dptr
        xrl a,r2
        jnz 00017$
        mov dptr,#_recent_code
        movx a,@dptr
        xrl a,r4
        jnz 00017$
        inc dptr
        movx a,@dptr
        xrl a,r5
        jnz 00017$
        mov dptr,#_recent_time
        movx a,@dptr
        mov b,a
        mov a,r0
        clr c
        subb a,b
        mov r6,a
        inc dptr
        movx a,@dptr
        mov b,a
        mov a,r1
        subb a,b
        mov r7,a
        lcall _ak820_settings_quick_tap_term
        clr c
        mov a,r6
        subb a,dpl
        mov a,r7
        subb a,dph
        jc 00018$
    00017$:
        mov dptr,#_taps
        clr a
        movx @dptr,a
        mov dptr,#_recent
        mov a,r2
        movx @dptr,a
        mov dptr,#_recent_code
        mov a,r4
        movx @dptr,a
        inc dptr
        mov a,r5
        movx @dptr,a
    00018$:
        mov dptr,#_recent_time
        mov a,r0
        movx @dptr,a
        inc dptr
        mov a,r1
        movx @dptr,a
    00019$:
        mov dpl,r2
    00020$:
        pop ar7
        pop ar6
        pop ar2
    00030$:
        pop ar5
        pop ar4
        pop ar3
        pop ar1
        pop ar0
        ret
    __endasm;
}
#else
static ak820_predicate_t flow_key(uint8_t key) {
    return (key >= KC_A && key <= KC_Z) || key == KC_SPACE || key == KC_SEMICOLON ||
           (key >= KC_COMMA && key <= KC_SLASH);
}
#endif
static void press_tap(void) {
    pending = NONE;
    dual.keycode = (uint8_t)pending_code;
    dual.tap.count = 1;
    if (dual.keycode > KC_TRANSPARENT) process_record(&dual);
}

/* Resolve the oldest interrupted dual-role key from the available prefix.
 * A full ring settles to hold and drains before the next physical event.
 * No event is discarded to make space. */
#ifdef __SDCC_mcs51
/* Carry is set for an unexpired decision. Unsigned subtraction also
 * handles a 16-bit tick wrap. The settings word getter preserves R0/R1. */
_Static_assert(offsetof(keyrecord_t, event) + offsetof(keyevent_t, time) == 2, "dual timer");
_Static_assert(offsetof(keyevent_t, key) == 0 && offsetof(keyevent_t, pressed) == 5, "queue event ABI");
_Static_assert(SOURCE_ACTIVE == 1 && NONE == 255, "queue source flags");
static ak820_predicate_t pending_within(uint16_t now) __naked {
    now;
    __asm
        push ar0
        push ar1
        mov r0,dpl
        mov r1,dph
        mov dptr,#(_dual + 2)
        movx a,@dptr
        xch a,r0
        clr c
        subb a,r0
        mov r0,a
        inc dptr
        movx a,@dptr
        xch a,r1
        subb a,r1
        mov r1,a
        lcall _ak820_settings_tapping_term
        mov a,r0
        clr c
        subb a,dpl
        mov a,r1
        subb a,dph
        pop ar1
        pop ar0
        ret
    __endasm;
}
/* DPTR points at a queued event. Return 0 to wait, 1 for hold, 2 for
 * tap. Use only a position and the original timestamp, never a layer
 * lookup before the earlier tap-hold has settled. */
static uint8_t decision(const keyevent_t AK820_STATE_MEM *e) __naked {
    e;
    __asm
        push ar2
        push ar3
        mov r2,dpl
        mov r3,dph
        inc dptr
        inc dptr
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov dph,a
        mov dpl,b
        lcall _pending_within
        jnc 00008$
        mov dpl,r2
        mov dph,r3
        lcall _ak820_tapping_source_ptr
        mov a,#5
        add a,r2
        mov r2,dpl
        mov dpl,a
        clr a
        addc a,r3
        mov dph,a
        movx a,@dptr
        mov r3,a
        lcall _ak820_settings_tapping_flags
        mov a,r3
        jz 00005$
        mov a,dpl
        jnb acc.3,00004$
        ; Same half means tap. Space and encoder turns are neutral.
        mov a,r2
        jb acc.7,00004$
        cjne a,#45,00001$
        sjmp 00004$
    00001$:
        cjne a,#48,00002$
    00002$:
        clr a
        rlc a
        mov b,a
        mov a,_pending
        jb acc.7,00004$
        cjne a,#45,00003$
        sjmp 00004$
    00003$:
        cjne a,#48,00011$
    00011$:
        clr a
        rlc a
        xrl a,b
        jz 00009$
    00004$:
        mov a,dpl
        jb acc.1,00008$
        sjmp 00007$
    00005$:
        mov a,r2
        cjne a,_pending,00006$
        sjmp 00009$
    00006$:
        mov a,dpl
        jnb acc.0,00007$
        mov a,r2
        inc a
        jz 00007$
        dec a
        add a,#_ak820_source_state
        mov dpl,a
        clr a
        addc a,#(_ak820_source_state >> 8)
        mov dph,a
        movx a,@dptr
        jnb acc.0,00008$
    00007$:
        clr a
        sjmp 00010$
    00008$:
        mov a,#1
        sjmp 00010$
    00009$:
        mov a,#2
    00010$:
        mov dpl,a
        pop ar3
        pop ar2
        ret
    __endasm;
}
#else
static ak820_predicate_t pending_within(uint16_t now) {
    return (uint16_t)(now - pending_time) < AK820_TAPPING_TERM;
}
/* Matrix rows run left to right. The long space bar and the knob have no
 * preferred hand. The split runs through 6/Y/H/N on the right. */
static uint8_t hand(uint8_t id) {
    if (id >= 128 || id == 5 * MATRIX_COLS + 5) return 0;
    return id < (6 * MATRIX_COLS) ? 1 : 2;
}

static uint8_t decision(const keyevent_t AK820_STATE_MEM *e) {
    if (!pending_within(e->time)) return 1;
    uint8_t id = source_of(e->key);
    uint8_t flags = ak820_settings_tapping_flags();
    if (e->pressed) {
        if ((flags & CHORDAL) && (hand(id) & hand(pending))) return 2;
        return flags & HOLD_OTHER ? 1 : 0;
    }
    if (id == pending) return 2;
    /* A key already active before the interruption is not nested. */
    return (flags & PERMISSIVE) && id != NONE && !(source_state_get(id) & SOURCE_ACTIVE);
}
#endif
static ak820_predicate_t decide(uint16_t now) {
    for (uint8_t i = 0; i < count; ++i) {
        uint8_t result = decision(&QUEUED(i));
        if (result == 2) {
            press_tap();
            return true;
        }
        if (result) goto held;
    }
    if (count < WAITING && pending_within(now)) return false;
held:
    commit_pending();
    return true;
}
void ak820_physical_input(const keyevent_t AK820_STATE_MEM *event) {
    if (!count && (pending == NONE || !may_defer || !event->pressed)) {
        AK820_ACTION_EXEC(*event);
        return;
    }
    if (IS_EVENT(*event)) {
        AK820_COPY_RECORD(QUEUED(count), event);
        ++count;
    } else if (pending != NONE && pending_within(event->time)) return;
    while (count) {
        keyevent_t AK820_STATE_MEM *first_event = &QUEUED(0);
        if (pending != NONE && may_defer && first_event->pressed) {
            if (!decide(event->time)) return;
            if (!count) return; /* A dispatch cancelled every owner. */
        }
        --count;
        head = (head + 1) & (WAITING - 1);
        AK820_ACTION_EXEC(*first_event);
    }
    if (IS_NOEVENT(*event)) AK820_ACTION_EXEC(*event);
}
#endif
static void commit_pending(void) {
    uint8_t id = pending;
    pending = NONE; /* A report callback cannot resurrect the decision. */
    ak820_source_state[id] |= SOURCE_HELD;
#ifdef AK820_CLASSIC_INPUT
    if (may_defer && (ak820_settings_tapping_flags() & RETRO)) retro = id;
#endif
    hold(pending_code, true);
}
/* A cancelled event must update blocking without entering the action pipeline. */
void ak820_tapping_discard(const keyevent_t AK820_STATE_MEM *event) {
    if (!IS_EVENT(*event)) return;
    uint8_t id = source_of(event->key);
    if (id == NONE) return;
    if (event->pressed) ak820_source_state[id] |= SOURCE_BLOCKED;
    else ak820_source_state[id] &= ~SOURCE_BLOCKED;
}
ak820_predicate_t ak820_tapping_before(const keyevent_t AK820_STATE_MEM *event) {
    uint8_t id = source_of(event->key);
#ifdef VIAL_ENABLE
    if (vial_unlock_in_progress) {
        if (IS_EVENT(*event) && id != NONE && !event->pressed) ak820_source_state[id] &= ~SOURCE_BLOCKED;
        return false;
    }
#endif
    if (pending != NONE && (
#ifdef AK820_CLASSIC_INPUT
        !pending_within(event->time) ||
#else
        (uint16_t)(event->time - pending_time) >= AK820_TAPPING_TERM ||
#endif
        (IS_EVENT(*event) && event->pressed && (id == NONE || id != pending)))) commit_pending();
#ifdef AK820_CLASSIC_INPUT
    /* A board control may change tap history without consuming OSM.
     * Time an unused hold independently of the most recent key. */
    if (oneshot_unmarked && (uint16_t)(event->time - oneshot_hold_time) >= AK820_TAPPING_TERM)
        oneshot_use_held();
    if (flow_valid && (uint16_t)(event->time - flow_time) >= 500) flow_valid = false;
    if (recent != NONE && (uint16_t)(event->time - recent_time) >= AK820_TAPPING_TERM) {
        taps = 0;
        recent = NONE;
    }
#endif
    if (IS_NOEVENT(*event) || id == NONE) return true;
    if ((source_state_get(id) & SOURCE_BLOCKED)) {
        if (!event->pressed) {
#ifdef AK820_COMPACT_AUTOSHIFT
            ak820_autoshift_blocked_release(event);
#endif
            ak820_source_state[id] &= ~SOURCE_BLOCKED;
        }
        return false;
    }
    /* Duplicate presses and unmatched releases cannot acquire/drop owners. */
    if (event->pressed == ((source_state_get(id) & SOURCE_ACTIVE) != 0)) return false;
    ak820_source_state[id] ^= SOURCE_ACTIVE;
#ifdef AK820_CLASSIC_INPUT
    if (event->pressed) {
        retro = NONE;
        if (id != recent) recent = NONE;
    } else if (recent == id) {
        if (taps < 100) ++taps;
        recent_time = event->time;
    }
#endif
    return true;
}
ak820_predicate_t ak820_tapping_process(keyrecord_t AK820_STATE_MEM *record) {
    uint8_t id, kind;
    uint16_t code;
#ifdef AK820_COMPACT_SPACE_CADET
    uint8_t sc_mods = 0;
#endif
#if defined(__SDCC_mcs51) && defined(AK820_CLASSIC_INPUT)
    id = prepare_gesture(record);
    if (id == NONE) return true;
    code = record->keycode;
#else
    if (IS_NOEVENT(record->event)) return true;
    code = record->keycode;
#ifdef AK820_CLASSIC_INPUT
    /* Ordinary keys have no tap state. With Flow Tap off, skip the
     * gesture timer, modifier lookup and source conversion entirely. */
    uint16_t flow_term = ak820_settings_flow_tap_term();
    if (!flow_term && code < QK_MOD_TAP) return true;
#endif
    id = source_of(record->event.key);
    if (id == NONE) return true;
#ifdef AK820_CLASSIC_INPUT
    if (record->event.pressed && ((code >= QK_MOD_TAP && code <= QK_LAYER_TAP_MAX) ||
        (code >= QK_ONE_SHOT_LAYER && code <= QK_LAYER_TAP_TOGGLE_MAX))) {
        if (recent != id || recent_code != code ||
            (uint16_t)(record->event.time - recent_time) >= ak820_settings_quick_tap_term()) taps = 0;
        recent = id;
        recent_time = record->event.time;
        recent_code = code;
    }
    ak820_flag_t typing = false;
    bool ignore_release = !record->event.pressed &&
        ((code >= KC_LCTL && code <= KC_RGUI) ||
         (code >= QK_MOMENTARY && code <= QK_MOMENTARY_MAX) ||
         (code >= QK_ONE_SHOT_LAYER && code <= QK_LAYER_TAP_TOGGLE_MAX) ||
         code == QK_TRI_LAYER_LOWER || code == QK_TRI_LAYER_UPPER ||
         (IS_QK_MODS(code) && !(uint8_t)code) ||
         ((IS_QK_MOD_TAP(code) || IS_QK_LAYER_TAP(code)) && (source_state_get(id) & SOURCE_HELD)));
    if (!ignore_release) {
        if (flow_term && code < QK_LAYER_MOD) {
            if (record->event.pressed && flow_valid && !(get_mods() & 0x9d) &&
                (uint16_t)(record->event.time - flow_time) < flow_term) typing = true;
            flow_valid = flow_key((uint8_t)code);
            flow_time = record->event.time;
        } else flow_valid = false;
    }
    bool flow_tap = typing && flow_valid;
#endif
#endif
#ifdef AK820_CLASSIC_INPUT
    if (code >= QK_LAYER_MOD && !layers(code, id, record->event.pressed)) return false;
#endif
    kind = code >> 8;
    /* This compact encoding is a physical matrix-key feature. Reject it
     * before a non-matrix source can acquire pending or hold state. */
    if ((kind >= 0x40 && kind <= 0x45) && (code & 0x00f0) == 0x00f0 && id >= MATRIX_ROWS * MATRIX_COLS) return false;
#ifdef AK820_COMPACT_SPACE_CADET
#    ifdef AK820_CLASSIC_INPUT
    /* The three adjacent pairs use the same parenthesis taps, with
     * different hold modifiers. SC_SENT ends the range with plain Enter. */
    if (code >= SC_LCPO && code <= SC_SENT) {
#        ifdef __SDCC_mcs51
        static const __code uint16_t actions[] = {
#        else
        static const uint16_t actions[] = {
#        endif
            MT(MOD_LCTL, KC_9), MT(MOD_RCTL, KC_0), MT(MOD_LSFT, KC_9),
            MT(MOD_RSFT, KC_0), MT(MOD_LALT, KC_9), MT(MOD_RALT, KC_0),
            MT(MOD_RSFT, KC_ENTER),
        };
        _Static_assert(SC_LCPO == 0x7c18 && SC_SENT == 0x7c1e, "Space Cadet range");
        if (code != SC_SENT) sc_mods = (code & 1) ? MOD_BIT(KC_RIGHT_SHIFT) : MOD_BIT(KC_LEFT_SHIFT);
        code = actions[(uint8_t)code - (uint8_t)SC_LCPO];
    }
#    else
    if (code == SC_LSPO) { code = MT(MOD_LSFT, KC_9); sc_mods = MOD_BIT(KC_LEFT_SHIFT); }
    else if (code == SC_RSPC) { code = MT(MOD_RSFT, KC_0); sc_mods = MOD_BIT(KC_RIGHT_SHIFT); }
    else if (code == SC_SENT) code = MT(MOD_RSFT, KC_ENTER);
#    endif
#endif
    kind = code >> 8;
    if (kind < 0x20 || kind >= 0x50) return true;
    if (kind >= 0x40 && (kind & 15) >= MAX_LAYER) return false;
    if (record->event.pressed) {
        pending = id;
#ifdef AK820_CLASSIC_INPUT
        may_defer = record->keycode == code && !(kind >= 0x40 && (code & 0xf0) == 0xf0);
        AK820_COPY_RECORD(dual, record);
        pending_code = code;
        if (may_defer && (taps || flow_tap)) press_tap();
#else
        pending_time = record->event.time;
        pending_code = code;
#endif
    } else if (id == pending) {
#ifdef AK820_CLASSIC_INPUT
tap:
#endif
        pending = NONE;
#ifdef AK820_COMPACT_SPACE_CADET
        if (sc_mods) add_owned_mods(sc_mods);
#endif
        /* F0..FF are the compact layer-tap macro form. The source check
         * above admits matrix keys only; generated macro/Repeat records do
         * not enter this physical event path. */
        if (id < MATRIX_ROWS * MATRIX_COLS && (code & 0x00f0) == 0x00f0 && kind >= 0x40 && kind <= 0x45) {
            dynamic_keymap_macro_send(code & 15);
            return false;
        }
        /* NO and transparent are opaque dual-role taps that emit nothing.
         * All other accepted basic bytes use the real basic decoder/pipeline. */
        record->keycode = (uint8_t)code;
        if (record->keycode > KC_TRANSPARENT) {
            record->tap.count = 1;
            record->event.pressed = true;
            process_record(record);
            record->event.pressed = false;
            process_record(record);
        }
#ifdef AK820_COMPACT_SPACE_CADET
        if (sc_mods) {
            del_owned_mods(sc_mods);
            send_keyboard_report();
        }
#endif
    } else if ((source_state_get(id) & SOURCE_HELD)) {
        ak820_source_state[id] &= ~SOURCE_HELD;
        hold(code, false);
#ifdef AK820_CLASSIC_INPUT
        if (id == retro) {
            retro = NONE;
            goto tap;
        }
    } else {
        /* A quick, flowing or rolled tap stays down for OS repeat until its
         * physical release. The cache keeps the original dual-role action. */
        record->tap.count = 1;
        record->keycode = (uint8_t)code;
        if (record->keycode > KC_TRANSPARENT) process_record(record);
#endif
    }
    return false;
}
void ak820_tapping_cancel(void) {
    pending = NONE;
#ifdef AK820_CLASSIC_INPUT
    recent = os_layer_source = retro = NONE;
    flow_valid = false;
    ak820_tt_held = ak820_os_layer = locked_mods = taps = 0;
    os_layer_locked = false;
#endif
    for (uint8_t i = 0; i < SOURCES; ++i) {
        uint8_t state = source_state_get(i);
        source_state_set(i, (state & SOURCE_BLOCKED) | ((state & SOURCE_ACTIVE) << 1));
    }
#ifdef AK820_CLASSIC_INPUT
    while (count) {
        ak820_tapping_discard(&QUEUED(0));
        head = (head + 1) & (WAITING - 1);
        --count;
    }
#endif
}

#ifdef AK820_COMPACT_ONESHOT
/* One queued modifier set and one consuming source. While a consuming key
 * remains down, a new OSM works as a held modifier but cannot arm again. */
/* Macro delays can span a 16-bit rollover between foreground events. */
#ifdef AK820_QMK_SETTINGS
static uint32_t ak820_oneshot_time;
#endif
/* Only a new OSM press can leave an unused held source. Releasing it or
 * cancelling before the next key may leave one unnecessary scan pending. */
#ifdef AK820_QMK_SETTINGS
static ak820_predicate_t expired(uint32_t start) {
    uint16_t timeout = ak820_settings_oneshot_timeout();
    return timeout && timer_elapsed32(start) >= timeout;
}
#endif
void ak820_oneshot_tick(void) {
#ifdef AK820_QMK_SETTINGS
#    ifdef AK820_CLASSIC_INPUT
    if (ak820_os_layer && os_layer_source == NONE && !os_layer_locked && expired(os_layer_time)) clear_os_layer();
#    endif
    if (ak820_oneshot_mods && expired(ak820_oneshot_time)) {
        unregister_mods(ak820_oneshot_mods);
        ak820_oneshot_mods = 0;
    }
#endif
}
static void oneshot_use_held(void) {
    if (!oneshot_unmarked) return;
    oneshot_unmarked = false;
    for (uint8_t i = 0; i < SOURCES; ++i) {
        uint8_t state = source_state_get(i);
        if (state & SOURCE_ONESHOT) ak820_source_state[i] |= SOURCE_ONESHOT_USED;
    }
}
ak820_predicate_t ak820_oneshot_process(uint16_t code, uint8_t id, bool pressed) {
    uint8_t mods;
#ifdef AK820_CLASSIC_INPUT
    if (!oneshot_unmarked && !ak820_oneshot_mods && !ak820_os_layer &&
        (code & 0xffe0) != QK_ONE_SHOT_MOD) return true;
#endif
    if (id == NONE || get_repeat_key_count()) return true;
#ifdef CAPS_WORD_ENABLE
    /* Language selection is a control, not the next output key. */
    if ((code >> 8) == (AK820_CW_LANG_EN >> 8) && (uint8_t)code <= (uint8_t)AK820_CW_LANG_TOGGLE) return true;
#endif
    if (code >= QK_COMBO_ON && code <= QK_COMBO_TOGGLE) return true;
#if defined(AK820_COMPACT_GUI_LOCK) || defined(AK820_COMPACT_CTRL_GUI_SWAP) || defined(AK820_MAC_PC)
    /* The release check only classifies output controls. Such controls
     * preserve the queued modifier and all currently held OSM owners. */
    if (!ak820_gui_process(code, false)) return true;
#endif
    if ((code >> 8) == 0x52 && ((uint8_t)code & 0xe0) == 0xa0) {
        mods = code & 15;
        if (code & 16) mods <<= 4;
        if (pressed) {
#ifdef AK820_CLASSIC_INPUT
            if (locked_mods & mods) {
                uint8_t released = locked_mods & mods;
                locked_mods &= ~released;
                unregister_mods(released);
                taps = 0;
                return false;
            }
#endif
            uint8_t state = (ak820_source_state[id] | SOURCE_ONESHOT) & ~SOURCE_ONESHOT_USED;
            if (ak820_oneshot_target != NONE
#ifdef AK820_CLASSIC_INPUT
                || os_disabled
#endif
            ) state |= SOURCE_ONESHOT_USED;
            else {
                oneshot_unmarked = true;
#ifdef AK820_CLASSIC_INPUT
                oneshot_hold_time = recent_time;
#endif
            }
            ak820_source_state[id] = state;
            register_mods(mods);
        } else if (source_state_get(id) & SOURCE_ONESHOT) {
            /* Retire this physical source before calling the output path. */
            uint8_t state = ak820_source_state[id];
            ak820_source_state[id] = state & ~(SOURCE_ONESHOT | SOURCE_ONESHOT_USED);
            if (!(state & SOURCE_ONESHOT_USED)) {
                add_owned_mods(mods & ~ak820_oneshot_mods);
                ak820_oneshot_mods |= mods;
#ifdef AK820_CLASSIC_INPUT
                if (recent == id && taps > 1 && taps == ak820_settings_oneshot_toggle()) {
                    locked_mods |= mods;
                    ak820_oneshot_mods &= ~mods;
                    taps = 0;
                }
#endif
#ifdef AK820_QMK_SETTINGS
                ak820_oneshot_time = timer_read32();
#endif
            }
            unregister_mods(mods);
        }
        return false;
    }
    if (pressed && code > KC_TRANSPARENT &&
        !(code >= KC_LCTL && code <= KC_RGUI) &&
        !(code >= QK_TO && code <= QK_LAYER_TAP_TOGGLE_MAX)) {
#ifdef AK820_CLASSIC_INPUT
        if (ak820_os_layer && !os_layer_locked) {
            if (os_layer_source == NONE) clear_os_layer();
            else os_layer_used = true;
        }
#endif
        oneshot_use_held();
        if (ak820_oneshot_mods) {
            ak820_oneshot_consumed = ak820_oneshot_mods;
            ak820_oneshot_target = id;
            ak820_oneshot_mods = 0;
        }
    }
    return true;
}
#endif

#if defined(__SDCC_mcs51) && defined(AK820_COMPACT_LEADER)
#    include "ak820_leader.h"
/* Keep the assembly selector with the other input decoders. This keeps
 * the Leader event handler eligible for checked parameter spill removal. */
/* Subtract the gap and width of each consecutive HID range. A borrow
 * on the width check leaves the index minus the width in A. Restore
 * the width and the slot base together at the shared exits. */
_Static_assert(KC_A == 4 && KC_F == 9 && KC_1 == 30 && KC_0 == 39 &&
               KC_F1 == 58 && KC_F12 == 69 && KC_KP_1 == 89 && KC_KP_0 == 98 &&
               KC_F13 == 104 && KC_F16 == 107, "Leader selector ranges");
uint8_t ak820_leader_slot(uint8_t code) __naked {
    code;
    __asm
        mov a,dpl
        add a,#-30
        add a,#-10
        jnc 00010$
        add a,#-18
        add a,#-12
        jnc 00012$
        add a,#-19
        add a,#-10
        jnc 00010$
        add a,#-5
        add a,#-4
        jnc 00016$
        add a,#-152
        add a,#-6
        jnc 00016$
        mov dpl,#255
        ret
    00016$:
        add a,#4
    00012$:
        add a,#2
    00010$:
        add a,#10
        mov dpl,a
        ret
    __endasm;
}
#endif
