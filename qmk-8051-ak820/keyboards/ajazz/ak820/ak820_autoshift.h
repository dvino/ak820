// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "ak820_predicate.h"
#include "action.h"
/* Physical events only; run before lookup and after tapping admission. */
ak820_predicate_t ak820_autoshift_before(const keyevent_t AK820_STATE_MEM *event);
ak820_predicate_t ak820_autoshift_process(keyrecord_t AK820_STATE_MEM *record);
/* Shared clear path also clears modifier/key refs and blocks held sources. */
void ak820_autoshift_cancel(void);
/* Tapping reports a swallowed physical release for repeat timing. */
void ak820_autoshift_forget(void);
void ak820_autoshift_blocked_release(const keyevent_t AK820_STATE_MEM *event);
/* Change admissions only; an existing owner retains its release. */
void ak820_autoshift_configure(uint8_t flags);
/* AS_ON, AS_OFF or AS_TOGG low byte on a single admitted press. */
void ak820_autoshift_control(uint8_t code);
