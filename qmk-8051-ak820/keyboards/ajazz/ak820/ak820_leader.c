// SPDX-License-Identifier: GPL-2.0-or-later
#include "quantum.h"
#include "ak820_leader.h"
#include "dynamic_keymap.h"
#include "vial.h"

#include "ak820_leader_timeout.h"
#ifdef AK820_QMK_SETTINGS
#    include "ak820_settings.h"
#    define LEADER_TIMEOUT ak820_settings_leader_timeout()
#else
#    define LEADER_TIMEOUT AK820_LEADER_TIMEOUT
#endif
#define NONE 255
_Static_assert(KC_A <= KC_EXSEL && KC_EXSEL <= 0xff, "Leader keycode range must fit in one byte");
#define LEADER_SOURCES (MATRIX_ROWS * MATRIX_COLS)
_Static_assert(LEADER_SOURCES < NONE, "Leader source index width");
/* Suppress only releases whose press this engine consumed. Tapping admission
 * rejects duplicates and blocks held sources across shared cancellation. */
static uint8_t leader_suppressed[(LEADER_SOURCES + 7) / 8];
#ifdef __SDCC_mcs51
static __bit leader_waiting, leader_running;
#else
static bool leader_waiting, leader_running;
#endif
static uint16_t leader_started;
static uint8_t leader_pending = NONE;

void ak820_leader_cancel(void) {
    leader_waiting = false;
    leader_pending = NONE;
    for (uint8_t i = 0; i < sizeof(leader_suppressed); ++i) leader_suppressed[i] = 0;
}
void ak820_leader_task(uint16_t now) {
    if (vial_unlock_in_progress) { ak820_leader_cancel(); return; }
    if (leader_running) return;
    if (leader_waiting && (uint16_t)(now - leader_started) >= LEADER_TIMEOUT) leader_waiting = false;
    if (leader_pending != NONE) {
        uint8_t slot = leader_pending;
        leader_pending = NONE; /* Interpreter-generated events cannot recurse. */
        leader_running = true;
        dynamic_keymap_macro_send(slot);
        leader_running = false;
    }
}

#ifndef __SDCC_mcs51
static uint8_t ak820_leader_slot(uint8_t code) {
    if ((uint8_t)code >= KC_1 && (uint8_t)code <= KC_0) return (uint8_t)code - KC_1;
    else if ((uint8_t)code <= KC_F) return (uint8_t)code - KC_A + 10;
    else if ((uint8_t)(code - KC_F1) < 12) return (uint8_t)code - KC_F1;
    else if ((uint8_t)(code - KC_KP_1) < 10) return (uint8_t)code - KC_KP_1;
    else if ((uint8_t)(code - KC_F13) < 4) return (uint8_t)code - KC_F13 + 12;
    else return NONE; /* Other basic keys are consumed without output. */
}
#endif
ak820_predicate_t ak820_leader_process(keyrecord_t AK820_STATE_MEM *record) {
    _Static_assert(MATRIX_COLS == 8, "One Leader suppression byte per row");
    uint8_t mask, index;
    uint16_t code;
    if (record->event.type != KEY_EVENT || record->event.key.row >= MATRIX_ROWS ||
        record->event.key.col >= MATRIX_COLS || leader_running || ak820_macro_primitive || get_repeat_key_count()) return true;
    index = record->event.key.row;
#ifdef __SDCC_mcs51
    static const __code uint8_t masks[] = {1, 2, 4, 8, 16, 32, 64, 128};
    mask = masks[record->event.key.col];
#else
    mask = 1u << record->event.key.col;
#endif
    if (leader_suppressed[index] & mask) {
        if (!record->event.pressed) leader_suppressed[index] &= ~mask;
        return false;
    }
    if (!record->event.pressed) return true; /* Preheld release keeps its owner. */
    if (record->keycode == QK_LEAD) {
        if (leader_pending == NONE) {
            leader_waiting = true;
            leader_started = record->event.time;
        }
    } else {
        if (!leader_waiting) return true;
        leader_waiting = false;
        if ((uint16_t)(record->event.time - leader_started) >= LEADER_TIMEOUT) return true;
        code = record->keycode;
        /* Non-basic controls cancel, then keep their normal action. */
        if ((code >> 8) != 0 || (uint8_t)((uint8_t)code - KC_A) > (KC_EXSEL - KC_A)) return true;
        leader_pending = ak820_leader_slot((uint8_t)code);
    }
    leader_suppressed[index] |= mask;
    return false;
}
