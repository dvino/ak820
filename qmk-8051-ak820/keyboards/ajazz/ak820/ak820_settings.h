// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <stddef.h>
#include "ak820_nvm.h"

#include "ak820_extensions.h"
#define AK820_SETTINGS_VERSION 4u
#define AK820_SETTINGS_CAPABILITIES 0xFFu

/* Vial buffers may contain trailing packet padding; capacity is the buffer size,
 * not the setting width. Values themselves have exactly the documented width. */
void ak820_settings_init(void);
#ifdef __SDCC_mcs51
/* Fixed Vial raw_buffer transport; entry requires an admitted 32-byte packet. */
void ak820_settings_query_packet(void);
int8_t ak820_settings_access_packet(void);
#else
void ak820_settings_query(uint16_t greater_than, uint8_t AK820_XDATA *buffer, uint8_t size);
int ak820_settings_access(uint8_t prefix, uint16_t id, uint8_t *out, const uint8_t *in, uint8_t capacity);
static inline int ak820_settings_get(uint16_t id, uint8_t *out, uint8_t capacity) {
    return ak820_settings_access(0xfe, id, out, NULL, capacity);
}
static inline int ak820_settings_set(uint16_t id, const uint8_t *in, uint8_t capacity) {
    return ak820_settings_access(0xfe, id, NULL, in, capacity);
}
#endif
/* FE 0C resets the classic controls. A keymap factory reset also clears
 * the board's language and Leader interval. */
int8_t ak820_settings_reset(bool factory);
uint8_t ak820_settings_grave_esc(void);
uint16_t ak820_settings_combo_term(void);
void ak820_settings_adjust_term(uint8_t key);
uint16_t ak820_settings_tapping_term(void);
uint16_t ak820_settings_tap_code_delay(void);
uint16_t ak820_settings_caps_delay(void);
uint16_t ak820_settings_autoshift_timeout(void);
uint8_t ak820_settings_autoshift_flags(void);
uint16_t ak820_settings_oneshot_timeout(void);
uint8_t ak820_settings_caps_word_language(void);
uint16_t ak820_settings_leader_timeout(void);

uint8_t ak820_settings_tapping_flags(void);
uint8_t ak820_settings_oneshot_toggle(void);
uint8_t ak820_settings_tapping_toggle(void);
uint16_t ak820_settings_quick_tap_term(void);
uint16_t ak820_settings_flow_tap_term(void);
uint16_t ak820_settings_magic(void);
uint16_t ak820_settings_mouse(uint8_t index);
