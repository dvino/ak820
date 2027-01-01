#include "sdcc_dummy_macros.h"
// Copyright 2022 Nick Brassel (@tzarc)
// SPDX-License-Identifier: GPL-2.0-or-later

#if defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(AK820_COMPRESS_DEFAULT_KEYMAP) && !defined(AK820_DEFAULT_KEYMAP_EXTRACT)
#    pragma constseg AK820LOW
#endif

// Pull the actual keymap code so that we can inspect stuff from it
#include KEYMAP_C

// Allow for keymap or userspace rules.mk to specify an alternate location for the keymap array
#ifdef INTROSPECTION_KEYMAP_C
#    include INTROSPECTION_KEYMAP_C
#endif // INTROSPECTION_KEYMAP_C

#include "keymap_introspection.h"

////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
// Key mapping

#if defined(AK820_COMPRESS_DEFAULT_KEYMAP) && !defined(AK820_DEFAULT_KEYMAP_EXTRACT)
#    if !defined(__SDCC) || !defined(__SDCC_MODEL_LARGE) || !defined(VIA_ENABLE)
#        error Unsupported default-keymap compression configuration
#    endif
#    include "ak820_default_keymap.inc"
#    define NUM_KEYMAP_LAYERS_RAW AK820_DEFAULT_LAYERS
#else
#define NUM_KEYMAP_LAYERS_RAW ((uint8_t)(sizeof(keymaps) / ((MATRIX_ROWS) * (MATRIX_COLS) * sizeof(uint16_t))))

#ifdef AK820_DEFAULT_KEYMAP_EXTRACT
const uint8_t __code ak820_default_metadata[] = {
    MATRIX_ROWS, MATRIX_COLS, NUM_KEYMAP_LAYERS_RAW, sizeof(uint16_t), KC_NO, KC_TRNS
};
#endif
#endif

uint8_t keymap_layer_count_raw(void) {
    return NUM_KEYMAP_LAYERS_RAW;
}

__attribute__((weak)) uint8_t keymap_layer_count(void) {
    return keymap_layer_count_raw();
}

#ifdef DYNAMIC_KEYMAP_ENABLE
_Static_assert(NUM_KEYMAP_LAYERS_RAW <= MAX_LAYER, "Number of keymap layers exceeds maximum set by DYNAMIC_KEYMAP_LAYER_COUNT");
#else
_Static_assert(NUM_KEYMAP_LAYERS_RAW <= MAX_LAYER, "Number of keymap layers exceeds maximum set by LAYER_STATE_(8|16|32)BIT");
#endif

#if defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(AK820_COMPRESS_DEFAULT_KEYMAP) && defined(AK820_KEYMAP_WORDS_ASM) && !defined(AK820_DEFAULT_KEYMAP_EXTRACT)
#    include "dynamic_keymap.h"
#    include "eeprom.h"
#    if !defined(AK820_WORD_HOOKS_PRESERVE_RN) || AK820_WORD_HOOKS_PRESERVE_RN != 1
#        error Reset requires the audited register-preserving EEPROM hook
#    endif
_Static_assert(DYNAMIC_KEYMAP_EEPROM_ADDR == 0x40 && DYNAMIC_KEYMAP_LAYER_COUNT == 6 &&
               AK820_DEFAULT_LAYERS == 2 && sizeof(ak820_default_classes) == 64 &&
               sizeof(ak820_default_payload) <= 255, "AK820 reset geometry");
/* The generator verifies a contiguous payload in row order. Consume each
 * class exactly once, then emit four transparent layers. R6:R7 is the next
 * address, R2/R3 the class byte and count, R4/R5 the two stream offsets.
 * The native hook preserves R0..R7 and receives the high byte first. */
void ak820_reset_board_keys(void) __naked {
    __asm
        mov r4,#0
        mov r5,#0
        mov r6,#0
        mov r7,#0x40
    00001$:
        mov dptr,#_ak820_default_classes
        mov a,r4
        movc a,@a+dptr
        mov r2,a
        inc r4
        mov r3,#4
    00002$:
        mov r0,#0
        mov a,r2
        anl a,#3
        mov r1,a
        jnb acc.1,00003$
        mov dptr,#_ak820_default_payload
        mov a,r5
        movc a,@a+dptr
        inc r5
        mov r1,a
        mov a,r2
        jnb acc.0,00003$
        mov a,r5
        movc a,@a+dptr
        inc r5
        mov r0,a
    00003$:
        mov a,r0
        lcall 00006$
        mov a,r1
        lcall 00006$
        mov a,r2
        rr a
        rr a
        mov r2,a
        djnz r3,00002$
        cjne r4,#64,00001$
    00004$:
        clr a
        lcall 00006$
        mov a,#1
        lcall 00006$
        cjne r6,#6,00004$
        cjne r7,#0x40,00004$
        ret
    00006$:
        mov dptr,#_eeprom_update_byte_PARM_2
        movx @dptr,a
        mov dpl,r7
        mov dph,r6
        mov b,#0
        inc r7
        cjne r7,#0,00007$
        inc r6
    00007$:
        ljmp _eeprom_update_byte
    __endasm;
}
#endif

uint16_t keycode_at_keymap_location_raw(uint8_t layer_num, uint8_t row, uint8_t column) {
//__attribute__((weak)) uint16_t keycode_at_keymap_location(uint8_t layer_num, uint8_t row, uint8_t column) {
    //ac_dprintf("layer:%x:row:%x:col:%x\n",layer_num,row,column);
#if defined(AK820_COMPRESS_DEFAULT_KEYMAP) && !defined(AK820_DEFAULT_KEYMAP_EXTRACT)
    uint8_t row_index, pos, i, kind, bits;
    uint16_t value;
    if (layer_num >= NUM_KEYMAP_LAYERS_RAW || row >= MATRIX_ROWS || column >= MATRIX_COLS) return KC_TRNS;
    row_index = layer_num * MATRIX_ROWS + row;
    pos = ak820_default_offsets[row_index];
    for (i = 0;; ++i) {
        bits = ak820_default_classes[(uint8_t)(row_index * 2 + (i >> 2))];
        kind = (bits >> ((i & 3) * 2)) & 3;
        if (i == column) break;
        if (kind >= 2) pos += kind - 1;
    }
    if (kind < 2) return kind;
    value = ak820_default_payload[pos];
    if (kind == 3) value |= (uint16_t)ak820_default_payload[(uint8_t)(pos + 1)] << 8;
    return value;
#else
    if (layer_num < NUM_KEYMAP_LAYERS_RAW && row < MATRIX_ROWS && column < MATRIX_COLS) {
        return pgm_read_word(&keymaps[layer_num][row][column]);
    }
    return KC_TRNS;
#endif
}

#ifndef VIA_ENABLE
__attribute__((weak)) uint16_t keycode_at_keymap_location(uint8_t layer_num, uint8_t row, uint8_t column) {
    return keycode_at_keymap_location_raw(layer_num, row, column);
}
#endif

////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
// Encoder mapping

#if defined(ENCODER_ENABLE) && defined(ENCODER_MAP_ENABLE)

#    define NUM_ENCODERMAP_LAYERS_RAW ((uint8_t)(sizeof(encoder_map) / ((NUM_ENCODERS) * (NUM_DIRECTIONS) * sizeof(uint16_t))))

uint8_t encodermap_layer_count_raw(void) {
    return NUM_ENCODERMAP_LAYERS_RAW;
}

__attribute__((weak)) uint8_t encodermap_layer_count(void) {
    return encodermap_layer_count_raw();
}

_Static_assert(NUM_KEYMAP_LAYERS_RAW == NUM_ENCODERMAP_LAYERS_RAW, "Number of encoder_map layers doesn't match the number of keymap layers");

uint16_t keycode_at_encodermap_location_raw(uint8_t layer_num, uint8_t encoder_idx, bool clockwise) {
    if (layer_num < NUM_ENCODERMAP_LAYERS_RAW && encoder_idx < NUM_ENCODERS) {
        return pgm_read_word(&encoder_map[layer_num][encoder_idx][clockwise ? 0 : 1]);
    }
    return KC_TRNS;
}

#ifndef VIA_ENABLE
__attribute__((weak)) uint16_t keycode_at_encodermap_location(uint8_t layer_num, uint8_t encoder_idx, bool clockwise) {
    return keycode_at_encodermap_location_raw(layer_num, encoder_idx, clockwise);
}
#endif

#endif // defined(ENCODER_ENABLE) && defined(ENCODER_MAP_ENABLE)

////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
// Combos

#if defined(COMBO_ENABLE) && !defined(VIAL_COMBO_ENABLE)

uint16_t combo_count_raw(void) {
    return sizeof(key_combos) / sizeof(combo_t);
}
__attribute__((weak)) uint16_t combo_count(void) {
    return combo_count_raw();
}

combo_t* combo_get_raw(uint16_t combo_idx) {
    return &key_combos[combo_idx];
}
__attribute__((weak)) combo_t* combo_get(uint16_t combo_idx) {
    return combo_get_raw(combo_idx);
}

#endif // defined(COMBO_ENABLE)
