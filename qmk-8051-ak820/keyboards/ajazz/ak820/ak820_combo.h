// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "ak820_predicate.h"
#include "action.h"
#include "action_util.h"
#include "vial.h"

typedef ak820_predicate_t ak820_combo_result_t;
ak820_predicate_t ak820_output_valid(uint16_t code);
ak820_combo_result_t ak820_combo_valid(const vial_combo_entry_t AK820_STATE_MEM *entry);
void ak820_combo_reload(void);
ak820_predicate_t ak820_combo_tick(uint16_t now);
ak820_combo_result_t ak820_combo_process(keyrecord_t AK820_STATE_MEM *record);
void ak820_combo_cancel(void);
#ifdef AK820_COMBO_AUTOSHIFT
bool ak820_combo_autoshift_end(void);
ak820_predicate_t ak820_combo_before(const keyevent_t AK820_STATE_MEM *event);
#endif
