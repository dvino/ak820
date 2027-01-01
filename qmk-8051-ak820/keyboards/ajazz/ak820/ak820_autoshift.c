// SPDX-License-Identifier: GPL-2.0-or-later
#include "quantum.h"
#include "ak820_autoshift.h"
#include "ak820_tapping.h"
#ifdef AK820_COMBO_AUTOSHIFT
#    include "ak820_combo.h"
#endif
#ifdef AK820_QMK_SETTINGS
#    include "ak820_settings.h"
#    define AK820_AUTOSHIFT_TERM ak820_settings_autoshift_timeout()
#    define AK820_AS_TAPPING_TERM ak820_settings_tapping_term()
#else
#    define AK820_AUTOSHIFT_TERM 175
#    define AK820_AS_TAPPING_TERM 200
#endif

/* One source owns the deferred press and its eventual release. Generated
 * records never enter these hooks. Tapping's source guard rejects duplicates
 * and blocks held sources after clear_keyboard(). */
static keyrecord_t as_saved;
static uint8_t as_state; /* 0 idle, 1 pending, 2 plain down, 3 shifted down */
/* All eligible codes fit below bit 7. A suppressed timeout tap can
 * start its repeat interval only when the physical owner is released. */
#define AS_WAIT_RELEASE 0x80u
_Static_assert(KC_NONUS_BACKSLASH < AS_WAIT_RELEASE, "Auto Shift repeat marker");
static uint8_t as_last;
static uint32_t as_last_time;
static ak820_flag_t as_last_shifted;
/* Vial QSID 3, low to high: enable, allow modifiers, skip special,
 * skip digits, skip letters, repeat, suppress repeat after timeout. */
static uint8_t as_flags = 0;
void ak820_autoshift_configure(uint8_t flags) { as_flags = flags; }

static void as_emit(bool shifted) {
    as_state = shifted ? 3 : 2;
    if (shifted) add_owned_mods(MOD_BIT(KC_LEFT_SHIFT));
    process_record(&as_saved);
}
static void as_mark_time(void) { as_last_time = timer_read32(); }
/* Tapping has already admitted this event. Block only a still-held source;
 * on its own release the admission guard has already cleared ACTIVE. */
static ak820_predicate_t as_end(void) {
    as_mark_time();
    as_last = (uint8_t)as_saved.keycode;
    as_last_shifted = as_state == 3;
    as_state = 0;
#ifdef AK820_COMBO_AUTOSHIFT
    if (!ak820_combo_autoshift_end())
#endif
    {
        uint8_t id = as_saved.event.key.row * MATRIX_COLS + as_saved.event.key.col;
        uint8_t state = ak820_source_state[id];
        if (state & AK820_SOURCE_ACTIVE) {
            as_last |= AS_WAIT_RELEASE;
            ak820_source_state[id] = (state & ~AK820_SOURCE_ACTIVE) | AK820_SOURCE_BLOCKED;
        }
    }
    as_saved.event.pressed = false;
    process_record(&as_saved);
    if (!as_last) return false; /* clear_keyboard() cancelled the owner. */
    if (!(as_flags & 32)) as_last = 0;
    if (as_last_shifted) {
        del_owned_mods(MOD_BIT(KC_LEFT_SHIFT));
        send_keyboard_report();
    }
    return true;
}
#ifdef __SDCC_mcs51
_Static_assert(offsetof(keyevent_t, key) == 0 && offsetof(keyrecord_t, event) == 0 &&
               sizeof(keypos_t) == 2, "Auto Shift physical position");
/* Compare the two XDATA key positions. Preserve R0..R7. */
static __bit as_owner(const keyevent_t __xdata *event) __naked {
    event;
    __asm
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov dptr,#_as_saved
        push acc
        movx a,@dptr
        xrl a,b
        pop b
        jnz 00001$
        inc dptr
        movx a,@dptr
        xrl a,b
    00001$:
        clr c
        subb a,#1
        ret
    __endasm;
}
#else
static ak820_predicate_t as_owner(const keyevent_t AK820_STATE_MEM *event) {
    return event->key.row == as_saved.event.key.row && event->key.col == as_saved.event.key.col;
}
#endif
ak820_predicate_t ak820_autoshift_before(const keyevent_t AK820_STATE_MEM *event) {
    if (!as_state) {
        /* Expire on ordinary ticks as well as keypresses, so an idle
         * keyboard cannot reuse a tap after the 32-bit clock wraps. */
        if (as_last && !(as_last & AS_WAIT_RELEASE) &&
            timer_elapsed32(as_last_time) >= AK820_AS_TAPPING_TERM)
            as_last = 0;
        return true;
    }
    ak820_flag_t release = IS_EVENT(*event) && !event->pressed && as_owner(event);
    if (as_state == 1) {
        ak820_flag_t shifted = (uint16_t)(event->time - as_saved.event.time) >= AK820_AUTOSHIFT_TERM;
        if (!shifted && !release && !(IS_EVENT(*event) && event->pressed)) return true;
        as_emit(shifted);
        if (!as_state) return false;
        /* Only the repeat-without-suppression mode holds past timeout. */
        if (!release && shifted && (as_flags & 96) == 32) return true;
    } else if (!release) {
        return true;
    }
    return as_end() && !release;
}
_Static_assert((QK_AUTO_SHIFT_ON & 1) && !(QK_AUTO_SHIFT_OFF & 1), "Auto Shift control bit");
void ak820_autoshift_control(uint8_t code) {
    as_last = 0;
    if (code == (uint8_t)QK_AUTO_SHIFT_TOGGLE) as_flags ^= 1;
    else as_flags = (as_flags & ~1) | (code & 1);
}

ak820_predicate_t ak820_autoshift_process(keyrecord_t AK820_STATE_MEM *record) {
    uint8_t code = record->keycode, high = record->keycode >> 8;
    if (record->event.key.row >= MATRIX_ROWS || record->event.key.col >= MATRIX_COLS) return true;
    if (high == (QK_AUTO_SHIFT_ON >> 8) &&
        (uint8_t)(code - (uint8_t)QK_AUTO_SHIFT_ON) <= QK_AUTO_SHIFT_TOGGLE - QK_AUTO_SHIFT_ON) {
        if (record->event.pressed) {
            ak820_autoshift_control(code);
        }
        return false;
    }
    if (!(as_flags & 1) || as_state || !record->event.pressed) return true;
    uint8_t previous = as_last;
    as_last = 0;
    if (high || code < KC_A) return true;
    if (code > KC_0 && (code < KC_MINUS || code > KC_SLASH) &&
        code != KC_NONUS_BACKSLASH && code != KC_TAB) return true;
    if (code <= KC_Z ? (as_flags & 16) : code <= KC_0 ? (as_flags & 8) : (as_flags & 4)) return true;
    if (!(as_flags & 2) && (get_mods() || get_weak_mods())) return true;
    ak820_flag_t repeat = (as_flags & 32) && code == previous &&
        (!as_last_shifted || (as_flags & 64));
    AK820_COPY_RECORD(as_saved, record);
    as_state = 1;
    if (repeat) as_emit(as_last_shifted);
    return false;
}
void ak820_autoshift_forget(void) { as_last = 0; }
void ak820_autoshift_blocked_release(const keyevent_t AK820_STATE_MEM *event) {
    if (as_last && as_owner(event)) {
        as_last &= ~AS_WAIT_RELEASE;
        as_mark_time();
    }
}
void ak820_autoshift_cancel(void) { as_state = 0; as_last = 0; }
