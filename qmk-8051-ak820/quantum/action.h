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

#pragma once

#include <stdint.h>
#include <stdbool.h>
#include "progmem.h"
#include "keyboard.h"
#include "keycode.h"
#include "action_code.h"

#ifdef __cplusplus
extern "C" {
#endif

#ifndef TAP_CODE_DELAY
#    define TAP_CODE_DELAY 0
#endif
#ifndef TAP_HOLD_CAPS_DELAY
#    define TAP_HOLD_CAPS_DELAY 80
#endif

/* tapping count and state */
typedef struct {
    bool    interrupted : 1;
    bool    reserved2 : 1;
    bool    reserved1 : 1;
    bool    reserved0 : 1;
    uint8_t count : 4;
} tap_t;

/* Key event container for recording */
typedef struct {
    keyevent_t event;
#if !defined(NO_ACTION_TAPPING) || defined(AK820_COMPACT_TAPPING)
    tap_t tap;
#endif
#if defined(COMBO_ENABLE) || defined(REPEAT_KEY_ENABLE)
    uint16_t keycode;
#endif
} keyrecord_t;

#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
/* The board's retained event pipeline owns model-large XDATA records.
 * Pass their actual address space through the internal core calls. */
#    include "ak820_bytes.h"
#    define AK820_COPY_RECORD(dst, src) AK820_COPY_OBJECT(dst, src)
#    define AK820_RECORD_MEM __xdata
#else
#    define AK820_COPY_RECORD(dst, src) ((dst) = *(src))
#    define AK820_RECORD_MEM
#endif

/* Execute action per keyevent */
void action_exec(keyevent_t event);

#ifdef AK820_PH_ACTION_SEAM
/* Unwired foreground experiment. Caller owns both objects throughout all
 * synchronous callbacks; no alias may escape. Downstream ABI is not qualified. */
typedef struct {
    keyevent_t event;
    keyrecord_t record;
} ak820_ph_action_context_t;
#    ifdef __SDCC_mcs51
void ak820_ph_action_continue(ak820_ph_action_context_t AK820_RECORD_MEM *context) __reentrant;
#    else
void ak820_ph_action_continue(ak820_ph_action_context_t *context);
#    endif
#endif

/* Unwired experiment path: compiled only when a test harness defines
 * AK820_PH_ACTION_SEAM (no release profile does). The body is a deliberate
 * alternative pipeline, NOT a synced copy of action_exec; any edit to
 * action_exec breaks tests/ak820_tapping/ph_action_seam_test.py, which pins
 * the action_exec body to ph_action_seam_legacy.fixture and proves this seam
 * adds zero instructions when disabled. */

#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
/* The pinned callers own model-large XDATA events. Share SDCC's aggregate
 * argument copy without changing action_exec's public by-value contract. */
void ak820_action_exec(const keyevent_t __xdata *event);
#    define AK820_ACTION_EXEC(event) ak820_action_exec(&(event))
#else
#    define AK820_ACTION_EXEC(event) action_exec(event)
#endif

#ifdef AK820_CLASSIC_INPUT
void ak820_physical_input(const keyevent_t AK820_RECORD_MEM *event);
#    define AK820_PHYSICAL_EXEC(event) ak820_physical_input(&(event))
#else
#    define AK820_PHYSICAL_EXEC(event) AK820_ACTION_EXEC(event)
#endif

/* action for key */
uint16_t action_for_key(uint8_t layer, keypos_t key);
uint16_t action_for_keycode(uint16_t keycode);

/* keyboard-specific key event (pre)processing */
bool process_record_quantum(keyrecord_t AK820_RECORD_MEM *record);

/* Utilities for actions.  */
#if !defined(NO_ACTION_LAYER) && !defined(STRICT_LAYER_RELEASE)
extern bool disable_action_cache;
#endif

/* Code for handling one-handed key modifiers. */
#ifdef SWAP_HANDS_ENABLE
extern bool                   swap_hands;
extern const keypos_t PROGMEM hand_swap_config[MATRIX_ROWS][MATRIX_COLS];
#    if (MATRIX_COLS <= 8)
typedef uint8_t swap_state_row_t;
#    elif (MATRIX_COLS <= 16)
typedef uint16_t swap_state_row_t;
#    elif (MATRIX_COLS <= 32)
typedef uint32_t swap_state_row_t;
#    else
#        error "MATRIX_COLS: invalid value"
#    endif

/**
 * @brief Enable swap hands
 */
void swap_hands_on(void);
/**
 * @brief Disable swap hands
 */
void swap_hands_off(void);
/**
 * @brief Toggle swap hands enable state
 */
void swap_hands_toggle(void);
/**
 * @brief Get the swap hands enable state
 *
 * @return true
 * @return false
 */
bool is_swap_hands_on(void);

void process_hand_swap(keyevent_t *record);
#endif

void process_record_nocache(keyrecord_t AK820_RECORD_MEM *record);
void process_record(keyrecord_t AK820_RECORD_MEM *record);
void process_record_handler(keyrecord_t AK820_RECORD_MEM *record);
void post_process_record_quantum(keyrecord_t AK820_RECORD_MEM *record);
void process_action(keyrecord_t AK820_RECORD_MEM *record, action_t action);
void register_code(uint8_t code);
void unregister_code(uint8_t code);
void tap_code(uint8_t code);
void tap_code_delay(uint8_t code, uint16_t delay);
void register_mods(uint8_t mods);
void unregister_mods(uint8_t mods);
void register_weak_mods(uint8_t mods);
void unregister_weak_mods(uint8_t mods);
// void set_mods(uint8_t mods);
void clear_keyboard(void);
void clear_keyboard_but_mods(void);
void clear_keyboard_but_mods_and_keys(void);
void layer_switch(uint8_t new_layer);
bool is_tap_record(keyrecord_t *record);
bool is_tap_action(action_t action);

#ifndef NO_ACTION_TAPPING
void process_record_tap_hint(keyrecord_t *record);
#endif

////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
// Helpers

#ifdef ACTION_DEBUG
#    include "debug.h"
#    include "print.h"
#    define ac_dprintf(...) dprintf(__VA_ARGS__)
#else
#    define ac_dprintf(...) \
        do {                \
        } while (0)
#endif

#if defined(AK820_BOARD) && defined(NO_DEBUG)
/* SDCC otherwise retains aggregate argument copies and calls even when the
 * debug function emits nothing. Remove the call at preprocessing time. */
#    define debug_event(event) ((void)0)
#    define debug_record(record) ((void)0)
#    define debug_action(action) ((void)0)
#    define debug_rp() ((void)0)
#else
void debug_event(keyevent_t event);
void debug_record(keyrecord_t record);
void debug_action(action_t action);
void debug_rp(void);
#endif

#ifdef __cplusplus
}
#endif
