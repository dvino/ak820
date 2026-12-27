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
_Static_assert(SOURCES < NONE, "tap source index width");
_Static_assert(MAX_LAYER == 6, "tap layer domain");
_Static_assert(QK_MOD_TAP == 0x2000 && QK_LAYER_TAP_MAX == 0x4fff, "dual-role byte namespace");
/* One pending decision; other presses resolve it before admission. No event
 * queue, replay recursion or rollover-dependent owner limit is needed. */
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
static uint16_t pending_time, pending_code;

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
static void commit_pending(void) {
    uint8_t id = pending;
    pending = NONE; /* A report callback cannot resurrect the decision. */
    ak820_source_state[id] |= SOURCE_HELD;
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
    if (pending != NONE && ((uint16_t)(event->time - pending_time) >= AK820_TAPPING_TERM ||
        (IS_EVENT(*event) && event->pressed && (id == NONE || id != pending)))) commit_pending();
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
    return true;
}
ak820_predicate_t ak820_tapping_process(keyrecord_t AK820_STATE_MEM *record) {
    uint8_t id, kind;
    uint16_t code;
#ifdef AK820_COMPACT_SPACE_CADET
    uint8_t sc_mods = 0;
#endif
    if (IS_NOEVENT(record->event)) return true;
    id = source_of(record->event.key);
    if (id == NONE) return true;
    code = record->keycode;
    kind = code >> 8;
    /* This compact encoding is a physical matrix-key feature. Reject it
     * before a non-matrix source can acquire pending or hold state. */
    if ((kind >= 0x40 && kind <= 0x45) && (code & 0x00f0) == 0x00f0 && id >= MATRIX_ROWS * MATRIX_COLS) return false;
#ifdef AK820_COMPACT_SPACE_CADET
    if (code == SC_LSPO) { code = MT(MOD_LSFT, KC_9); sc_mods = MOD_BIT(KC_LEFT_SHIFT); }
    else if (code == SC_RSPC) { code = MT(MOD_RSFT, KC_0); sc_mods = MOD_BIT(KC_RIGHT_SHIFT); }
    else if (code == SC_SENT) code = MT(MOD_RSFT, KC_ENTER);
#endif
    kind = code >> 8;
    if (kind < 0x20 || kind >= 0x50) return true;
    if (kind >= 0x40 && (kind & 15) >= MAX_LAYER) return false;
    if (record->event.pressed) {
        pending = id;
        pending_time = record->event.time;
        pending_code = code;
    } else if (id == pending) {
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
    }
    return false;
}
void ak820_tapping_cancel(void) {
    pending = NONE;
    for (uint8_t i = 0; i < SOURCES; ++i) {
        uint8_t state = source_state_get(i);
        source_state_set(i, (state & SOURCE_BLOCKED) | ((state & SOURCE_ACTIVE) << 1));
    }
}

#ifdef AK820_COMPACT_ONESHOT
/* One queued modifier set and one consuming source. While a consuming key
 * remains down, a new OSM works as a held modifier but cannot arm again. */
uint8_t ak820_oneshot_mods, ak820_oneshot_consumed;
uint8_t ak820_oneshot_target = NONE;
/* Macro delays can span a 16-bit rollover between foreground events. */
#ifdef AK820_QMK_SETTINGS
static uint32_t ak820_oneshot_time;
#endif
/* Only a new OSM press can leave an unused held source. Releasing it or
 * cancelling before the next key may leave one unnecessary scan pending. */
static ak820_flag_t oneshot_unmarked;
void ak820_oneshot_tick(void) {
#ifdef AK820_QMK_SETTINGS
    if (!ak820_oneshot_mods) return;
    uint16_t timeout = ak820_settings_oneshot_timeout();
    if (timeout && timer_elapsed32(ak820_oneshot_time) >= timeout) {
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
            uint8_t state = (ak820_source_state[id] | SOURCE_ONESHOT) & ~SOURCE_ONESHOT_USED;
            if (ak820_oneshot_target != NONE) state |= SOURCE_ONESHOT_USED;
            else oneshot_unmarked = true;
            ak820_source_state[id] = state;
            register_mods(mods);
        } else if (source_state_get(id) & SOURCE_ONESHOT) {
            /* Retire this physical source before calling the output path. */
            uint8_t state = ak820_source_state[id];
            ak820_source_state[id] = state & ~(SOURCE_ONESHOT | SOURCE_ONESHOT_USED);
            if (!(state & SOURCE_ONESHOT_USED)) {
                add_owned_mods(mods & ~ak820_oneshot_mods);
                ak820_oneshot_mods |= mods;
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
