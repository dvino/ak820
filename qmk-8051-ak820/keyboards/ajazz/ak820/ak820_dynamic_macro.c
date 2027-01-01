// SPDX-License-Identifier: GPL-2.0-or-later
#include "quantum.h"
#include "ak820_dynamic_macro.h"

#ifdef AK820_QMK_SETTINGS
#    include "ak820_settings.h"
#    include "ak820_tapping.h"
#    ifdef AK820_COMPACT_AUTOSHIFT
#        include "ak820_autoshift.h"
#    endif
ak820_predicate_t ak820_usb_digit_ready(uint8_t nkro);
#endif
/* Record from opposite ends. Pending bits use logical press indices in
 * the active slot only. The first press of each group
 * initializes its whole byte. Releases can skip eight completed keys. */
#define DM_CAPACITY 255
typedef struct { uint8_t code, mods; } dm_tap_t;
static dm_tap_t dm_taps[DM_CAPACITY];
static uint8_t dm_pending[(DM_CAPACITY + 7) / 8];
/* Recording and replay cannot overlap. */
static uint8_t dm_open;
#define dm_limit dm_open
#ifdef __SDCC_mcs51
static const __code uint8_t dm_masks[8] = {1, 2, 4, 8, 16, 32, 64, 128};
#    define DM_MASK(i) dm_masks[(i) & 7]
#else
#    define DM_MASK(i) ((uint8_t)(1u << ((i) & 7)))
#endif
#define DM_OPEN(i) (dm_pending[(i) >> 3] & DM_MASK(i))
#define DM_POS(slot, i) ((slot) ? (uint8_t)(DM_CAPACITY - 1 - (i)) : (i))
static uint8_t dm_lengths[2];
static uint8_t dm_record; /* 0 idle, 1/2 recording slot */
uint8_t dm_play; /* 0 idle, 1/2 playback slot, 3 print digits */
static uint8_t dm_index, dm_down, dm_mods;
static uint16_t dm_time;
bool ak820_dynamic_macro_source;

#ifdef AK820_QMK_SETTINGS
_Static_assert(DT_PRNT == 0x7c70 && DT_UP == 0x7c71 && DT_DOWN == 0x7c72 &&
               QK_AUTO_SHIFT_DOWN == 0x7c10 && QK_AUTO_SHIFT_UP == 0x7c11 &&
               QK_AUTO_SHIFT_REPORT == 0x7c12 && QK_DYNAMIC_MACRO_RECORD_START_1 == 0x7c53 &&
               QK_DYNAMIC_MACRO_PLAY_2 == 0x7c57, "session controls");
/* Printing and recording are mutually exclusive. Recording sets every
 * pending bit on append, so the first five bytes can hold printed digits. */
#define dm_digits dm_pending
_Static_assert(sizeof(dm_pending) >= 5, "decimal scratch");
/* Use the paced playback owner. Printing cannot overwrite a recording,
 * enter the Vial interpreter or busy-wait for an endpoint. */
static void dm_print(uint16_t term) {
    uint16_t place = 10000;
    uint8_t count = 0;
    for (uint8_t i = 0; i < 5; ++i) {
        uint8_t digit = 0;
        while (term >= place) { term -= place; ++digit; }
        if (digit || count || i == 4) dm_digits[count++] = digit ? KC_1 + digit - 1 : KC_0;
        if (!i) place = 1000;
        else if (i == 1) place = 100;
        else if (i == 2) place = 10;
        else place = 1;
    }
    dm_time = timer_read();
    dm_index = dm_down = 0;
    dm_limit = count;
    dm_play = 3;
}
#endif
#ifdef __SDCC_mcs51
_Static_assert(DM_CAPACITY == 255 && sizeof(dm_tap_t) == 2 && offsetof(dm_tap_t, mods) == 1,
               "two opposite arrays of 255 two-byte taps");
/* DPL is the released usage. Only examine open bits in initialized groups.
 * R0 walks groups, R1 holds their pending bits, R2 is the logical index,
 * R3 the slot direction, R4 the matched usage and R5 the last group.
 * No indirect access outside dm_taps, even at the shared boundary. */
static void dm_release(uint8_t code) __naked {
    code;
    __asm
        mov b,dpl
        mov dptr,#_dm_open
        movx a,@dptr
        jnz 00001$
        ret
    00001$:
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        push ar5
        mov r4,b
        mov dptr,#_dm_record
        movx a,@dptr
        dec a
        mov r3,a
        mov dptr,#_dm_lengths
        jz 00002$
        inc dptr
    00002$:
        movx a,@dptr
        dec a
        rr a
        rr a
        rr a
        anl a,#31
        mov r5,a
        mov r0,#0
    00003$:
        mov a,r0
        add a,#_dm_pending
        mov dpl,a
        clr a
        addc a,#(_dm_pending >> 8)
        mov dph,a
        movx a,@dptr
        jz 00006$
        mov r1,a
        mov a,r0
        rl a
        rl a
        rl a
        mov r2,a
    00004$:
        mov a,r1
        clr c
        rrc a
        mov r1,a
        jnc 00005$
        mov a,r3
        jz 00008$
        mov a,#254
        clr c
        subb a,r2
        sjmp 00009$
    00008$:
        mov a,r2
    00009$:
        ; Double the index before adding the base, retaining bit 8.
        add a,acc
        mov dpl,a
        clr a
        addc a,#(_dm_taps >> 8)
        mov dph,a
        mov a,dpl
        add a,#_dm_taps
        mov dpl,a
        jnc 00081$
        inc dph
    00081$:
        movx a,@dptr
        cjne a,ar4,00005$
        mov a,r2
        anl a,#7
        mov dptr,#_dm_masks
        movc a,@a+dptr
        mov b,a
        mov a,r0
        add a,#_dm_pending
        mov dpl,a
        clr a
        addc a,#(_dm_pending >> 8)
        mov dph,a
        movx a,@dptr
        xrl a,b
        movx @dptr,a
        mov dptr,#_dm_open
        movx a,@dptr
        dec a
        movx @dptr,a
        sjmp 00007$
    00005$:
        inc r2
        mov a,r1
        jnz 00004$
    00006$:
        mov a,r0
        inc r0
        cjne a,ar5,00003$
    00007$:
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
static void dm_release(uint8_t code) {
    uint8_t slot = dm_record - 1;
    for (uint8_t i = 0; i < dm_lengths[slot]; ++i) {
        if (DM_OPEN(i) && dm_taps[DM_POS(slot, i)].code == code) {
            dm_pending[i >> 3] &= ~DM_MASK(i);
            --dm_open;
            break;
        }
    }
}
#endif

#ifdef __SDCC_mcs51
/* Stop can run inside clear_keyboard. Keep compaction out of the compiler's
 * overlay area. R0 and R1 count input and output in press order, R2 is
 * the bounded input length, R3 selects the end and R4 holds the usage.
 * Save the whole pair before writing. No call or shared pointer scratch. */
static void dm_finish(void) __naked {
    __asm
        mov dptr,#_dm_record
        movx a,@dptr
        jnz 00001$
        ret
    00001$:
        dec a
        mov b,a
        clr a
        movx @dptr,a
        mov dptr,#_dm_open
        movx a,@dptr
        jnz 00002$
        ret
    00002$:
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        mov a,b
        mov r3,a
        mov dptr,#_dm_lengths
        jz 00003$
        inc dptr
    00003$:
        movx a,@dptr
        mov r2,a
        mov r0,#0
        mov r1,#0
    00004$:
        mov a,r0
        anl a,#7
        mov dptr,#_dm_masks
        movc a,@a+dptr
        mov b,a
        mov a,r0
        rr a
        rr a
        rr a
        anl a,#31
        add a,#_dm_pending
        mov dpl,a
        clr a
        addc a,#(_dm_pending >> 8)
        mov dph,a
        movx a,@dptr
        anl a,b
        jnz 00010$
        mov a,r0
        xrl a,r1
        jz 00009$
        mov a,r3
        jz 00005$
        mov a,#254
        clr c
        subb a,r0
        sjmp 00006$
    00005$:
        mov a,r0
    00006$:
        ; Double the index before adding the base, retaining bit 8.
        add a,acc
        mov dpl,a
        clr a
        addc a,#(_dm_taps >> 8)
        mov dph,a
        mov a,dpl
        add a,#_dm_taps
        mov dpl,a
        jnc 00082$
        inc dph
    00082$:
        movx a,@dptr
        mov r4,a
        inc dptr
        movx a,@dptr
        mov b,a
        mov a,r3
        jz 00007$
        mov a,#254
        clr c
        subb a,r1
        sjmp 00008$
    00007$:
        mov a,r1
    00008$:
        ; Double the index before adding the base, retaining bit 8.
        add a,acc
        mov dpl,a
        clr a
        addc a,#(_dm_taps >> 8)
        mov dph,a
        mov a,dpl
        add a,#_dm_taps
        mov dpl,a
        jnc 00083$
        inc dph
    00083$:
        mov a,r4
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
    00009$:
        inc r1
    00010$:
        inc r0
        mov a,r0
        cjne a,ar2,00004$
        mov dptr,#_dm_lengths
        mov a,r3
        jz 00011$
        inc dptr
    00011$:
        mov a,r1
        movx @dptr,a
        pop ar4
        pop ar3
        pop ar2
        pop ar1
        pop ar0
        ret
    __endasm;
}
#else
static void dm_finish(void) {
    if (!dm_record) return;
    if (dm_open) {
        uint8_t slot = dm_record - 1, out = 0;
        for (uint8_t i = 0; i < dm_lengths[slot]; ++i) {
            if (!DM_OPEN(i)) {
                if (out != i) {
                    uint8_t src = DM_POS(slot, i), dst = DM_POS(slot, out);
                    dm_taps[dst].code = dm_taps[src].code;
                    dm_taps[dst].mods = dm_taps[src].mods;
                }
                ++out;
            }
        }
        dm_lengths[slot] = out;
    }
    dm_record = 0;
}
#endif
void ak820_dynamic_macro_cancel(void) {
    dm_finish();
    /* Shared clear_keyboard path immediately clears every owned key/mod.
     * Do not emit a stale intermediate report during that transaction. */
    dm_play = dm_down = 0;
    ak820_dynamic_macro_source = false;
}
ak820_predicate_t ak820_dynamic_macro_process(uint16_t code, bool pressed) {
    uint8_t key = code;
#ifdef AK820_QMK_SETTINGS
    /* The caller accepts matrix keys and encoder zero, excluding macro primitives. */
#ifndef AK820_COMPACT_ONESHOT
    /* The compact One Shot dispatcher has already checked the high byte. */
    if ((code >> 8) != 0x7c) return true;
#endif
    if (key < (uint8_t)QK_DYNAMIC_MACRO_RECORD_START_1 || key > (uint8_t)QK_DYNAMIC_MACRO_PLAY_2) {
        /* Physical matrix controls were consumed before process_record.
         * Accept generated gestures and encoder controls exactly once. */
#ifdef AK820_CLASSIC_INPUT
        if (key == 0x7b || (uint8_t)(key - 0x5a) < 3) {
            if (pressed) ak820_gesture_control(key);
            return false;
        }
#endif
#ifdef AK820_COMPACT_AUTOSHIFT
        if ((uint8_t)(key - 0x10) > 5 && (uint8_t)(key - 0x70) > 2) return true;
#else
        if ((uint8_t)(key - 0x10) > 2 && (uint8_t)(key - 0x70) > 2) return true;
#endif
        if (!pressed || get_repeat_key_count()) return false;
#ifdef AK820_COMPACT_AUTOSHIFT
        if ((uint8_t)(key - 0x13) <= 2) {
            ak820_autoshift_control(key);
            return false;
        }
#endif
        if (key == (uint8_t)DT_PRNT || key == (uint8_t)QK_AUTO_SHIFT_REPORT) {
            if (!dm_play && !dm_record && !ak820_print_blocked())
                dm_print(key == (uint8_t)DT_PRNT ? ak820_settings_tapping_term() : ak820_settings_autoshift_timeout());
        } else ak820_settings_adjust_term(key);
        return false;
    }
#else
    if (code < QK_DYNAMIC_MACRO_RECORD_START_1 || code > QK_DYNAMIC_MACRO_PLAY_2) return true;
#endif
    if (!pressed || get_repeat_key_count()) return false;
    /* A playing slot cannot be overwritten or recursively invoked. Stop
     * controls are also ignored until playback has released its own output. */
    if (dm_play) return false;
    dm_finish();
    if (key <= (uint8_t)QK_DYNAMIC_MACRO_RECORD_START_2) {
        dm_record = key - (uint8_t)QK_DYNAMIC_MACRO_RECORD_START_1 + 1;
        dm_lengths[dm_record - 1] = dm_open = 0;
    } else if (key >= (uint8_t)QK_DYNAMIC_MACRO_PLAY_1) {
        dm_play = key - (uint8_t)QK_DYNAMIC_MACRO_PLAY_1 + 1;
        dm_limit = dm_lengths[dm_play - 1];
        dm_index = dm_down = 0;
        dm_time = timer_read();
    }
    return false;
}
void ak820_dynamic_macro_observe(uint8_t code, bool pressed) {
    if (!dm_record || !ak820_dynamic_macro_source || code < KC_A || code > KC_EXSEL) return;
    if (!pressed) { dm_release(code); return; }
    uint8_t slot = dm_record - 1, count = dm_lengths[slot];
    if (count + dm_lengths[slot ^ 1] >= DM_CAPACITY) return;
    uint8_t pos = DM_POS(slot, count);
    dm_taps[pos].code = code;
    dm_taps[pos].mods = get_mods() | get_weak_mods();
    if (!(count & 7)) dm_pending[count >> 3] = 1;
    else dm_pending[count >> 3] |= DM_MASK(count);
    dm_lengths[slot] = count + 1;
    ++dm_open;
}
void ak820_dynamic_macro_task(uint16_t now) {
    if (!dm_play || ak820_macro_primitive || ak820_keyboard_report_pending() || (uint16_t)(now - dm_time) < 10) return;
    dm_time = now;
    if (dm_down) {
        del_owned_key(dm_down);
        del_owned_mods(dm_mods);
        dm_down = 0;
        send_keyboard_report();
    } else {
        if (dm_index == dm_limit) { dm_play = 0; return; }
        uint8_t code;
#ifdef AK820_QMK_SETTINGS
        if (dm_play > 2) {
            if (ak820_print_blocked()) { dm_play = 0; return; }
#    ifdef NKRO_ENABLE
            if (!ak820_usb_digit_ready(keymap_config.nkro)) return;
#    else
            if (!ak820_usb_digit_ready(0)) return;
#    endif
            /* Retire the digit before any other action can add a modifier.
             * The second report can wait in the pending slot. */
            code = dm_digits[dm_index++];
            if (add_owned_key(code)) send_keyboard_report();
            del_owned_key(code);
            send_keyboard_report();
            return;
        } else
#endif
        {
            uint8_t i = DM_POS(dm_play - 1, dm_index);
            ++dm_index;
            code = dm_taps[i].code;
            dm_mods = dm_taps[i].mods;
        }
        /* add/del balances even an existing owner and rollover-hidden keys.
         * An already-held usage cannot form a fresh tap; skip it. */
        if (!add_owned_key(code)) {
            del_owned_key(code);
            return;
        }
        dm_down = code;
        add_owned_mods(dm_mods);
        send_keyboard_report();
    }
}
