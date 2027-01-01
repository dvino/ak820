#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
/* SDCC 4.6: keep loop expressions local to reduce AK820 CODE. */
#pragma noinvariant
#endif

/* Copyright 2017 Jason Williams (Wilba)
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */

#include "dynamic_keymap.h"
#include "keymap_introspection.h"
#include "action.h"
#include "eeprom.h"
#include "progmem.h"
#include "send_string.h"
#include "keycodes.h"
#include "action_tapping.h"
#include "wait.h"
#include <string.h>

#ifdef AK820_BOARD
#    include "ak820_macro.h"
#    include "ak820_nvm.h"
#    include "ak820_extensions.h"
#    ifdef AK820_CLASSIC_INPUT
#        include "ak820_tapping.h"
#        include "action_layer.h"
#        include "eeconfig.h"
#    endif
#    ifdef AK820_COMPACT_TAP_DANCE
#        include "ak820_tap_dance.h"
#    endif
#    ifdef AK820_COMPACT_KEY_OVERRIDE
#        include "ak820_key_override.h"
#    endif
#    ifdef AK820_QMK_SETTINGS
#        include "ak820_settings.h"
#    endif
#    ifdef AK820_COMPACT_COMBO
#        include "ak820_combo.h"
#    endif
#    ifdef AK820_COMPACT_TAPPING
#        include "action_util.h"
#    endif
#endif

#ifdef VIA_ENABLE
#    include "via.h"
#    define DYNAMIC_KEYMAP_EEPROM_START (VIA_EEPROM_CONFIG_END)
#else
#    include "eeconfig.h"
#    define DYNAMIC_KEYMAP_EEPROM_START (EECONFIG_SIZE)
#endif

#ifdef VIAL_ENABLE
#include "vial.h"
#endif

#ifdef ENCODER_ENABLE
#    include "encoder.h"
#else
#    define NUM_ENCODERS 0
#endif

#ifndef TOTAL_EEPROM_BYTE_COUNT
#    error Unknown total EEPROM size. Cannot derive maximum for dynamic keymaps.
#endif

#ifndef DYNAMIC_KEYMAP_EEPROM_MAX_ADDR
#    define DYNAMIC_KEYMAP_EEPROM_MAX_ADDR (TOTAL_EEPROM_BYTE_COUNT - 1)
#endif

#if DYNAMIC_KEYMAP_EEPROM_MAX_ADDR > (TOTAL_EEPROM_BYTE_COUNT - 1)
#    pragma message STR(DYNAMIC_KEYMAP_EEPROM_MAX_ADDR) " > " STR((TOTAL_EEPROM_BYTE_COUNT - 1))
#    error DYNAMIC_KEYMAP_EEPROM_MAX_ADDR is configured to use more space than what is available for the selected EEPROM driver
#endif

// Due to usage of uint16_t check for max 65535
#if DYNAMIC_KEYMAP_EEPROM_MAX_ADDR > 65535
#    pragma message STR(DYNAMIC_KEYMAP_EEPROM_MAX_ADDR) " > 65535"
#    error DYNAMIC_KEYMAP_EEPROM_MAX_ADDR must be less than 65536
#endif

// If DYNAMIC_KEYMAP_EEPROM_ADDR not explicitly defined in config.h,
#ifndef DYNAMIC_KEYMAP_EEPROM_ADDR
#    define DYNAMIC_KEYMAP_EEPROM_ADDR DYNAMIC_KEYMAP_EEPROM_START
#endif

// Encoders are located right after the dynamic keymap
#define VIAL_ENCODERS_EEPROM_ADDR (DYNAMIC_KEYMAP_EEPROM_ADDR + (DYNAMIC_KEYMAP_LAYER_COUNT * MATRIX_ROWS * MATRIX_COLS * 2))
#define DYNAMIC_KEYMAP_ENCODER_EEPROM_ADDR VIAL_ENCODERS_EEPROM_ADDR

#define VIAL_ENCODERS_SIZE (NUM_ENCODERS * DYNAMIC_KEYMAP_LAYER_COUNT * 2 * 2)

// QMK settings area is just past encoders
#define VIAL_QMK_SETTINGS_EEPROM_ADDR (VIAL_ENCODERS_EEPROM_ADDR + VIAL_ENCODERS_SIZE)

#ifdef QMK_SETTINGS
#include "qmk_settings.h"
#define VIAL_QMK_SETTINGS_SIZE (sizeof(qmk_settings_t))
#else
#define VIAL_QMK_SETTINGS_SIZE 0
#endif

// Tap-dance
#ifdef AK820_COMPACT_TAP_DANCE
#define VIAL_TAP_DANCE_EEPROM_ADDR AK820_TAP_DANCE_ADDR
#else
#define VIAL_TAP_DANCE_EEPROM_ADDR (VIAL_QMK_SETTINGS_EEPROM_ADDR + VIAL_QMK_SETTINGS_SIZE)
#endif

#ifdef VIAL_TAP_DANCE_ENABLE
#define VIAL_TAP_DANCE_SIZE (sizeof(vial_tap_dance_entry_t) * VIAL_TAP_DANCE_ENTRIES)
#else
#define VIAL_TAP_DANCE_SIZE 0
#endif

// Combos
#ifdef AK820_COMPACT_COMBO
/* Eight native Vial rows; the fourth row ends at a journal page boundary. */
_Static_assert((VIAL_ENCODERS_EEPROM_ADDR + VIAL_ENCODERS_SIZE) == 0x658, "combo extension base");
_Static_assert(VIAL_COMBO_ENTRIES == 8, "combo extension slot count");
_Static_assert(sizeof(vial_combo_entry_t) == 10, "combo extension slot size");
#endif
#ifdef AK820_COMPACT_COMBO
#define VIAL_COMBO_EEPROM_ADDR 0x658
#else
#define VIAL_COMBO_EEPROM_ADDR (VIAL_TAP_DANCE_EEPROM_ADDR + VIAL_TAP_DANCE_SIZE)
#endif

#ifdef VIAL_COMBO_ENABLE
#define VIAL_COMBO_SIZE (sizeof(vial_combo_entry_t) * VIAL_COMBO_ENTRIES)
#else
#define VIAL_COMBO_SIZE 0
#endif

// Key overrides
#ifdef AK820_COMPACT_KEY_OVERRIDE
#define VIAL_KEY_OVERRIDE_EEPROM_ADDR AK820_KEY_OVERRIDE_ADDR
#else
#define VIAL_KEY_OVERRIDE_EEPROM_ADDR (VIAL_COMBO_EEPROM_ADDR + VIAL_COMBO_SIZE)
#endif

#ifdef VIAL_KEY_OVERRIDE_ENABLE
#define VIAL_KEY_OVERRIDE_SIZE (sizeof(vial_key_override_entry_t) * VIAL_KEY_OVERRIDE_ENTRIES)
#else
#define VIAL_KEY_OVERRIDE_SIZE 0
#endif

#ifdef AK820_BOARD
_Static_assert(VIAL_KEY_OVERRIDE_EEPROM_ADDR + VIAL_KEY_OVERRIDE_SIZE <= AK820_MACRO_BUSY_ADDR, "AK820 dynamic features overlap macro metadata");
_Static_assert(AK820_MACRO_BUSY_ADDR + 3 <= DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR, "AK820 macro metadata overlaps macro data");
#endif

// Dynamic macro
#ifndef DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR
#    define DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR (VIAL_KEY_OVERRIDE_EEPROM_ADDR + VIAL_KEY_OVERRIDE_SIZE)
#endif

// Sanity check that dynamic keymaps fit in available EEPROM
// If there's not 100 bytes available for macros, then something is wrong.
// The keyboard should override DYNAMIC_KEYMAP_LAYER_COUNT to reduce it,
// or DYNAMIC_KEYMAP_EEPROM_MAX_ADDR to increase it, *only if* the microcontroller has
// more than the default.
_Static_assert(DYNAMIC_KEYMAP_EEPROM_MAX_ADDR >= DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + 100, "Dynamic keymaps are configured to use more EEPROM than is available.");

// Dynamic macros are stored after the keymaps and use what is available
// up to and including DYNAMIC_KEYMAP_EEPROM_MAX_ADDR.
#ifndef DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE
#    define DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE (DYNAMIC_KEYMAP_EEPROM_MAX_ADDR - DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + 1)
#endif

#ifndef DYNAMIC_KEYMAP_MACRO_DELAY
#    define DYNAMIC_KEYMAP_MACRO_DELAY TAP_CODE_DELAY
#endif

uint8_t dynamic_keymap_get_layer_count(void) {
    return DYNAMIC_KEYMAP_LAYER_COUNT;
}

void *dynamic_keymap_key_to_eeprom_address(uint8_t layer, uint8_t row, uint8_t column) {
    // TODO: optimize this with some left shifts
    return ((uint8_t *)DYNAMIC_KEYMAP_EEPROM_ADDR) + (layer * MATRIX_ROWS * MATRIX_COLS * 2) + (row * MATRIX_COLS * 2) + (column * 2);
}

#if !defined(AK820_KEYMAP_WORDS_ASM) || !defined(AK820_BOARD) || !defined(__SDCC_mcs51) || !defined(__SDCC_MODEL_LARGE)
uint16_t dynamic_keymap_get_keycode(uint8_t layer, uint8_t row, uint8_t column) {
    if (layer >= DYNAMIC_KEYMAP_LAYER_COUNT || row >= MATRIX_ROWS || column >= MATRIX_COLS) return KC_NO;
    uint8_t *address = dynamic_keymap_key_to_eeprom_address(layer, row, column);
    // Big endian, so we can read/write EEPROM directly from host if we want
    uint16_t keycode = eeprom_read_byte(address) << 8;
    keycode |= eeprom_read_byte(address + 1);
    return keycode;
}

void dynamic_keymap_set_keycode(uint8_t layer, uint8_t row, uint8_t column, uint16_t keycode) {
    if (layer >= DYNAMIC_KEYMAP_LAYER_COUNT || row >= MATRIX_ROWS || column >= MATRIX_COLS) return;
    uint8_t *address = dynamic_keymap_key_to_eeprom_address(layer, row, column);
    // Big endian, so we can read/write EEPROM directly from host if we want
    eeprom_update_byte(address, (uint8_t)(keycode >> 8));
    eeprom_update_byte(address + 1, (uint8_t)(keycode & 0xFF));
}
#endif


#ifdef ENCODER_MAP_ENABLE
void *dynamic_keymap_encoder_to_eeprom_address(uint8_t layer, uint8_t encoder_id) {
    return ((uint8_t *)DYNAMIC_KEYMAP_ENCODER_EEPROM_ADDR) + (layer * NUM_ENCODERS * 2 * 2) + (encoder_id * 2 * 2);
}

#if !defined(AK820_KEYMAP_WORDS_ASM) || !defined(AK820_BOARD) || !defined(__SDCC_mcs51) || !defined(__SDCC_MODEL_LARGE)
uint16_t dynamic_keymap_get_encoder(uint8_t layer, uint8_t encoder_id, bool clockwise) {
    if (layer >= DYNAMIC_KEYMAP_LAYER_COUNT || encoder_id >= NUM_ENCODERS) return KC_NO;
    uint8_t *address = dynamic_keymap_encoder_to_eeprom_address(layer, encoder_id);
    // Big endian, so we can read/write EEPROM directly from host if we want
    uint16_t keycode = ((uint16_t)eeprom_read_byte(address + (clockwise ? 0 : 2))) << 8;
    keycode |= eeprom_read_byte(address + (clockwise ? 0 : 2) + 1);
    return keycode;
}

void dynamic_keymap_set_encoder(uint8_t layer, uint8_t encoder_id, bool clockwise, uint16_t keycode) {
    if (layer >= DYNAMIC_KEYMAP_LAYER_COUNT || encoder_id >= NUM_ENCODERS) return;
    uint8_t *address = dynamic_keymap_encoder_to_eeprom_address(layer, encoder_id);
    // Big endian, so we can read/write EEPROM directly from host if we want
    eeprom_update_byte(address + (clockwise ? 0 : 2), (uint8_t)(keycode >> 8));
    eeprom_update_byte(address + (clockwise ? 0 : 2) + 1, (uint8_t)(keycode & 0xFF));
}
#endif

#endif // ENCODER_MAP_ENABLE

#ifdef QMK_SETTINGS
uint8_t dynamic_keymap_get_qmk_settings(uint16_t offset) {
    if (offset >= VIAL_QMK_SETTINGS_SIZE)
        return 0;

    uint8_t *address = (uint8_t *)(VIAL_QMK_SETTINGS_EEPROM_ADDR + offset);
    return eeprom_read_byte(address);
}

void dynamic_keymap_set_qmk_settings(uint16_t offset, uint8_t value) {
    if (offset >= VIAL_QMK_SETTINGS_SIZE)
        return;

    uint8_t *address = (uint8_t *)(VIAL_QMK_SETTINGS_EEPROM_ADDR + offset);
    eeprom_update_byte(address, value);
}
#endif

/* Each storage kind has its own validator and wire width.
 * Select only compiled modules; no optional validator becomes a link dependency. */
#if defined(AK820_COMPACT_TAP_DANCE) || defined(AK820_COMPACT_KEY_OVERRIDE) || defined(AK820_COMPACT_COMBO) || defined(AK820_CLASSIC_INPUT)
#define AK820_STORAGE_TAP_DANCE 0u
#define AK820_STORAGE_KEY_OVERRIDE 1u
#define AK820_STORAGE_COMBO 2u
#ifdef AK820_CLASSIC_INPUT
#    define AK820_STORAGE_ALT_REPEAT 3u
#    define AK820_ROW_SIZE(kind) ((kind) == AK820_STORAGE_ALT_REPEAT ? AK820_ALT_REPEAT_SIZE : AK820_EXTENSION_SLOT_SIZE)
_Static_assert(sizeof(vial_alt_repeat_key_entry_t) == AK820_ALT_REPEAT_SIZE, "Alt Repeat wire width");
#else
#    define AK820_ROW_SIZE(kind) AK820_EXTENSION_SLOT_SIZE
#endif
#ifdef AK820_CLASSIC_INPUT
/* Only keyboard usages allow dual-role tap aliases. Media and mouse
 * actions use a bare usage or a nonempty QK_MODS prefix. */
static bool alt_repeat_valid(const uint8_t AK820_STATE_MEM *p) {
    if (p[5] & 0xf0) return false;
    for (uint8_t i = 0; i < 4; i += 2) {
        uint8_t lo = p[i], hi = p[i + 1];
        if (!(lo | hi)) continue;
        if ((uint8_t)(lo - KC_A) <= KC_EXSEL - KC_A) {
            if (hi >= 0x50) return false;
        } else if (hi >= 32 || hi == 16 ||
                   ((uint8_t)(lo - 165) >= 30 && (uint8_t)(lo - 205) >= 19)) return false;
    }
    return true;
}
#endif
static bool ak820_extension_valid(uint8_t kind, const void AK820_STATE_MEM *entry) {
#ifdef AK820_CLASSIC_INPUT
    if (kind == AK820_STORAGE_ALT_REPEAT) return alt_repeat_valid(entry);
#endif
#ifdef AK820_COMPACT_TAP_DANCE
    if (kind == AK820_STORAGE_TAP_DANCE) return ak820_tap_dance_valid((const vial_tap_dance_entry_t AK820_STATE_MEM *)entry);
#endif
#ifdef AK820_COMPACT_KEY_OVERRIDE
    if (kind == AK820_STORAGE_KEY_OVERRIDE) return ak820_key_override_valid((const vial_key_override_entry_t AK820_STATE_MEM *)entry);
#endif
#ifdef AK820_COMPACT_COMBO
    if (kind == AK820_STORAGE_COMBO) return ak820_combo_valid((const vial_combo_entry_t AK820_STATE_MEM *)entry);
#endif
    return false;
}
static uint16_t ak820_extension_address(uint8_t kind, uint8_t index) {
    /* Both callers check the index before computing the address. */
#ifdef AK820_CLASSIC_INPUT
    if (kind == AK820_STORAGE_ALT_REPEAT) return AK820_ALT_REPEAT_ADDR + index * AK820_ALT_REPEAT_SIZE;
#endif
    uint8_t offset = AK820_EXTENSION_OFFSET(index);
#ifdef AK820_COMPACT_COMBO
    if (kind == AK820_STORAGE_COMBO) return VIAL_COMBO_EEPROM_ADDR + offset;
#endif
    return (kind == AK820_STORAGE_TAP_DANCE ? AK820_TAP_DANCE_ADDR : AK820_KEY_OVERRIDE_ADDR) + offset;
}
static int ak820_extension_get(uint8_t kind, uint8_t index, void AK820_STATE_MEM *entry) {
    if (index >= AK820_EXTENSION_ENTRIES || !ak820_nvm_ok()) return -1;
    uint8_t size = AK820_ROW_SIZE(kind);
    ak820_eeprom_read_block_xdata(entry, (const void *)ak820_extension_address(kind, index), size);
    if (ak820_extension_valid(kind, entry)) return 0;
    for (uint8_t i = 0; i < size; ++i) ((uint8_t AK820_STATE_MEM *)entry)[i] = 0;
    return 0;
}
/* Factory reset shares one row while writing the default records. */
static union {
    uint8_t bytes[AK820_EXTENSION_SLOT_SIZE];
#    ifdef AK820_COMPACT_TAP_DANCE
    vial_tap_dance_entry_t td;
#    endif
} extension_row;
_Static_assert(sizeof(extension_row) == AK820_EXTENSION_SLOT_SIZE, "AK820 reset record size");
static int ak820_extension_set(uint8_t kind, uint8_t index, const void AK820_STATE_MEM *entry) {
    if (index >= AK820_EXTENSION_ENTRIES || !ak820_extension_valid(kind, entry) || !ak820_nvm_ok()) return -1;
    clear_keyboard();
    uint16_t address = ak820_extension_address(kind, index);
    ak820_eeprom_update_block_xdata(entry, (void *)address, AK820_ROW_SIZE(kind));
    ak820_nvm_flush();
    return ak820_nvm_ok() ? 0 : -1;
}
#endif

#ifdef AK820_CLASSIC_INPUT
int dynamic_keymap_get_alt_repeat(uint8_t index, vial_alt_repeat_key_entry_t AK820_RECORD_MEM *entry) {
    return ak820_extension_get(AK820_STORAGE_ALT_REPEAT, index, entry);
}
int dynamic_keymap_set_alt_repeat(uint8_t index, const vial_alt_repeat_key_entry_t AK820_RECORD_MEM *entry) {
    return ak820_extension_set(AK820_STORAGE_ALT_REPEAT, index, entry);
}
#endif

#ifdef VIAL_TAP_DANCE_ENABLE
#ifdef AK820_COMPACT_TAP_DANCE
int dynamic_keymap_get_tap_dance(uint8_t index, vial_tap_dance_entry_t *buffer) {
    return ak820_extension_get(AK820_STORAGE_TAP_DANCE, index, (void AK820_STATE_MEM *)buffer);
}
int dynamic_keymap_set_tap_dance(uint8_t index, const vial_tap_dance_entry_t *buffer) {
    return ak820_extension_set(AK820_STORAGE_TAP_DANCE, index, (const void AK820_STATE_MEM *)buffer);
}
#else
int dynamic_keymap_get_tap_dance(uint8_t index, vial_tap_dance_entry_t *entry) {
    if (index >= VIAL_TAP_DANCE_ENTRIES)
        return -1;

    uint8_t *address = (uint8_t *)(VIAL_TAP_DANCE_EEPROM_ADDR + index * sizeof(vial_tap_dance_entry_t));
    eeprom_read_block(entry, address, sizeof(vial_tap_dance_entry_t));

    return 0;
}

int dynamic_keymap_set_tap_dance(uint8_t index, const vial_tap_dance_entry_t *entry) {
    if (index >= VIAL_TAP_DANCE_ENTRIES)
        return -1;

    uint8_t *address = (uint8_t *)(VIAL_TAP_DANCE_EEPROM_ADDR + index * sizeof(vial_tap_dance_entry_t));
    eeprom_write_block(entry, address, sizeof(vial_tap_dance_entry_t));

    return 0;
}
#endif
#endif

#ifdef VIAL_COMBO_ENABLE
#ifdef AK820_COMPACT_COMBO
int dynamic_keymap_get_combo(uint8_t index, vial_combo_entry_t *buffer) {
    return ak820_extension_get(AK820_STORAGE_COMBO, index, (void AK820_STATE_MEM *)buffer);
}
int dynamic_keymap_set_combo(uint8_t index, const vial_combo_entry_t *buffer) {
    return ak820_extension_set(AK820_STORAGE_COMBO, index, (const void AK820_STATE_MEM *)buffer);
}
#else
int dynamic_keymap_get_combo(uint8_t index, vial_combo_entry_t *entry) {
    if (index >= VIAL_COMBO_ENTRIES) return -1;
    eeprom_read_block(entry, (void *)(VIAL_COMBO_EEPROM_ADDR + index * sizeof(*entry)), sizeof(*entry));
    return 0;
}
int dynamic_keymap_set_combo(uint8_t index, const vial_combo_entry_t *entry) {
    if (index >= VIAL_COMBO_ENTRIES) return -1;
    eeprom_write_block(entry, (void *)(VIAL_COMBO_EEPROM_ADDR + index * sizeof(*entry)), sizeof(*entry));
    return 0;
}
#endif
#endif

#ifdef VIAL_KEY_OVERRIDE_ENABLE
#ifdef AK820_COMPACT_KEY_OVERRIDE
int dynamic_keymap_get_key_override(uint8_t index, vial_key_override_entry_t *buffer) {
    return ak820_extension_get(AK820_STORAGE_KEY_OVERRIDE, index, (void AK820_STATE_MEM *)buffer);
}
int dynamic_keymap_set_key_override(uint8_t index, const vial_key_override_entry_t *buffer) {
    return ak820_extension_set(AK820_STORAGE_KEY_OVERRIDE, index, (const void AK820_STATE_MEM *)buffer);
}
#else
int dynamic_keymap_get_key_override(uint8_t index, vial_key_override_entry_t *entry) {
    if (index >= VIAL_KEY_OVERRIDE_ENTRIES)
        return -1;

    uint8_t *address = (uint8_t *)(VIAL_KEY_OVERRIDE_EEPROM_ADDR + index * sizeof(vial_key_override_entry_t));
    eeprom_read_block(entry, address, sizeof(vial_key_override_entry_t));

    return 0;
}

int dynamic_keymap_set_key_override(uint8_t index, const vial_key_override_entry_t *entry) {
    if (index >= VIAL_KEY_OVERRIDE_ENTRIES)
        return -1;

    uint8_t *address = (uint8_t *)(VIAL_KEY_OVERRIDE_EEPROM_ADDR + index * sizeof(vial_key_override_entry_t));
    eeprom_write_block(entry, address, sizeof(vial_key_override_entry_t));

    return 0;
}
#endif
#endif

#if defined(AK820_BOARD) && (defined(VIAL_COMBO_ENABLE) || defined(AK820_COMPACT_TAP_DANCE) || defined(AK820_COMPACT_KEY_OVERRIDE) || defined(AK820_CLASSIC_INPUT))
/* The surrounding reset already cleared all owners and marked the map
 * invalid. Write trusted defaults in address order, sharing each journal
 * page across rows. The normal single-row setters flush every command. */
static void ak820_reset_rows(uint8_t kind) {
    for (uint8_t i = 0; i < sizeof(extension_row); ++i) extension_row.bytes[i] = 0;
#    ifdef AK820_COMPACT_TAP_DANCE
    if (kind == AK820_STORAGE_TAP_DANCE) extension_row.td.custom_tapping_term = TAPPING_TERM;
#    endif
    for (uint8_t i = 0; i < AK820_EXTENSION_ENTRIES; ++i)
        ak820_eeprom_write_block_xdata(&extension_row, (void *)ak820_extension_address(kind, i), AK820_ROW_SIZE(kind));
}
#endif

#if defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(AK820_COMPRESS_DEFAULT_KEYMAP) && defined(AK820_KEYMAP_WORDS_ASM) && !defined(AK820_DEFAULT_KEYMAP_EXTRACT)
void ak820_reset_board_keys(void);
#endif

void dynamic_keymap_reset(void) {
#ifdef AK820_BOARD
    /* The on-wire dimensions fit one byte. Wider signed counters otherwise
     * introduce needless 16-bit arithmetic in every reset iteration on 8051. */
    _Static_assert(DYNAMIC_KEYMAP_LAYER_COUNT < 256 && MATRIX_ROWS < 256 && MATRIX_COLS < 256 && NUM_ENCODERS < 256, "AK820 keymap index width");
    typedef uint8_t reset_index_t;
    /* A VIA reset spans many journal pages. Invalidate one schema byte
     * durably first, so via_init refuses a partial map after power loss. */
    _Static_assert((AK820_NVM_BUILD_ID & 0xFF) != 0xFF, "reset marker must differ from the schema");
    if (!ak820_nvm_ok()) return;
    clear_keyboard();
    eeprom_update_byte((uint8_t *)VIA_EEPROM_MAGIC_ADDR, 0xFF);
    ak820_nvm_flush();
    if (!ak820_nvm_ok()) return;
#else
    typedef int reset_index_t;
#endif
#ifdef VIAL_ENABLE
    /* temporarily unlock the keyboard so we can set hardcoded QK_BOOT keycode */
    bool vial_unlocked_prev = vial_unlocked;
    vial_unlocked = 1;
#endif

    // Reset the keymaps in EEPROM to what is in flash.
#if defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(AK820_COMPRESS_DEFAULT_KEYMAP) && defined(AK820_KEYMAP_WORDS_ASM) && !defined(AK820_DEFAULT_KEYMAP_EXTRACT)
    ak820_reset_board_keys();
#else
    for (reset_index_t layer = 0; layer < DYNAMIC_KEYMAP_LAYER_COUNT; layer++) {
        for (reset_index_t row = 0; row < MATRIX_ROWS; row++) {
            for (reset_index_t column = 0; column < MATRIX_COLS; column++) {
                dynamic_keymap_set_keycode(layer, row, column, keycode_at_keymap_location_raw(layer, row, column));
            }
        }
    }
#endif
#ifdef ENCODER_MAP_ENABLE
    /* All encoder directions share a page after the last keymap layer. */
    for (reset_index_t layer = 0; layer < DYNAMIC_KEYMAP_LAYER_COUNT; layer++) {
        for (reset_index_t encoder = 0; encoder < NUM_ENCODERS; encoder++) {
            for (uint8_t direction = 2; direction-- > 0;)
                dynamic_keymap_set_encoder(layer, encoder, direction, keycode_at_encodermap_location_raw(layer, encoder, direction));
        }
    }
#endif // ENCODER_MAP_ENABLE

#if defined(AK820_BOARD) && defined(VIAL_COMBO_ENABLE)
    ak820_reset_rows(AK820_STORAGE_COMBO);
#endif
#ifdef AK820_QMK_SETTINGS
    ak820_settings_reset(true);
#endif
#ifdef QMK_SETTINGS
    qmk_settings_reset();
#endif

#ifdef VIAL_TAP_DANCE_ENABLE
#    ifdef AK820_COMPACT_TAP_DANCE
    ak820_reset_rows(AK820_STORAGE_TAP_DANCE);
#    else
    vial_tap_dance_entry_t td = { KC_NO, KC_NO, KC_NO, KC_NO, TAPPING_TERM };
    for (reset_index_t i = 0; i < VIAL_TAP_DANCE_ENTRIES; ++i) {
        dynamic_keymap_set_tap_dance(i, &td);
    }
#    endif
#endif

#if defined(VIAL_COMBO_ENABLE) && !defined(AK820_BOARD)
    vial_combo_entry_t combo = { { 0 }, 0 };
    for (reset_index_t i = 0; i < VIAL_COMBO_ENTRIES; ++i)
        dynamic_keymap_set_combo(i, &combo);
#endif

#ifdef VIAL_KEY_OVERRIDE_ENABLE
#ifdef AK820_COMPACT_KEY_OVERRIDE
    ak820_reset_rows(AK820_STORAGE_KEY_OVERRIDE);
#else
    vial_key_override_entry_t ko = { 0 };
    ko.layers = ~0;
    ko.options = vial_ko_option_activation_negative_mod_up | vial_ko_option_activation_required_mod_down | vial_ko_option_activation_trigger_down;
    for (reset_index_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i)
        dynamic_keymap_set_key_override(i, &ko);
#endif
#endif

#ifdef AK820_CLASSIC_INPUT
    ak820_reset_rows(AK820_STORAGE_ALT_REPEAT);
#endif

#ifdef VIAL_ENABLE
    /* re-lock the keyboard */
    vial_unlocked = vial_unlocked_prev;
#endif
#ifdef AK820_BOARD
    ak820_nvm_flush();
    if (!ak820_nvm_ok()) return;
#    ifdef AK820_CLASSIC_INPUT
    /* Both preferences share the marker's page. Do not expose a valid
     * map between restoring the saved defaults and committing that page. */
    eeconfig_update_default_layer(1);
    eeprom_update_byte(AK820_OS_FLAGS, eeprom_read_byte(AK820_OS_FLAGS) | 4u);
#    endif
    eeprom_update_byte((uint8_t *)VIA_EEPROM_MAGIC_ADDR, AK820_NVM_BUILD_ID & 0xFF);
    ak820_nvm_flush();
    if (!ak820_nvm_ok()) return;
#    ifdef AK820_CLASSIC_INPUT
    default_layer_set(1);
    layer_clear();
    ak820_oneshot_init();
#    endif
#    ifdef VIAL_COMBO_ENABLE
    ak820_combo_reload();
#    endif
#    ifdef AK820_COMPACT_KEY_OVERRIDE
    ak820_key_override_reload();
#    endif
#endif
}

#ifdef AK820_BOARD
/* One backend read per HID chunk. The board backend already bounds logical
 * EEPROM addresses and reads its dirty cache without committing a page. */
static void ak820_dynamic_read_buffer(uint16_t base, uint16_t limit, uint16_t offset, uint16_t size, uint8_t DYNAMIC_BUFFER_MEM *target) {
    uint8_t available = 0;
    if (size > 28) return;
    if (offset < limit) {
        uint16_t remaining = limit - offset;
        available = remaining < size ? remaining : size;
    }
    if (available) ak820_eeprom_read_block_xdata(target, (const void *)(uintptr_t)(base + offset), available);
    for (uint8_t i = available; i < (uint8_t)size; ++i) target[i] = 0;
}
#endif

void dynamic_keymap_get_buffer(uint16_t offset, uint16_t size, uint8_t DYNAMIC_BUFFER_MEM *data) {
#ifdef AK820_BOARD
    ak820_dynamic_read_buffer(DYNAMIC_KEYMAP_EEPROM_ADDR,
        DYNAMIC_KEYMAP_LAYER_COUNT * MATRIX_ROWS * MATRIX_COLS * 2, offset, size, data);
#else
    uint16_t dynamic_keymap_eeprom_size = DYNAMIC_KEYMAP_LAYER_COUNT * MATRIX_ROWS * MATRIX_COLS * 2;
    uint16_t available = offset < dynamic_keymap_eeprom_size ? dynamic_keymap_eeprom_size - offset : 0;
    uint8_t DYNAMIC_BUFFER_MEM *source = (uint8_t DYNAMIC_BUFFER_MEM *)(DYNAMIC_KEYMAP_EEPROM_ADDR + offset);
    uint8_t DYNAMIC_BUFFER_MEM *target = (uint8_t DYNAMIC_BUFFER_MEM *)data;
#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
    if (size > 28) return;
#endif
    if (available > size) available = size;
    dynamic_buffer_size_t count = size;
    dynamic_buffer_size_t valid = available;
    for (dynamic_buffer_size_t i = 0; i < count; i++) {
        if (i < valid) {
            *target = eeprom_read_byte(source);
        } else {
            *target = 0x00;
        }
        source++;
        target++;
    }
#endif
}

void dynamic_keymap_set_buffer(uint16_t offset, uint16_t size, uint8_t DYNAMIC_BUFFER_MEM *data) {
    uint16_t dynamic_keymap_eeprom_size = DYNAMIC_KEYMAP_LAYER_COUNT * MATRIX_ROWS * MATRIX_COLS * 2;
    uint8_t DYNAMIC_BUFFER_MEM *target = (uint8_t DYNAMIC_BUFFER_MEM *)(DYNAMIC_KEYMAP_EEPROM_ADDR + offset);
    uint8_t DYNAMIC_BUFFER_MEM *buffer = data;
#ifndef AK820_BOARD
    uint8_t DYNAMIC_BUFFER_MEM *source = buffer;
#endif
    if (!size) return;
#ifdef AK820_BOARD
    if (size > 28) return;
#endif
    dynamic_buffer_size_t count = size;

#ifdef VIAL_ENABLE
    /* ensure the writes are bounded */
    if (offset >= dynamic_keymap_eeprom_size || dynamic_keymap_eeprom_size - offset < size)
        return;

#ifndef VIAL_INSECURE
    /* Check whether it is trying to send a QK_BOOT keycode; only allow setting these if unlocked */
    if (!vial_unlocked) {
#ifdef AK820_BOARD
        uint8_t DYNAMIC_BUFFER_MEM *cursor = buffer;
        uint8_t remaining = count;
        if (offset % 2 != 0) {
            uint8_t prior = eeprom_read_byte(target - 1);
            if (prior == (QK_BOOT >> 8) && *cursor == (QK_BOOT & 0xFF))
                *cursor = 0xFF;
            ++cursor;
            --remaining;
        }
        if ((offset + size) % 2 != 0) {
            uint8_t following = eeprom_read_byte(target + count);
            if (buffer[count - 1] == (QK_BOOT >> 8) && following == (QK_BOOT & 0xFF))
                buffer[count - 1] = 0xFF;
            --remaining;
        }
        while (remaining) {
            if (cursor[0] == (QK_BOOT >> 8) && cursor[1] == (QK_BOOT & 0xFF)) {
                cursor[0] = 0xFF;
                cursor[1] = 0xFF;
            }
            cursor += 2;
            remaining -= 2;
        }
#else
        /* how much of the input array we'll have to check in the loop */
        dynamic_buffer_size_t chk_offset = 0;
        dynamic_buffer_size_t chk_sz = count;

        /* initial byte misaligned -- this means the first keycode will be a combination of existing and new data */
        if (offset % 2 != 0) {
            uint16_t kc = (eeprom_read_byte(target - 1) << 8) | buffer[0];
            if (kc == QK_BOOT)
                buffer[0] = 0xFF;

            /* no longer have to check the first byte */
            chk_offset += 1;
        }

        /* final byte misaligned -- this means the last keycode will be a combination of new and existing data */
        if ((offset + size) % 2 != 0) {
            uint16_t kc = (buffer[count - 1] << 8) | eeprom_read_byte(target + count);
            if (kc == QK_BOOT)
                buffer[count - 1] = 0xFF;

            /* no longer have to check the last byte */
            chk_sz -= 1;
        }

        /* check the entire array, replace any instances of QK_BOOT with invalid keycode 0xFFFF */
        for (dynamic_buffer_size_t i = chk_offset; i < chk_sz; i += 2) {
            uint16_t kc = (buffer[i] << 8) | buffer[i + 1];
            if (kc == QK_BOOT) {
                buffer[i] = 0xFF;
                buffer[i + 1] = 0xFF;
            }
        }
#endif
    }
#endif
#endif

#ifdef AK820_BOARD
    /* The board backend compares each byte, batches pages and verifies the
     * durable write. Repeating its comparison through byte wrappers adds no
     * guarantee and is costly on the 8051 generic-pointer ABI. */
    ak820_eeprom_write_block_xdata(buffer, (void *)(uintptr_t)(DYNAMIC_KEYMAP_EEPROM_ADDR + offset), size);
#else
    for (dynamic_buffer_size_t i = 0; i < count; i++) {
        if (offset + i < dynamic_keymap_eeprom_size) {
            eeprom_update_byte(target, *source);
        }
        source++;
        target++;
    }
#endif
}

uint16_t keycode_at_keymap_location(uint8_t layer_num, uint8_t row, uint8_t column) {
#ifdef AK820_BOARD
    return dynamic_keymap_get_keycode(layer_num, row, column);
#else
    if (layer_num < DYNAMIC_KEYMAP_LAYER_COUNT && row < MATRIX_ROWS && column < MATRIX_COLS) {
        return dynamic_keymap_get_keycode(layer_num, row, column);
    }
    return KC_NO;
#endif
}

#ifdef ENCODER_MAP_ENABLE
uint16_t keycode_at_encodermap_location(uint8_t layer_num, uint8_t encoder_idx, bool clockwise) {
#ifdef AK820_BOARD
    return dynamic_keymap_get_encoder(layer_num, encoder_idx, clockwise);
#else
    if (layer_num < DYNAMIC_KEYMAP_LAYER_COUNT && encoder_idx < NUM_ENCODERS) {
        return dynamic_keymap_get_encoder(layer_num, encoder_idx, clockwise);
    }
    return KC_NO;
#endif
}
#endif // ENCODER_MAP_ENABLE

uint8_t dynamic_keymap_macro_get_count(void) {
    return DYNAMIC_KEYMAP_MACRO_COUNT;
}

uint16_t dynamic_keymap_macro_get_buffer_size(void) {
    return DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE;
}

void dynamic_keymap_macro_get_buffer(uint16_t offset, uint16_t size, uint8_t DYNAMIC_BUFFER_MEM *data) {
#ifdef AK820_BOARD
    ak820_dynamic_read_buffer(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR,
                             ak820_macro_length(), offset, size, data);
#else
    uint16_t macro_size = DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE;
    uint16_t available = offset < macro_size ? macro_size - offset : 0;
    uint8_t DYNAMIC_BUFFER_MEM *source = (uint8_t DYNAMIC_BUFFER_MEM *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + offset);
    uint8_t DYNAMIC_BUFFER_MEM *target = (uint8_t DYNAMIC_BUFFER_MEM *)data;
#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
    if (size > 28) return;
#endif
    if (available > size) available = size;
    dynamic_buffer_size_t count = size;
    dynamic_buffer_size_t valid = available;
    for (dynamic_buffer_size_t i = 0; i < count; i++) {
        if (i < valid) {
            *target = eeprom_read_byte(source);
        } else {
            *target = 0x00;
        }
        source++;
        target++;
    }
#endif
}

#ifdef AK820_BOARD
bool dynamic_keymap_macro_set_buffer(uint16_t offset, uint16_t size, uint8_t DYNAMIC_BUFFER_MEM *data) {
    return ak820_macro_write(offset, size, data);
}
#else
void dynamic_keymap_macro_set_buffer(uint16_t offset, uint16_t size, uint8_t DYNAMIC_BUFFER_MEM *data) {
    uint8_t *target = (uint8_t *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + offset);
    uint8_t *source = data;
    for (uint16_t i = 0; i < size; i++) {
        if (offset + i < DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE) {
            eeprom_update_byte(target, *source);
        }
        source++;
        target++;
    }
}
#endif

void dynamic_keymap_macro_reset(void) {
#ifdef AK820_BOARD
    ak820_macro_reset();
#else
    uint8_t *p = (uint8_t *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR);
    uint8_t *end = (uint8_t *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE);
    while (p != end) {
        eeprom_update_byte(p, 0);
        ++p;
    }
#endif
}

static uint16_t decode_keycode(uint16_t kc) {
    /* map 0xFF01 => 0x0100; 0xFF02 => 0x0200, etc */
    if (kc > 0xFF00)
        return (kc & 0xFF) << 8;
    return kc;
}

void dynamic_keymap_macro_send(uint8_t id) {
#ifdef AK820_BOARD
    /* Extended keycodes can dispatch a macro again through action_exec.
     * SDCC's static interpreter locals cannot support nested playback. */
    static bool sending;
    if (sending) return;
#endif
    if (id >= DYNAMIC_KEYMAP_MACRO_COUNT) {
        return;
    }

#ifdef AK820_BOARD
    // The Vial GUI never writes the upstream last-byte busy marker.
    // AK820 commits only complete validated streams using a separate byte.
    if (!ak820_macro_ready()) return;
    uint16_t p;
#else
    // Check the last byte of the buffer.
    // If it's not zero, then we are in the middle
    // of buffer writing, possibly an aborted buffer
    // write. So do nothing.
    uint8_t *p = (uint8_t *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE - 1);
    if (eeprom_read_byte(p) != 0) {
        return;
    }
#endif

    // Skip N null characters
    // p will then point to the Nth macro
#ifdef AK820_BOARD
    /* EEPROM tokens are 16-bit offsets, never generic C memory addresses. */
    p = DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR;
    uint16_t end = DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + ak820_macro_length();
#else
    p = (uint8_t *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR);
    uint8_t *end = (uint8_t *)(DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR + DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE);
#endif
    while (id > 0) {
        // If we are past the end of the buffer, then the buffer
        // contents are garbage, i.e. there were not DYNAMIC_KEYMAP_MACRO_COUNT
        // nulls in the buffer.
        if (p == end) {
            return;
        }
        if (eeprom_read_byte((const uint8_t *)(uintptr_t)p) == 0) {
            --id;
        }
        ++p;
    }

#ifdef AK820_BOARD
    /* All preflight returns precede this point; every interpreter exit
     * below reaches the release at the end of the function. */
    sending = true;
#    ifdef AK820_COMPACT_TAPPING
    ak820_macro_cancelled = ak820_macro_primitive = false;
#    endif
    /* The committed prefix can end inside an instruction if its metadata
     * is damaged. Never read a missing operand from the previous upload. */
    _Static_assert(SS_TAP_CODE == 1 && SS_DOWN_CODE == 2 && SS_UP_CODE == 3 && SS_DELAY_CODE == 4 &&
                   VIAL_MACRO_EXT_TAP == 5 && VIAL_MACRO_EXT_DOWN == 6 && VIAL_MACRO_EXT_UP == 7,
                   "Vial macro opcode order");
    while (p < end
#    ifdef AK820_COMPACT_TAPPING
           && !ak820_macro_cancelled
#    endif
    ) {
        uint8_t c = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
        if (!c || c >= 128) break;
        if (c != SS_QMK_PREFIX) {
            send_char(c);
            for (uint8_t delay = DYNAMIC_KEYMAP_MACRO_DELAY; delay; --delay) wait_ms(1);
            continue;
        }
        if (end - p < 2) break;
        uint8_t op = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
        if (!op || op > VIAL_MACRO_EXT_UP) break;
        uint8_t low = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
        if (!low) break;
        if (op <= SS_UP_CODE) {
#    ifdef AK820_COMPACT_TAPPING
            ak820_macro_primitive = op != SS_TAP_CODE;
#    endif
            if (op == SS_TAP_CODE) tap_code(low);
            else if (op == SS_DOWN_CODE) register_code(low);
            else unregister_code(low);
        } else {
            if (p == end) break;
            uint8_t high = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
            if (!high) break;
            if (op == SS_DELAY_CODE) {
                uint16_t ms = (uint16_t)(low - 1) + (uint16_t)(high - 1) * 255u;
                while (ms--) wait_ms(1);
                continue;
            }
            uint16_t kc = decode_keycode(low | ((uint16_t)high << 8));
#    ifdef AK820_COMPACT_TAPPING
            ak820_macro_primitive = op != VIAL_MACRO_EXT_TAP;
#    endif
            if (op == VIAL_MACRO_EXT_TAP) vial_keycode_tap(kc);
            else if (op == VIAL_MACRO_EXT_DOWN) vial_keycode_down(kc);
            else vial_keycode_up(kc);
        }
#    ifdef AK820_COMPACT_TAPPING
        ak820_macro_primitive = false;
#    endif
    }
#else
    // Send the macro string one or three chars at a time
    // by making temporary 1 or 3 char strings
    char data[4] = {0, 0, 0, 0};
    while (p < end) {
        data[0] = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
        data[1] = 0;
        // Stop at the null terminator of this macro string
        if (data[0] == 0) {
            break;
        }
        if (data[0] == SS_QMK_PREFIX) {
            // If the char is magic, process it as indicated by the next character
            // (tap, down, up, delay)
            data[1] = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
            if (data[1] == 0)
                break;
            if (data[1] == SS_TAP_CODE || data[1] == SS_DOWN_CODE || data[1] == SS_UP_CODE) {
                // For tap, down, up, just stuff it into the array and send_string it
                data[2] = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
                /* An earlier extended action used the fourth byte as data. */
                data[3] = 0;
                if (data[2] != 0) send_string(data);
            } else if (data[1] == VIAL_MACRO_EXT_TAP || data[1] == VIAL_MACRO_EXT_DOWN || data[1] == VIAL_MACRO_EXT_UP) {
                data[2] = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
                if (data[2] != 0) {
                    data[3] = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
                    if (data[3] != 0) {
                        uint16_t kc;
                        memcpy(&kc, &data[2], sizeof(kc));
                        kc = decode_keycode(kc);
                        switch (data[1]) {
                        case VIAL_MACRO_EXT_TAP:
                            vial_keycode_tap(kc);
                            break;
                        case VIAL_MACRO_EXT_DOWN:
                            vial_keycode_down(kc);
                            break;
                        case VIAL_MACRO_EXT_UP:
                            vial_keycode_up(kc);
                            break;
                        }
                    }
                }
            } else if (data[1] == SS_DELAY_CODE) {
                // For delay, decode the delay and wait_ms for that amount
                uint8_t d0 = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
                uint8_t d1 = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
                if (d0 == 0 || d1 == 0)
                    break;
                // we cannot use 0 for these, need to subtract 1 and use 255 instead of 256 for delay calculation
                uint16_t ms = (uint16_t)(d0 - 1) + (uint16_t)(d1 - 1) * 255u;
                while (ms--) wait_ms(1);
            }
        } else {
            send_string_with_delay(data, DYNAMIC_KEYMAP_MACRO_DELAY);
        }
    }
#endif
#ifdef AK820_BOARD
#    ifdef AK820_COMPACT_TAPPING
    ak820_macro_primitive = false;
#    endif
    sending = false;
#endif
}
