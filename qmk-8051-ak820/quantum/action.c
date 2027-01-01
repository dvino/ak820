#include "sdcc_dummy_macros.h"
/*
Copyright 2012,2013 Jun Wako <wakojun@gmail.com>

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 2 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <http://www.gnu.org/licenses/>.
*/
#include <limits.h>

#include "host.h"
#include "keycode.h"
#include "keyboard.h"
#include "mousekey.h"
#include "programmable_button.h"
#include "command.h"
#include "led.h"
#include "action_layer.h"
#include "action_tapping.h"
#include "action_util.h"
#include "action.h"
#if defined(AK820_COMBO_AUTOSHIFT) && (!defined(AK820_COMPACT_COMBO) || !defined(AK820_COMPACT_AUTOSHIFT) || !defined(AK820_COMPACT_TAPPING))
#    error "AK820_COMBO_AUTOSHIFT requires compact Combo, Auto Shift and tapping"
#endif
#include "wait.h"
#include "qmk_settings.h"
#include "keycode_config.h"
#include "debug.h"
#include "quantum.h"
#ifdef AK820_COMPACT_TAP_DANCE
#    include "ak820_tap_dance.h"
#endif
#ifdef AK820_COMPACT_KEY_OVERRIDE
#    include "ak820_key_override.h"
#endif
#ifdef AK820_COMPACT_LEADER
#    include "ak820_leader.h"
#endif
#ifdef AK820_COMPACT_DYNAMIC_MACRO
#    include "ak820_dynamic_macro.h"
#endif
#ifdef AK820_COMPACT_TAPPING
#    include "ak820_tapping.h"
#    ifdef TRI_LAYER_ENABLE
#        include "process_tri_layer.h"
#    endif
#    ifdef AK820_COMPACT_AUTOSHIFT
#        include "ak820_autoshift.h"
#    endif
#    ifdef AK820_COMPACT_COMBO
#        include "ak820_combo.h"
#    endif
#endif

#ifdef BACKLIGHT_ENABLE
#    include "backlight.h"
#endif

#ifdef POINTING_DEVICE_ENABLE
#    include "pointing_device.h"
#endif

#if defined(ENCODER_ENABLE) && defined(ENCODER_MAP_ENABLE) && defined(SWAP_HANDS_ENABLE)
#    include "encoder.h"
#endif

int tp_buttons;

#if defined(RETRO_TAPPING) || defined(RETRO_TAPPING_PER_KEY) || (defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT))
int retro_tapping_counter = 0;
#endif

#if defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT) && !defined(NO_ACTION_TAPPING)
#    include "process_auto_shift.h"
#endif

#ifdef HOLD_ON_OTHER_KEY_PRESS_PER_KEY
__attribute__((weak)) bool get_hold_on_other_key_press(uint16_t keycode, keyrecord_t *record) {
    return false;
}
#endif

#ifdef RETRO_TAPPING_PER_KEY
__attribute__((weak)) bool get_retro_tapping(uint16_t keycode, keyrecord_t *record) {
    return false;
}
#endif

/** \brief Called to execute an action.
 *
 * FIXME: Needs documentation.
 */
void action_exec(keyevent_t event) {
#ifdef AK820_COMPACT_ONESHOT
    ak820_oneshot_tick();
#endif
#ifdef AK820_COMPACT_DYNAMIC_MACRO
    /* No command can start playback in an interrupt. Skip time extraction
     * and the model-large argument spill on idle physical and tick events. */
    if (dm_play) {
#    ifdef AK820_QMK_SETTINGS
        if (dm_play == 3 && event.pressed) dm_play = 0;
        else
#    endif
            ak820_dynamic_macro_task(event.time);
    }
#endif
#ifdef AK820_COMPACT_COMBO
    if (!ak820_combo_tick(event.time)) {
#    ifdef AK820_COMPACT_TAPPING
        ak820_tapping_discard(&event);
#    endif
        return;
    }
#endif
#ifdef AK820_COMPACT_TAPPING
    if (!ak820_tapping_before(&event)) return;
#    ifdef AK820_COMPACT_TAP_DANCE
    if (!ak820_tap_dance_before(&event)) return;
#    endif
#    ifdef AK820_COMPACT_AUTOSHIFT
#        ifdef AK820_COMBO_AUTOSHIFT
    if (!ak820_combo_before(&event)) return;
#        endif
    if (!ak820_autoshift_before(&event)) return;
#    endif
#endif
#if !defined(AK820_BOARD) || !defined(NO_DEBUG) || defined(RETRO_TAPPING) || defined(RETRO_TAPPING_PER_KEY) || (defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT))
    /* Retain the runtime predicate only when this block has observable work. */
    if (IS_EVENT(event)) {
        ac_dprintf("\n---- action_exec: start -----\n");
        ac_dprintf("EVENT: ");
        debug_event(event);
        ac_dprintf("\n");
#if defined(RETRO_TAPPING) || defined(RETRO_TAPPING_PER_KEY) || (defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT))
        retro_tapping_counter++;
#endif
    }
#endif

    if (event.pressed) {
        // clear the potential weak mods left by previously pressed keys
        clear_weak_mods();
    }

#ifdef SWAP_HANDS_ENABLE
    // Swap hands handles both keys and encoders, if ENCODER_MAP_ENABLE is defined.
    if (IS_EVENT(event)) {
        process_hand_swap(&event);
    }
#endif

    //keyrecord_t record = {.event = event};
    keyrecord_t record;
    AK820_COPY_RECORD(record.event, &event);
#ifdef AK820_COMPACT_TAPPING
    record.tap.count = 0;
#endif
#if defined(COMBO_ENABLE) || defined(REPEAT_KEY_ENABLE)
    /* Synthetic Repeat records carry an explicit keycode. Physical and
     * encoder events must always start with a fresh position lookup. */
    record.keycode = 0;
#endif

#ifndef NO_ACTION_ONESHOT
    if (keymap_config.oneshot_enable) {
if (QS_oneshot_timeout > 0) {
        if (has_oneshot_layer_timed_out()) {
            clear_oneshot_layer_state(ONESHOT_OTHER_KEY_PRESSED);
        }
        if (has_oneshot_mods_timed_out()) {
            clear_oneshot_mods();
        }
#        ifdef SWAP_HANDS_ENABLE
        if (has_oneshot_swaphands_timed_out()) {
            clear_oneshot_swaphands();
        }
#        endif
}
    }
#endif

#ifndef NO_ACTION_TAPPING
#    if defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT)
    if (event.pressed) {
        retroshift_poll_time(&event);
    }
#    endif
    if (IS_NOEVENT(record.event) || pre_process_record_quantum(&record)) {
        action_tapping_process(record);
    }
#else
    if (IS_NOEVENT(record.event) || pre_process_record_quantum(&record)) {
#ifdef AK820_COMPACT_TAPPING
        if (!ak820_tapping_process(&record)) return;
#    ifdef AK820_COMPACT_AUTOSHIFT
        if (!ak820_autoshift_process(&record)) return;
#    endif
#endif
        process_record(&record);
    }
#if !defined(AK820_BOARD) || !defined(NO_DEBUG)
    if (IS_EVENT(record.event)) {
        ac_dprintf("processed: ");
        debug_record(record);
        dprintln();
    }
#endif
#endif
#ifdef AK820_COMPACT_LEADER
    /* Only idle ticks dispatch macros, after every use of event/record.
     * Extended macros re-enter action_exec and overwrite SDCC static locals. */
    if (IS_NOEVENT(event)) ak820_leader_task(event.time);
#endif
}

#ifdef AK820_PH_ACTION_SEAM
void ak820_ph_action_continue(ak820_ph_action_context_t AK820_RECORD_MEM *context)
#    ifdef __SDCC_mcs51
    __reentrant
#    endif
{
#ifdef AK820_COMPACT_ONESHOT
    ak820_oneshot_tick();
#endif
#ifdef AK820_COMPACT_DYNAMIC_MACRO
    ak820_dynamic_macro_task(context->event.time);
#endif
#ifdef AK820_COMPACT_COMBO
    if (!ak820_combo_tick(context->event.time)) {
#    ifdef AK820_COMPACT_TAPPING
        ak820_tapping_discard(&context->event);
#    endif
        return;
    }
#endif
#ifdef AK820_COMPACT_TAPPING
    if (!ak820_tapping_before(&context->event)) return;
#    ifdef AK820_COMPACT_TAP_DANCE
    if (!ak820_tap_dance_before(&context->event)) return;
#    endif
#    ifdef AK820_COMPACT_AUTOSHIFT
#        ifdef AK820_COMBO_AUTOSHIFT
    if (!ak820_combo_before(&context->event)) return;
#        endif
    if (!ak820_autoshift_before(&context->event)) return;
#    endif
#endif
#if !defined(AK820_BOARD) || !defined(NO_DEBUG) || defined(RETRO_TAPPING) || defined(RETRO_TAPPING_PER_KEY) || (defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT))
    /* Retain the runtime predicate only when this block has observable work. */
    if (IS_EVENT(context->event)) {
        ac_dprintf("\n---- action_exec: start -----\n");
        ac_dprintf("EVENT: ");
        debug_event(context->event);
        ac_dprintf("\n");
#if defined(RETRO_TAPPING) || defined(RETRO_TAPPING_PER_KEY) || (defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT))
        retro_tapping_counter++;
#endif
    }
#endif

    if (context->event.pressed) {
        // clear the potential weak mods left by previously pressed keys
        clear_weak_mods();
    }

#ifdef SWAP_HANDS_ENABLE
    // Swap hands handles both keys and encoders, if ENCODER_MAP_ENABLE is defined.
    if (IS_EVENT(context->event)) {
        process_hand_swap(&context->event);
    }
#endif

    //keyrecord_t record = {.event = event};
    context->record.event = context->event;
#ifdef AK820_COMPACT_TAPPING
    context->record.tap.count = 0;
#endif
#if defined(COMBO_ENABLE) || defined(REPEAT_KEY_ENABLE)
    /* Synthetic Repeat records carry an explicit keycode. Physical and
     * encoder events must always start with a fresh position lookup. */
    context->record.keycode = 0;
#endif

#ifndef NO_ACTION_ONESHOT
    if (keymap_config.oneshot_enable) {
if (QS_oneshot_timeout > 0) {
        if (has_oneshot_layer_timed_out()) {
            clear_oneshot_layer_state(ONESHOT_OTHER_KEY_PRESSED);
        }
        if (has_oneshot_mods_timed_out()) {
            clear_oneshot_mods();
        }
#        ifdef SWAP_HANDS_ENABLE
        if (has_oneshot_swaphands_timed_out()) {
            clear_oneshot_swaphands();
        }
#        endif
}
    }
#endif

#ifndef NO_ACTION_TAPPING
#    if defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT)
    if (context->event.pressed) {
        retroshift_poll_time(&context->event);
    }
#    endif
    if (IS_NOEVENT(context->record.event) || pre_process_record_quantum(&context->record)) {
        action_tapping_process(context->record);
    }
#else
    if (IS_NOEVENT(context->record.event) || pre_process_record_quantum(&context->record)) {
#ifdef AK820_COMPACT_TAPPING
        if (!ak820_tapping_process(&context->record)) return;
#    ifdef AK820_COMPACT_AUTOSHIFT
        if (!ak820_autoshift_process(&context->record)) return;
#    endif
#endif
        process_record(&context->record);
    }
#if !defined(AK820_BOARD) || !defined(NO_DEBUG)
    if (IS_EVENT(context->record.event)) {
        ac_dprintf("processed: ");
        debug_record(context->record);
        dprintln();
    }
#endif
#endif
#ifdef AK820_COMPACT_LEADER
    /* Only idle ticks dispatch macros, after every use of event/record.
     * Extended macros re-enter action_exec and overwrite SDCC static locals. */
    if (IS_NOEVENT(context->event)) ak820_leader_task(context->event.time);
#endif
}

#endif

#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
#if defined(__SDCC_MODEL_LARGE)
_Static_assert(sizeof(keyevent_t) == 6, "event snapshot ABI");
void ak820_action_exec(const keyevent_t __xdata *event) __naked {
    event;
    __asm
        movx a,@dptr
        mov r2,a
        inc dptr
        movx a,@dptr
        mov r3,a
        inc dptr
        movx a,@dptr
        mov r4,a
        inc dptr
        movx a,@dptr
        mov r5,a
        inc dptr
        movx a,@dptr
        mov r6,a
        inc dptr
        movx a,@dptr
        mov r7,a
        mov dptr,#_action_exec_PARM_1
        mov a,r2
        movx @dptr,a
        inc dptr
        mov a,r3
        movx @dptr,a
        inc dptr
        mov a,r4
        movx @dptr,a
        inc dptr
        mov a,r5
        movx @dptr,a
        inc dptr
        mov a,r6
        movx @dptr,a
        inc dptr
        mov a,r7
        movx @dptr,a
        ljmp _action_exec
    __endasm;
}
#else
void ak820_action_exec(const keyevent_t __xdata *event) {
    /* A named snapshot also avoids SDCC bug #4054: passing *event directly
     * by value dereferences it twice. Freeze it before any event callbacks. */
    keyevent_t snapshot = *event;
    action_exec(snapshot);
}
#endif
#endif

#ifdef SWAP_HANDS_ENABLE
extern const keypos_t PROGMEM hand_swap_config[MATRIX_ROWS][MATRIX_COLS];
#    ifdef ENCODER_MAP_ENABLE
extern const uint8_t PROGMEM encoder_hand_swap_config[NUM_ENCODERS];
#    endif // ENCODER_MAP_ENABLE

bool swap_hands = false;
bool swap_held  = false;

bool should_swap_hands(size_t index, uint8_t *swap_state, bool pressed) {
    size_t  array_index = index / (CHAR_BIT);
    size_t  bit_index   = index % (CHAR_BIT);
    uint8_t bit_val     = 1 << bit_index;
    bool    do_swap     = pressed ? swap_hands : swap_state[array_index] & bit_val;
    return do_swap;
}

void set_swap_hands_state(size_t index, uint8_t *swap_state, bool on) {
    size_t  array_index = index / (CHAR_BIT);
    size_t  bit_index   = index % (CHAR_BIT);
    uint8_t bit_val     = 1 << bit_index;
    if (on) {
        swap_state[array_index] |= bit_val;
    } else {
        swap_state[array_index] &= ~bit_val;
    }
}

void swap_hands_on(void) {
    swap_hands = true;
}

void swap_hands_off(void) {
    swap_hands = false;
}

void swap_hands_toggle(void) {
    swap_hands = !swap_hands;
}

bool is_swap_hands_on(void) {
    return swap_hands;
}

/** \brief Process Hand Swap
 *
 * FIXME: Needs documentation.
 */
void process_hand_swap(keyevent_t *event) {
    keypos_t pos = event->key;
    if (IS_KEYEVENT(*event) && pos.row < MATRIX_ROWS && pos.col < MATRIX_COLS) {
        static uint8_t matrix_swap_state[((MATRIX_ROWS * MATRIX_COLS) + (CHAR_BIT)-1) / (CHAR_BIT)];
        size_t         index   = (size_t)(pos.row * MATRIX_COLS) + pos.col;
        bool           do_swap = should_swap_hands(index, matrix_swap_state, event->pressed);
        if (do_swap) {
            event->key.row = pgm_read_byte(&hand_swap_config[pos.row][pos.col].row);
            event->key.col = pgm_read_byte(&hand_swap_config[pos.row][pos.col].col);
            set_swap_hands_state(index, matrix_swap_state, true);
        } else {
            set_swap_hands_state(index, matrix_swap_state, false);
        }
    }
#    ifdef ENCODER_MAP_ENABLE
    else if (IS_ENCODEREVENT(*event) && (pos.row == KEYLOC_ENCODER_CW || pos.row == KEYLOC_ENCODER_CCW)) {
        static uint8_t encoder_swap_state[((NUM_ENCODERS) + (CHAR_BIT)-1) / (CHAR_BIT)];
        size_t         index   = pos.col;
        bool           do_swap = should_swap_hands(index, encoder_swap_state, event->pressed);
        if (do_swap) {
            event->key.row = pos.row;
            event->key.col = pgm_read_byte(&encoder_hand_swap_config[pos.col]);
            set_swap_hands_state(index, encoder_swap_state, true);
        } else {
            set_swap_hands_state(index, encoder_swap_state, false);
        }
    }
#    endif // ENCODER_MAP_ENABLE
}
#endif

#if !defined(NO_ACTION_LAYER) && !defined(STRICT_LAYER_RELEASE)
bool disable_action_cache = false;

void process_record_nocache(keyrecord_t AK820_RECORD_MEM *record) {
    disable_action_cache = true;
    process_record(record);
    disable_action_cache = false;
}
#else
void process_record_nocache(keyrecord_t AK820_RECORD_MEM *record) {
    process_record(record);
}
#endif

#ifndef __SDCC
__attribute__((weak)) bool process_record_quantum(keyrecord_t AK820_RECORD_MEM *record) {
    return true;
}

__attribute__((weak)) void post_process_record_quantum(keyrecord_t AK820_RECORD_MEM *record) {}
#endif

#ifndef NO_ACTION_TAPPING
/** \brief Allows for handling tap-hold actions immediately instead of waiting for TAPPING_TERM or another keypress.
 *
 * FIXME: Needs documentation.
 */
void process_record_tap_hint(keyrecord_t *record) {
    if (!IS_KEYEVENT(record->event)) {
        return;
    }

    action_t action;
    action.code = layer_switch_get_action(record->event.key);

    switch (action.kind.id) {
#    ifdef SWAP_HANDS_ENABLE
        case ACT_SWAP_HANDS:
            switch (action.swap.code) {
                case OP_SH_ONESHOT:
                    break;
                case OP_SH_TAP_TOGGLE:
                default:
                    swap_hands = !swap_hands;
                    swap_held  = true;
            }
            break;
#    endif
    }
}
#endif

/** \brief Take a key event (key press or key release) and processes it.
 *
 * FIXME: Needs documentation.
 */
#if defined(AK820_COMPACT_ONESHOT) && defined(__SDCC_mcs51)
/* SDCC model-large locals can be shared across nested process_record
 * calls. The dispatch below saves the release owner on the CPU stack. */
static volatile __data uint8_t oneshot_source;
#endif
void process_record(keyrecord_t AK820_RECORD_MEM *record_argument) {
#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
    /* All retained board callers own model-large XDATA records. */
    keyrecord_t __xdata *record = (keyrecord_t __xdata *)record_argument;
#else
    keyrecord_t *record = record_argument;
#endif
    if (IS_NOEVENT(record->event)) {
        return;
    }

#ifdef AK820_COMPACT_ONESHOT
    /* Resolve once for recording, One Shot and the downstream processors. */
    uint16_t current_keycode = get_record_keycode(record, true);
#    ifdef AK820_COMPACT_DYNAMIC_MACRO
    if ((current_keycode >> 8) == 0x7c &&
        ((record->event.key.row < MATRIX_ROWS && record->event.key.col < MATRIX_COLS) ||
         ((record->event.key.row == KEYLOC_ENCODER_CW || record->event.key.row == KEYLOC_ENCODER_CCW) &&
          !record->event.key.col)) && !ak820_macro_primitive &&
        !ak820_dynamic_macro_process(current_keycode, record->event.pressed)) return;
#    endif
#    ifdef __SDCC_mcs51
    oneshot_source = ak820_tapping_source_ptr(&record->event.key);
#    else
    uint8_t oneshot_source = ak820_tapping_source(record->event.key);
#    endif
    bool oneshot_pressed = record->event.pressed;
    record->keycode = current_keycode;
    if (!ak820_oneshot_process(current_keycode, oneshot_source, oneshot_pressed)) return;
    if (oneshot_pressed) oneshot_source = 255;
#    ifdef __SDCC_mcs51
    __asm
        push _oneshot_source
    __endasm;
#    endif
    if (!process_record_quantum_helper(current_keycode, record)) goto oneshot_done;
#else
#    ifdef AK820_COMPACT_DYNAMIC_MACRO
    if (record->event.key.row < MATRIX_ROWS && record->event.key.col < MATRIX_COLS && !ak820_macro_primitive &&
        !ak820_dynamic_macro_process(get_record_keycode(record, true), record->event.pressed)) return;
#    endif
    if (!process_record_quantum(record)) {
#ifndef NO_ACTION_ONESHOT
        if (is_oneshot_layer_active() && record->event.pressed && keymap_config.oneshot_enable) {
            clear_oneshot_layer_state(ONESHOT_OTHER_KEY_PRESSED);
        }
#endif
        return;
    }
#endif

#ifdef AK820_COMPACT_DYNAMIC_MACRO
    ak820_dynamic_macro_source = record->event.key.row < MATRIX_ROWS && record->event.key.col < MATRIX_COLS && !get_repeat_key_count() && !ak820_macro_primitive;
#endif
    process_record_handler(record);
#ifdef AK820_COMPACT_DYNAMIC_MACRO
    ak820_dynamic_macro_source = false;
#endif
#if !defined(AK820_BOARD) || !defined(__SDCC_mcs51)
    post_process_record_quantum(record);
#endif
#ifdef AK820_COMPACT_ONESHOT
oneshot_done:
#    ifdef __SDCC_mcs51
    __asm
        pop _oneshot_source
    __endasm;
#    endif
    ak820_oneshot_post(oneshot_source);
#endif
}

/* Used by the compact direct dispatcher before its definition below. */
void register_mouse(uint8_t mouse_keycode, bool pressed);

void process_record_handler(keyrecord_t AK820_RECORD_MEM *record_argument) {
#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
    /* All retained AK820 records are model-large XDATA objects. The
     * core declaration carries that address space on this target. */
    keyrecord_t __xdata *record = (keyrecord_t __xdata *)record_argument;
#else
    keyrecord_t *record = record_argument;
#endif
#if defined(AK820_BOARD) && defined(LAYER_STATE_8BIT) && defined(NO_DEBUG) && defined(AK820_COMPACT_TAPPING) && defined(NO_ACTION_TAPPING) && defined(NO_ACTION_ONESHOT) && !defined(NO_ACTION_LAYER) && !defined(MAGIC_KEYCODE_ENABLE) && !defined(LEGACY_MAGIC_HANDLING) && !defined(SWAP_HANDS_ENABLE) && !defined(NO_ACTION_TAPPING_MODTAP_MODS) && !defined(NO_ACTION_TAPPING_TAP_TOGGLE_MO) && defined(EXTRAKEY_ENABLE) && (defined(COMBO_ENABLE) || defined(REPEAT_KEY_ENABLE))
    /* The compact engines have already consumed MT/LT and One Shot. Decode
     * the original keycode directly, retaining every leaf call and its order.
     * Keep the raw action API below for callers with explicit action codes. */

    uint16_t keycode = record->keycode;
    if (!keycode) keycode = ak820_resolve_key(AK820_KEYPOS_VALUE(record->event.key), record->event.pressed);
    uint8_t hi = keycode >> 8, lo = keycode, mods = 0, group, layer;
    bool pressed = record->event.pressed;
    if (!hi) {
        if ((lo >= KC_A && lo <= KC_EXSEL) || (lo >= KC_LEFT_CTRL && lo <= KC_RIGHT_GUI) || lo == KC_TRANSPARENT) goto ordinary;
        if (lo >= KC_SYSTEM_POWER && lo <= KC_LAUNCHPAD) {
            if (record->keycode >= KC_SYSTEM_POWER && record->keycode <= KC_LAUNCHPAD) {
                owned_usage_key((uint8_t)record->keycode, pressed);
            } else if (lo <= KC_SYSTEM_WAKE) {
                host_system_send(pressed ? KEYCODE2SYSTEM(lo) : 0);
            } else {
                host_consumer_send(pressed ? KEYCODE2CONSUMER(lo) : 0);
            }
            return;
        }
        if (lo >= KC_MS_UP && lo <= KC_MS_ACCEL2) register_mouse(lo, pressed);
        return;
    }
    if (hi < 0x20) {
        mods = hi & 15;
        if (hi & 16) mods <<= 4;
        goto ordinary;
    }
    if (hi < 0x50) return;
    if (hi < 0x52) {
        layer = ((hi & 1) << 3) | (lo >> 5);
        mods = lo & 31;
        if (mods & 16) mods <<= 4;
        if (pressed) {
            layer_hold_on(layer);
            register_mods(mods);
        } else {
            unregister_mods(mods);
            layer_hold_off(layer);
        }
        goto led;
    }
    if (hi != 0x52) return;
    layer = lo & 31;
    group = lo >> 5;
    if (group == 1) {
        if (pressed) layer_hold_on(layer); else layer_hold_off(layer);
        return;
    }
    if (group == 5) {
        mods = layer & 15;
        if (layer & 16) mods <<= 4;
        lo = 0;
        goto ordinary;
    }
    uint8_t mask = layer < 8 ? (uint8_t)(1u << layer) : 0;
    if (!group) {
        if (pressed) layer_state_set(mask);
    } else if (group == 2) {
        if (!pressed) default_layer_set(mask);
    } else if (group == 3 || group == 6) {
        if (!pressed) layer_xor(mask);
    } else {
        return;
    }
led:
#if !defined(__SDCC_mcs51)
    led_set(host_keyboard_leds());
#endif
    return;
ordinary:
    if (pressed) {
        if (mods) {
            if (IS_MODIFIER_KEYCODE(lo) || lo == KC_NO) add_owned_mods(mods); else add_owned_weak_mods(mods);
            send_keyboard_report();
        }
        register_code(lo);
    } else {
        unregister_code(lo);
        if (mods) {
            if (IS_MODIFIER_KEYCODE(lo) || lo == KC_NO) del_owned_mods(mods); else del_owned_weak_mods(mods);
            send_keyboard_report();
        }
    }

#else
    //dprint("process_record_handler");
#if defined(COMBO_ENABLE) || defined(REPEAT_KEY_ENABLE)
    action_t action;
    if (record->keycode) {
        action.code = action_for_keycode(record->keycode);
    } else {
#ifdef AK820_BOARD
        action.code = action_for_keycode(ak820_resolve_key(AK820_KEYPOS_VALUE(record->event.key), record->event.pressed));
#else
        action.code = store_or_get_action(record->event.pressed, record->event.key);
#endif
    }
#else
    action_t action;
    action.code = store_or_get_action(record->event.pressed, record->event.key);
#endif
    ac_dprintf("ACTION: ");
    debug_action(action);
#ifndef NO_ACTION_LAYER
    ac_dprintf(" layer_state: ");
    layer_debug();
    ac_dprintf(" default_layer_state: ");
    default_layer_debug();
#endif
    ac_dprintf("\n");
    //ac_dprintf("raw action:%x\n",*((uint16_t *)&action));

    process_action(record, action);
#endif
}

/**
 * @brief handles all the messy mouse stuff
 *
 * Handles all the edgecases and special stuff that is needed for coexistense
 * of the multiple mouse subsystems.
 *
 * @param mouse_keycode[in] uint8_t mouse keycode
 * @param pressed[in] bool
 */

void register_mouse(uint8_t mouse_keycode, bool pressed) {
#ifdef MOUSEKEY_ENABLE
    // if mousekeys is enabled, let it do the brunt of the work
    if (pressed) {
        mousekey_on(mouse_keycode);
    } else {
        mousekey_off(mouse_keycode);
    }
    // should mousekeys send report, or does something else handle this?
    switch (mouse_keycode) {
#    if defined(PS2_MOUSE_ENABLE) || defined(POINTING_DEVICE_ENABLE)
        case KC_MS_BTN1:
        case KC_MS_BTN2:
        case KC_MS_BTN3:
        case KC_MS_BTN4:
        case KC_MS_BTN5:
        case KC_MS_BTN6:
        case KC_MS_BTN7:
        case KC_MS_BTN8:
            // let pointing device handle the buttons
            // expand if/when it handles more of the code
#        if defined(POINTING_DEVICE_ENABLE)
            pointing_device_keycode_handler(mouse_keycode, pressed);
#        endif
            break;
#    endif
        default:
            mousekey_send();
            break;
    }
#elif defined(POINTING_DEVICE_ENABLE)
    // if mousekeys isn't enabled, and pointing device is enabled, then
    // let pointing device do all the heavy lifting, then
    if (IS_MOUSE_KEYCODE(mouse_keycode)) {
        pointing_device_keycode_handler(mouse_keycode, pressed);
    }
#endif

#ifdef PS2_MOUSE_ENABLE
    // make sure that ps2 mouse has button report synced
    if (KC_MS_BTN1 <= mouse_keycode && mouse_keycode <= KC_MS_BTN3) {
        uint8_t tmp_button_msk = MOUSE_BTN_MASK(mouse_keycode - KC_MS_BTN1);
        tp_buttons             = pressed ? tp_buttons | tmp_button_msk : tp_buttons & ~tmp_button_msk;
    }
#endif
}

/** \brief Take an action and processes it.
 *
 * FIXME: Needs documentation.
 */
void process_action(keyrecord_t AK820_RECORD_MEM *record_argument, action_t action) {
#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
    keyrecord_t __xdata *record = (keyrecord_t __xdata *)record_argument;
#else
    keyrecord_t *record = record_argument;
#endif
    bool pressed;
    uint8_t mods;
    pressed = record->event.pressed;
#ifndef NO_ACTION_TAPPING
    uint8_t tap_count;
    tap_count = record->tap.count;
#endif

#ifndef NO_ACTION_ONESHOT
    bool do_release_oneshot = false;
    // notice we only clear the one shot layer if the pressed key is not a modifier.
    if (is_oneshot_layer_active() && pressed &&
        (action.kind.id == ACT_USAGE || !(IS_MODIFIER_KEYCODE(action.key.code)
#    ifndef NO_ACTION_TAPPING
                                          || (tap_count == 0 && (action.kind.id == ACT_LMODS_TAP || action.kind.id == ACT_RMODS_TAP))
#    endif
                                              ))
#    ifdef SWAP_HANDS_ENABLE
        && !(action.kind.id == ACT_SWAP_HANDS && action.swap.code == OP_SH_ONESHOT)
#    endif
        && keymap_config.oneshot_enable) {
        clear_oneshot_layer_state(ONESHOT_OTHER_KEY_PRESSED);
        do_release_oneshot = !is_oneshot_layer_active();
    }
#endif

    switch (action.kind.id) {
        /* Key and Mods */
        case ACT_LMODS:
        case ACT_RMODS: {
            mods = (action.kind.id == ACT_LMODS) ? action.key.mods : action.key.mods << 4;
        ordinary_modifier_action:
            if (pressed) {
                if (mods) {
                    if (IS_MODIFIER_KEYCODE(action.key.code) || action.key.code == KC_NO) {
                        // e.g. LSFT(KC_LEFT_GUI): we don't want the LSFT to be weak as it would make it useless.
                        // This also makes LSFT(KC_LEFT_GUI) behave exactly the same as LGUI(KC_LEFT_SHIFT).
                        // Same applies for some keys like KC_MEH which are declared as MEH(KC_NO).
                        add_owned_mods(mods);
                    } else {
                        add_owned_weak_mods(mods);
                    }
                    send_keyboard_report();
                }
                register_code(action.key.code);
            } else {
                unregister_code(action.key.code);
                if (mods) {
                    if (IS_MODIFIER_KEYCODE(action.key.code) || action.key.code == KC_NO) {
                        del_owned_mods(mods);
                    } else {
                        del_owned_weak_mods(mods);
                    }
                    send_keyboard_report();
                }
            }
        } break;
        case ACT_LMODS_TAP:
        case ACT_RMODS_TAP: {
#ifndef NO_ACTION_TAPPING
            mods = (action.kind.id == ACT_LMODS_TAP) ? action.key.mods : action.key.mods << 4;
            switch (action.layer_tap.code) {
#    ifndef NO_ACTION_ONESHOT
                case MODS_ONESHOT:
                    // Oneshot modifier
                    if (!keymap_config.oneshot_enable) {
                        goto ordinary_modifier_action;
                    } else {
                        if (pressed) {
                            if (tap_count == 0) {
                                // Not a tap, but a hold: register the held mod
                                ac_dprintf("MODS_TAP: Oneshot: 0\n");
                                register_mods(mods);
                            } else if (tap_count == 1) {
                                ac_dprintf("MODS_TAP: Oneshot: start\n");
                                add_oneshot_mods(mods);
                            } else if (QS_oneshot_tap_toggle > 1 && tap_count == QS_oneshot_tap_toggle) {
                                ac_dprintf("MODS_TAP: Toggling oneshot");
                                register_mods(mods);
                                del_oneshot_mods(mods);
                                add_oneshot_locked_mods(mods);
                            }
                        } else {
                            if (tap_count == 0 || (QS_oneshot_tap_toggle > 1 && tap_count == 1 && (mods & get_mods()))) {
                                // Release hold/lock and every modifier variant through one tail.
                                unregister_mods(mods);
                                del_oneshot_mods(mods);
                                del_oneshot_locked_mods(mods);
                            }
                        }
                    }
                    break;
#    endif
                case MODS_TAP_TOGGLE:
                    if (pressed) {
                        if (tap_count <= QS_tapping_toggle) {
                            register_mods(mods);
                        }
                    } else {
                        if (tap_count < QS_tapping_toggle) {
                            unregister_mods(mods);
                        }
                    }
                    break;
                default:
#    ifdef HOLD_ON_OTHER_KEY_PRESS_PER_KEY
                    if (pressed && tap_count > 0 &&
                        get_hold_on_other_key_press(get_event_keycode(record->event, false), record) &&
                        record->tap.interrupted) {
                        record->tap.count = 0;
                        register_mods(mods);
                        break;
                    }
#    endif
                    if (tap_count > 0) {
                        goto ordinary_tap_action;
                    }
                    if (pressed) {
                        register_mods(mods);
                    } else {
#    if defined(RETRO_TAPPING) && defined(DUMMY_MOD_NEUTRALIZER_KEYCODE)
                        if (retro_tapping_counter == 2) {
                            neutralize_flashing_modifiers(get_mods());
                        }
#    endif
                        unregister_mods(mods);
                    }
                    break;
            }
#endif // NO_ACTION_TAPPING
        } break;
#ifdef EXTRAKEY_ENABLE
        /* other HID usage */
        case ACT_USAGE:
#ifdef AK820_COMPACT_TAPPING
            /* The only pipeline caller decodes this frozen record. In the
             * supported profile ACT_USAGE comes only from basic A5..C2;
             * encoded modifiers use register_code instead. Keep the raw
             * action API when a caller has no corresponding basic record. */
            if (record->keycode >= KC_SYSTEM_POWER && record->keycode <= KC_LAUNCHPAD) {
                owned_usage_key((uint8_t)record->keycode, pressed);
                break;
            }
#endif
            switch (action.usage.page) {
                case PAGE_SYSTEM:
                    host_system_send(pressed ? action.usage.code : 0);
                    break;
                case PAGE_CONSUMER:
                    host_consumer_send(pressed ? action.usage.code : 0);
                    break;
            }
            break;
#endif // EXTRAKEY_ENABLE
        /* Mouse key */
        case ACT_MOUSEKEY:
            register_mouse(action.key.code, pressed);
            break;
#ifndef NO_ACTION_LAYER
        case ACT_LAYER: {
            uint8_t on = action.layer_bitop.on;
            /* Both layer banks use the same mask. Keep their separate setters
             * so held-layer ownership and default-layer hooks are preserved. */
            if (on ? (pressed ? (on & ON_PRESS) : (on & ON_RELEASE)) : !pressed) {
                uint8_t shift = action.layer_bitop.part * 4;
                layer_state_t bits = ((layer_state_t)action.layer_bitop.bits) << shift;
                layer_state_t mask = action.layer_bitop.xbit ? ~(((layer_state_t)0xf) << shift) : 0;
                bits |= mask;
                if (!on) {
                    switch (action.layer_bitop.op) {
                        case OP_BIT_AND: default_layer_and(bits); break;
                        case OP_BIT_OR: default_layer_or(bits); break;
                        case OP_BIT_XOR: default_layer_xor(bits); break;
                        case OP_BIT_SET: default_layer_set(bits); break;
                    }
                } else {
                    switch (action.layer_bitop.op) {
                        case OP_BIT_AND: layer_and(bits); break;
                        case OP_BIT_OR: layer_or(bits); break;
                        case OP_BIT_XOR: layer_xor(bits); break;
                        case OP_BIT_SET: layer_state_set(bits); break;
                    }
                }
            }
            break;
        }
        case ACT_LAYER_MODS:
            if (pressed) {
                layer_hold_on(action.layer_mods.layer);
                register_mods(action.layer_mods.mods);
            } else {
                unregister_mods(action.layer_mods.mods);
                layer_hold_off(action.layer_mods.layer);
            }
            break;
        case ACT_LAYER_TAP:
        case ACT_LAYER_TAP_EXT:
            switch (action.layer_tap.code) {
#    ifndef NO_ACTION_TAPPING
                case OP_TAP_TOGGLE:
                    /* tap toggle */
                    if (pressed) {
                        if (tap_count < QS_tapping_toggle) {
                            layer_invert(action.layer_tap.val);
                        }
                    } else {
                        if (tap_count <= QS_tapping_toggle) {
                            layer_invert(action.layer_tap.val);
                        }
                    }
                    break;
#    endif
                case OP_ON_OFF:
                momentary_layer_action:
                    pressed ? layer_hold_on(action.layer_tap.val) : layer_hold_off(action.layer_tap.val);
                    break;
                case OP_OFF_ON:
                    pressed ? layer_off(action.layer_tap.val) : layer_on(action.layer_tap.val);
                    break;
                case OP_SET_CLEAR:
                    pressed ? layer_move(action.layer_tap.val) : layer_clear();
                    break;
#    if !defined(NO_ACTION_ONESHOT) && !defined(NO_ACTION_TAPPING)
                case OP_ONESHOT:
                    // Oneshot modifier
                    if (!keymap_config.oneshot_enable) {
                        goto momentary_layer_action;
                    } else {
if (QS_oneshot_tap_toggle > 1) {
                        do_release_oneshot = false;
                        if (pressed) {
                            if (get_oneshot_layer_state() == ONESHOT_TOGGLED) {
                                reset_oneshot_layer();
                                layer_off(action.layer_tap.val);
                                break;
                            } else if (tap_count < QS_oneshot_tap_toggle) {
                                layer_on(action.layer_tap.val);
                                set_oneshot_layer(action.layer_tap.val, ONESHOT_START);
                            }
                        } else {
                            if (tap_count >= QS_oneshot_tap_toggle) {
                                reset_oneshot_layer();
                                set_oneshot_layer(action.layer_tap.val, ONESHOT_TOGGLED);
                            } else {
                                clear_oneshot_layer_state(ONESHOT_PRESSED);
                            }
                        }
} else {
                        if (pressed) {
                            layer_on(action.layer_tap.val);
                            set_oneshot_layer(action.layer_tap.val, ONESHOT_START);
                        } else {
                            clear_oneshot_layer_state(ONESHOT_PRESSED);
                            if (tap_count > 1) {
                                clear_oneshot_layer_state(ONESHOT_OTHER_KEY_PRESSED);
                            }
                        }
}
                    }
#    else  // NO_ACTION_ONESHOT && NO_ACTION_TAPPING
                    if (pressed) {
                        layer_on(action.layer_tap.val);
                    } else {
                        layer_off(action.layer_tap.val);
                    }
#    endif // !defined(NO_ACTION_ONESHOT) && !defined(NO_ACTION_TAPPING)
                    break;
                default:
#    ifndef NO_ACTION_TAPPING /* tap key */
                    if (tap_count > 0) {
                        goto ordinary_tap_action;
                    }
                    goto momentary_layer_action;
#    else
                    if (pressed) {
                        ac_dprintf("KEYMAP_TAP_KEY: Tap: register_code\n");
                        register_code(action.layer_tap.code);
                    } else {
                        ac_dprintf("KEYMAP_TAP_KEY: Tap: unregister_code\n");
                        if (action.layer_tap.code == KC_CAPS) {
                            wait_ms(TAP_HOLD_CAPS_DELAY);
                        } else {
                            wait_ms(TAP_CODE_DELAY);
                        }
                        unregister_code(action.layer_tap.code);
                    }
#    endif
                    break;
            }
            break;
#endif // NO_ACTION_LAYER

#ifdef SWAP_HANDS_ENABLE
        case ACT_SWAP_HANDS:
            switch (action.swap.code) {
                case OP_SH_TOGGLE:
                    if (pressed) {
                        swap_hands = !swap_hands;
                    }
                    break;
                case OP_SH_ON_OFF:
                    swap_hands = pressed;
                    break;
                case OP_SH_OFF_ON:
                    swap_hands = !pressed;
                    break;
                case OP_SH_ON:
                    if (!pressed) {
                        swap_hands = true;
                    }
                    break;
                case OP_SH_OFF:
                    if (!pressed) {
                        swap_hands = false;
                    }
                    break;
#    ifndef NO_ACTION_ONESHOT
                case OP_SH_ONESHOT:
                    if (pressed) {
                        set_oneshot_swaphands();
                    } else {
                        release_oneshot_swaphands();
                    }
                    break;
#    endif

#    ifndef NO_ACTION_TAPPING
                case OP_SH_TAP_TOGGLE:
                    /* tap toggle */

                    if (pressed) {
                        if (swap_held) {
                            swap_held = false;
                        } else {
                            swap_hands = !swap_hands;
                        }
                    } else {
                        if (tap_count < QS_tapping_toggle) {
                            swap_hands = !swap_hands;
                        }
                    }
                    break;
                default:
                    /* tap key */
                    if (tap_count > 0) {
                        if (swap_held) {
                            swap_hands = !swap_hands; // undo hold set up in _tap_hint
                            swap_held  = false;
                        }
                        if (pressed) {
                            register_code(action.swap.code);
                        } else {
                            qs_wait_ms(QS_tap_code_delay);
                            unregister_code(action.swap.code);
                            *record = (keyrecord_t){}; // hack: reset tap mode
                        }
                    } else {
                        if (swap_held && !pressed) {
                            swap_hands = !swap_hands; // undo hold set up in _tap_hint
                            swap_held  = false;
                        }
                    }
#    endif
            }
#endif
        default:
            break;
    }

#ifndef NO_ACTION_TAPPING
    goto action_complete;
ordinary_tap_action:
    // MT and LT share the same basic tap output, including the release delay.
    if (pressed) {
        register_code(action.key.code);
    } else {
        if (action.key.code == KC_CAPS_LOCK) {
            qs_wait_ms(QS_tap_hold_caps_delay);
        } else {
            qs_wait_ms(QS_tap_code_delay);
        }
        unregister_code(action.key.code);
    }
action_complete:
#endif

#ifndef NO_ACTION_LAYER
    // if this event is a layer action, update the leds
    switch (action.kind.id) {
        case ACT_LAYER:
        case ACT_LAYER_MODS:
#    ifndef NO_ACTION_TAPPING
        case ACT_LAYER_TAP:
        case ACT_LAYER_TAP_EXT:
#    endif
            led_set(host_keyboard_leds());
            break;
        default:
            break;
    }
#endif

#ifndef NO_ACTION_TAPPING
#    if defined(RETRO_TAPPING) || defined(RETRO_TAPPING_PER_KEY) || (defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT))
    if (!is_tap_action(action)) {
        retro_tapping_counter = 0;
    } else {
        if (pressed) {
            if (tap_count > 0) {
                retro_tapping_counter = 0;
            }
        } else {
            if (tap_count > 0) {
                retro_tapping_counter = 0;
            } else {
                if (
#        ifdef RETRO_TAPPING_PER_KEY
                    get_retro_tapping(get_event_keycode(record->event, false), record) &&
#        endif
                    retro_tapping_counter == 2) {
#        if defined(AUTO_SHIFT_ENABLE) && defined(RETRO_SHIFT)
                    process_auto_shift(action.layer_tap.code, record);
#        else
                    tap_code(action.layer_tap.code);
#        endif
                }
                retro_tapping_counter = 0;
            }
        }
    }
#    endif
#endif

#ifdef SWAP_HANDS_ENABLE
#    ifndef NO_ACTION_ONESHOT
    if (pressed && !(action.kind.id == ACT_SWAP_HANDS && action.swap.code == OP_SH_ONESHOT)) {
        use_oneshot_swaphands();
    }
#    endif
#endif

#ifndef NO_ACTION_ONESHOT
    /* Because we switch layers after a oneshot event, we need to release the
     * key before we leave the layer or no key up event will be generated.
     */
    if (do_release_oneshot && !(get_oneshot_layer_state() & ONESHOT_PRESSED)) {
        record->event.pressed = false;
        layer_on(get_oneshot_layer());
        process_record(record);
        layer_off(get_oneshot_layer());
    }
#endif
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
__attribute__((weak)) void register_code(uint8_t code) {
    if (code == KC_NO) {
        return;

#ifdef LOCKING_SUPPORT_ENABLE
    } else if (KC_LOCKING_CAPS_LOCK == code) {
#    ifdef LOCKING_RESYNC_ENABLE
        // Resync: ignore if caps lock already is on
        if (host_keyboard_led_state().caps_lock) return;
#    endif
        add_key(KC_CAPS_LOCK);
        send_keyboard_report();
        wait_ms(TAP_HOLD_CAPS_DELAY);
        del_key(KC_CAPS_LOCK);
        send_keyboard_report();

    } else if (KC_LOCKING_NUM_LOCK == code) {
#    ifdef LOCKING_RESYNC_ENABLE
        if (host_keyboard_led_state().num_lock) return;
#    endif
        add_key(KC_NUM_LOCK);
        send_keyboard_report();
        wait_ms(100);
        del_key(KC_NUM_LOCK);
        send_keyboard_report();

    } else if (KC_LOCKING_SCROLL_LOCK == code) {
#    ifdef LOCKING_RESYNC_ENABLE
        if (host_keyboard_led_state().scroll_lock) return;
#    endif
        add_key(KC_SCROLL_LOCK);
        send_keyboard_report();
        wait_ms(100);
        del_key(KC_SCROLL_LOCK);
        send_keyboard_report();
#endif

    } else if (IS_BASIC_KEYCODE(code)) {
        // TODO: should push command_proc out of this block?
        if (command_proc(code)) return;

#ifdef AK820_COMPACT_TAPPING
        if (!add_owned_key(code)) return;
#ifdef AK820_COMPACT_DYNAMIC_MACRO
        ak820_dynamic_macro_observe(code, true);
#endif
#else
        // Force a new key press if the key is already pressed
        // without this, keys with the same keycode, but different
        // modifiers will be reported incorrectly, see issue #1708
        if (is_key_pressed(keyboard_report, code)) {
            del_key(code);
            send_keyboard_report();
        }
        add_key(code);
#endif
        send_keyboard_report();
    } else if (IS_MODIFIER_KEYCODE(code)) {
        add_owned_mods(MOD_BIT(code));
        send_keyboard_report();

#ifdef EXTRAKEY_ENABLE
    } else if (IS_SYSTEM_KEYCODE(code) || IS_CONSUMER_KEYCODE(code)) {
#ifdef AK820_COMPACT_TAPPING
        owned_usage_key(code, true);
#else
        if (IS_SYSTEM_KEYCODE(code)) host_system_send(KEYCODE2SYSTEM(code));
        else host_consumer_send(KEYCODE2CONSUMER(code));
#endif
#endif

    } else if (IS_MOUSE_KEYCODE(code)) {
        register_mouse(code, true);
    }
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
__attribute__((weak)) void unregister_code(uint8_t code) {
    if (code == KC_NO) {
        return;

#ifdef LOCKING_SUPPORT_ENABLE
    } else if (KC_LOCKING_CAPS_LOCK == code) {
#    ifdef LOCKING_RESYNC_ENABLE
        // Resync: ignore if caps lock already is off
        if (!host_keyboard_led_state().caps_lock) return;
#    endif
        add_key(KC_CAPS_LOCK);
        send_keyboard_report();
        del_key(KC_CAPS_LOCK);
        send_keyboard_report();

    } else if (KC_LOCKING_NUM_LOCK == code) {
#    ifdef LOCKING_RESYNC_ENABLE
        if (!host_keyboard_led_state().num_lock) return;
#    endif
        add_key(KC_NUM_LOCK);
        send_keyboard_report();
        del_key(KC_NUM_LOCK);
        send_keyboard_report();

    } else if (KC_LOCKING_SCROLL_LOCK == code) {
#    ifdef LOCKING_RESYNC_ENABLE
        if (!host_keyboard_led_state().scroll_lock) return;
#    endif
        add_key(KC_SCROLL_LOCK);
        send_keyboard_report();
        del_key(KC_SCROLL_LOCK);
        send_keyboard_report();
#endif

    } else if (IS_BASIC_KEYCODE(code)) {
#ifdef AK820_COMPACT_TAPPING
        if (!del_owned_key(code)) return;
#ifdef AK820_COMPACT_DYNAMIC_MACRO
        ak820_dynamic_macro_observe(code, false);
#endif
#else
        del_key(code);
#endif
        send_keyboard_report();
    } else if (IS_MODIFIER_KEYCODE(code)) {
        del_owned_mods(MOD_BIT(code));
        send_keyboard_report();

#ifdef EXTRAKEY_ENABLE
    } else if (IS_SYSTEM_KEYCODE(code) || IS_CONSUMER_KEYCODE(code)) {
#ifdef AK820_COMPACT_TAPPING
        owned_usage_key(code, false);
#else
        if (IS_SYSTEM_KEYCODE(code)) host_system_send(0);
        else host_consumer_send(0);
#endif
#endif

    } else if (IS_MOUSE_KEYCODE(code)) {
        register_mouse(code, false);
    }
}

/** \brief Tap a keycode with a delay.
 *
 * \param code The basic keycode to tap.
 * \param delay The amount of time in milliseconds to leave the keycode registered, before unregistering it.
 */
__attribute__((weak)) void tap_code_delay(uint8_t code, uint16_t delay) {
    register_code(code);
    for (uint16_t i = delay; i > 0; i--) {
        wait_ms(1);
    }
    unregister_code(code);
}

/** \brief Tap a keycode with the default delay.
 *
 * \param code The basic keycode to tap. If `code` is `KC_CAPS_LOCK`, the delay will be `TAP_HOLD_CAPS_DELAY`, otherwise `TAP_CODE_DELAY`, if defined.
 */
__attribute__((weak)) void tap_code(uint8_t code) {
    tap_code_delay(code, code == KC_CAPS ? QS_tap_hold_caps_delay : QS_tap_code_delay);
}

/** \brief Adds the given physically pressed modifiers and sends a keyboard report immediately.
 *
 * \param mods A bitfield of modifiers to register.
 */
__attribute__((weak)) void register_mods(uint8_t mods) {
    if (mods) {
        add_owned_mods(mods);
        send_keyboard_report();
    }
}

/** \brief Removes the given physically pressed modifiers and sends a keyboard report immediately.
 *
 * \param mods A bitfield of modifiers to unregister.
 */
__attribute__((weak)) void unregister_mods(uint8_t mods) {
    if (mods) {
        del_owned_mods(mods);
        send_keyboard_report();
    }
}

/** \brief Adds the given weak modifiers and sends a keyboard report immediately.
 *
 * \param mods A bitfield of modifiers to register.
 */
__attribute__((weak)) void register_weak_mods(uint8_t mods) {
    if (mods) {
        add_owned_weak_mods(mods);
        send_keyboard_report();
    }
}

/** \brief Removes the given weak modifiers and sends a keyboard report immediately.
 *
 * \param mods A bitfield of modifiers to unregister.
 */
__attribute__((weak)) void unregister_weak_mods(uint8_t mods) {
    if (mods) {
        del_owned_weak_mods(mods);
        send_keyboard_report();
    }
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
void clear_keyboard(void) {
    clear_mods();
    clear_keyboard_but_mods();
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
void clear_keyboard_but_mods(void) {
    clear_keys();
    clear_keyboard_but_mods_and_keys();
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
void clear_keyboard_but_mods_and_keys(void) {
#ifdef AK820_COMPACT_TAPPING
    ak820_tapping_cancel();
#    if defined(CAPS_WORD_ENABLE) && defined(DOUBLE_TAP_SHIFT_TURNS_ON_CAPS_WORD)
    caps_word_shift_cancel();
#    endif
#    ifdef AK820_COMPACT_TAP_DANCE
    ak820_tap_dance_cancel();
#    endif
#    ifdef AK820_COMPACT_KEY_OVERRIDE
    ak820_key_override_cancel();
#    endif
#ifdef AK820_COMPACT_LEADER
    ak820_leader_cancel();
#endif
#ifdef AK820_COMPACT_DYNAMIC_MACRO
    ak820_dynamic_macro_cancel();
#endif
#    ifdef AK820_COMPACT_AUTOSHIFT
    ak820_autoshift_cancel();
#    endif
#ifdef AK820_COMPACT_ONESHOT
    ak820_oneshot_cancel();
#endif
#    ifdef AK820_COMPACT_COMBO
    ak820_combo_cancel();
#    endif
#    ifdef REPEAT_KEY_ENABLE
    repeat_key_cancel();
#    endif
    clear_owned_mods();
    clear_owned_keys();
    clear_owned_usages();
    layer_hold_clear();
#    ifdef TRI_LAYER_ENABLE
    clear_macro_tri_layer();
#    endif
    clear_keys();
#endif
#ifdef EXTRAKEY_ENABLE
    host_system_send(0);
    host_consumer_send(0);
#endif
    clear_weak_mods();
    send_keyboard_report();
#ifdef MOUSEKEY_ENABLE
    mousekey_clear();
    mousekey_send();
#endif
#ifdef PROGRAMMABLE_BUTTON_ENABLE
    programmable_button_clear();
#endif
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
bool is_tap_record(keyrecord_t *record) {
    if (IS_NOEVENT(record->event)) {
        return false;
    }

#if defined(COMBO_ENABLE) || defined(REPEAT_KEY_ENABLE)
    action_t action;
    if (record->keycode) {
        action.code = action_for_keycode(record->keycode);
    } else {
        action.code = layer_switch_get_action(record->event.key);
    }
#else
    action_t action;
    action.code = layer_switch_get_action(record->event.key);
#endif
    return is_tap_action(action);
}

/** \brief Utilities for actions. (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
bool is_tap_action(action_t action) {
    switch (action.kind.id) {
        case ACT_LMODS_TAP:
        case ACT_RMODS_TAP:
        case ACT_LAYER_TAP:
        case ACT_LAYER_TAP_EXT:
            //switch (action.layer_tap.code) {
            //    case KC_NO ... KC_RIGHT_GUI:
            //    case OP_TAP_TOGGLE:
            //    case OP_ONESHOT:
            //        return true;
            //}
            {
                uint8_t code = action.layer_tap.code;
                if ((code >= KC_NO && code <= KC_RIGHT_GUI) || 
                code == OP_TAP_TOGGLE || 
                code == OP_ONESHOT) {
                    return true;
                }
            }
            return false;
        case ACT_SWAP_HANDS:
            //switch (action.swap.code) {
            //    case KC_NO ... KC_RIGHT_GUI:
            //    case OP_SH_TAP_TOGGLE:
            //        return true;
            //}
            {
                uint8_t code = action.swap.code;
                if ((code >= KC_NO && code <= KC_RIGHT_GUI) || 
                     code == OP_SH_TAP_TOGGLE) {
                    return true;
                }
            }
            return false;
    }
    return false;
}

/** \brief Debug print (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
#if !defined(AK820_BOARD) || !defined(NO_DEBUG)
void debug_event(keyevent_t event) {
    ac_dprintf("%x:%04X%c(%u)\n", event.type, (event.key.row << 8 | event.key.col), (event.pressed ? 'd' : 'u'), event.time);
}
/** \brief Debug print (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
void debug_record(keyrecord_t record) {
    debug_event(record.event);
#ifndef NO_ACTION_TAPPING
    ac_dprintf(":%u%c", record.tap.count, (record.tap.interrupted ? '-' : ' '));
#endif
}

/** \brief Debug print (FIXME: Needs better description)
 *
 * FIXME: Needs documentation.
 */
void debug_action(action_t action) {
    switch (action.kind.id) {
        case ACT_LMODS:
            ac_dprintf("ACT_LMODS");
            break;
        case ACT_RMODS:
            ac_dprintf("ACT_RMODS");
            break;
        case ACT_LMODS_TAP:
            ac_dprintf("ACT_LMODS_TAP");
            break;
        case ACT_RMODS_TAP:
            ac_dprintf("ACT_RMODS_TAP");
            break;
        case ACT_USAGE:
            ac_dprintf("ACT_USAGE");
            break;
        case ACT_MOUSEKEY:
            ac_dprintf("ACT_MOUSEKEY");
            break;
        case ACT_LAYER:
            ac_dprintf("ACT_LAYER");
            break;
        case ACT_LAYER_MODS:
            ac_dprintf("ACT_LAYER_MODS");
            break;
        case ACT_LAYER_TAP:
            ac_dprintf("ACT_LAYER_TAP");
            break;
        case ACT_LAYER_TAP_EXT:
            ac_dprintf("ACT_LAYER_TAP_EXT");
            break;
        case ACT_SWAP_HANDS:
            ac_dprintf("ACT_SWAP_HANDS");
            break;
        default:
            ac_dprintf("UNKNOWN");
            break;
    }
    ac_dprintf("[%X:%02X]", action.kind.param >> 8, action.kind.param & 0xff);
}


void debug_rp(void) {
    if (debug_keyboard) {
        //dprint("keyboard_report: ");
        for (uint8_t i = 0; i < KEYBOARD_REPORT_SIZE; i++) {
            dprintf("%02X ", keyboard_report->raw[i]);
        }
        dprint("\n");
    }
}
#endif
