// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "ak820_predicate.h"
#include "action.h"
#include "action_util.h"
/* before() runs before any press-time layer lookup. process() consumes only
 * physical dual-role records; generated Repeat records bypass both hooks. */
ak820_predicate_t ak820_tapping_before(const keyevent_t AK820_STATE_MEM *event);
void ak820_tapping_discard(const keyevent_t AK820_STATE_MEM *event);
ak820_predicate_t ak820_tapping_process(keyrecord_t AK820_STATE_MEM *record);
void ak820_tapping_cancel(void);
/* Tapping owns the low five flags. The three high bits identify the most
 * recent accepted Tap Dance slot. Matrix IDs are followed by both encoder directions. */
extern uint8_t ak820_source_state[];
#define AK820_SOURCE_FLAGS 31u
#define AK820_SOURCE_ACTIVE 1u
#define AK820_SOURCE_BLOCKED 2u
uint8_t ak820_source_id(uint16_t position);
#ifdef __SDCC_mcs51
uint8_t ak820_tapping_source_ptr(const keypos_t AK820_STATE_MEM *key);
#endif

#ifdef AK820_CLASSIC_INPUT
#    define AK820_OS_FLAGS ((uint8_t *)EECONFIG_KEYMAP + 1)
void ak820_oneshot_init(void);
void ak820_gesture_control(uint8_t key);
#    ifdef __SDCC_mcs51
int8_t ak820_header_setting(void);
#    else
int8_t ak820_header_setting(uint8_t AK820_STATE_MEM *packet);
#    endif
#endif

#ifdef AK820_COMPACT_ONESHOT
uint8_t ak820_tapping_source(keypos_t key);
ak820_predicate_t ak820_oneshot_process(uint16_t code, uint8_t id, bool pressed);
void ak820_oneshot_tick(void);
void ak820_oneshot_post(uint8_t id);
void ak820_oneshot_cancel(void);
#endif
