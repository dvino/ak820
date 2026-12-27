/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "keyboards/ajazz/ak820/ak820_predicate.h"

/* EP81 keyboard, EP82 shared HID, EP83 Raw HID IN; Raw OUT uses EP0. */
/* Private target API: all callers own model-large XDATA report storage. */
/* Initial keyboard reports can request remote wake. Only sends
 * without a free pending slot may wait for a busy endpoint. */
enum { AK820_USB_RETRY, AK820_USB_QUEUE, AK820_USB_WAIT };
ak820_predicate_t ak820_usb_send(uint8_t endpoint, const uint8_t __xdata *report, uint8_t length, uint8_t mode);
/* Main-loop retries must never wait on an occupied endpoint or publish an
 * old report while a reset/protocol/resume cleanup is pending. */
ak820_predicate_t ak820_usb_try_send(uint8_t endpoint, const uint8_t __xdata *report, uint8_t length);
enum { RAW_IDLE, RAW_RX, RAW_READY, RAW_WORK, RAW_TX_ACTIVE, RAW_TX_WAIT,
       RAW_DRAINED, RAW_CANCELLED };
extern volatile __data uint8_t raw_state;
void ak820_usb_raw_task(void);
void ak820_usb_raw_send(const uint8_t *report, uint8_t length);
ak820_predicate_t ak820_usb_take_keyboard_reset(void);

/* Written only by main; EP0 exposes a read-only 8-byte AKBT Feature report. */
extern volatile __xdata uint8_t ak820_boot_stage;
extern volatile __xdata uint8_t ak820_main_heartbeat;


#ifdef AK820_COMPACT_DYNAMIC_MACRO
ak820_predicate_t ak820_usb_keyboard_blocked(void);
#endif
