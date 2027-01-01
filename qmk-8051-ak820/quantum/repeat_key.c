#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
/* SDCC 4.6: keep loop expressions local to reduce AK820 CODE. */
#pragma noinvariant
#endif

#include "sdcc_dummy_macros.h"
// Copyright 2022-2023 Google LLC
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     https://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

#include "repeat_key.h"
#include "quantum_keycodes.h"
#include <string.h>

// Variables saving the state of the last key press.
static keyrecord_t last_record;
static uint8_t     last_mods   = 0;
// Signed count of the number of times the last key has been repeated or
// alternate repeated: it is 0 when a key is pressed normally, positive when
// repeated, and negative when alternate repeated.
static int8_t last_repeat_count = 0;
// The repeat_count, but set to 0 outside of repeat_key_invoke() so that it is
// nonzero only while a repeated key is being processed.
static int8_t processing_repeat_count = 0;
#ifdef AK820_BOARD
static bool ak820_repeat_invoking;
#endif
/* A single Repeat action may be held at a time. Keep its owner independently
 * of last_record, which other physical key presses continue to update. */
static keyrecord_t registered_record;
static int8_t registered_repeat_count;
static uint8_t registered_mods;

void repeat_key_cancel(void) {
    registered_record.keycode = 0;
}

uint16_t get_last_keycode(void) {
    return last_record.keycode;
}

uint8_t get_last_mods(void) {
    return last_mods;
}

void set_last_keycode(uint16_t keycode) {
    keyrecord_t record;
    memset(&record, 0, sizeof(record));
#ifndef NO_ACTION_TAPPING
    record.tap.count = 1;
#endif
    set_last_record(keycode, &record);
}

void set_last_mods(uint8_t mods) {
    last_mods = mods;
}

void set_last_record(uint16_t keycode, keyrecord_t AK820_RECORD_MEM *record) {
    AK820_COPY_RECORD(last_record, record);
    last_record.keycode = keycode;
    last_repeat_count   = 0;
}

/** @brief Updates `last_repeat_count` in direction `dir`. */
static void update_last_repeat_count(int8_t dir) {
    if ((dir < 0) != (last_repeat_count < 0)) {
        last_repeat_count = dir;
    } else if (dir < 0 ? last_repeat_count > -127 : last_repeat_count < 127) {
        last_repeat_count += dir;
    }
}

int8_t get_repeat_key_count(void) {
    return processing_repeat_count;
}

static void repeat_invoke(const keyevent_t AK820_RECORD_MEM *event, bool alternate) {
    // It is possible (e.g. in rolled presses) that the last key changes while
    // the Repeat Key is pressed. To prevent stuck keys, it is important to
    // remember separately what key record was processed on press so that the
    // the corresponding record is generated on release.
    // Since this function calls process_record(), it may recursively call
    // itself. We return early if `processing_repeat_count` is nonzero to
    // prevent infinite recursion.
#ifdef AK820_BOARD
    if (ak820_repeat_invoking) return;
#endif
    if (processing_repeat_count) {
        return;
    }

    if (event->pressed) {
        /* A second Repeat position must not replace a still-held action.
         * Ignore it until the owning position has released. */
        if (registered_record.keycode || !last_record.keycode) return;
        AK820_COPY_RECORD(registered_record, &last_record);
        registered_mods = last_mods;
#ifndef NO_ALT_REPEAT_KEY
        if (alternate) {
            registered_record.keycode = get_alt_repeat_key_keycode();
            if (!registered_record.keycode) return;
            // Alternate keycodes already include their captured modifiers.
            registered_mods = 0;
        }
#endif
        update_last_repeat_count(alternate ? -1 : 1);
        register_weak_mods(registered_mods);
        registered_repeat_count = last_repeat_count;
    } else {
        /* Release the registered action even if remembered history changes. */
        if (!registered_record.keycode || event->key.row != registered_record.event.key.row ||
            event->key.col != registered_record.event.key.col) return;
    }

    // Generate a keyrecord and plumb it into the event pipeline.
    AK820_COPY_RECORD(registered_record.event, event);
    processing_repeat_count = registered_repeat_count;
#ifdef AK820_BOARD
    ak820_repeat_invoking = true;
#endif
    process_record(&registered_record);
#ifdef AK820_BOARD
    ak820_repeat_invoking = false;
#endif
    processing_repeat_count = 0;

    // On release, restore the mods state.
    /* Nested macro injection reuses SDCC's static action_exec record. The
     * caller's event pointer may now describe a different event; our copied
     * registered record retains this invocation's press/release state. */
    if (!registered_record.event.pressed) {
        unregister_weak_mods(registered_mods);
        registered_record.keycode = 0;
    }
}

void repeat_key_invoke(const keyevent_t AK820_RECORD_MEM *event) {
    repeat_invoke(event, false);
}

#ifndef NO_ALT_REPEAT_KEY
/* Keep the first match, including B -> W before E -> B. */
static const uint8_t alt_modified[][2] PROGMEM = {
    {KC_F   , KC_B   },  // Forward / Backward.
    {KC_D   , KC_U   },  // Down / Up.
    {KC_N   , KC_P   },  // Next / Previous.
    {KC_A   , KC_E   },  // Home / End.
    {KC_O   , KC_I   },  // Older / Newer in Vim jump list.
};
static const uint8_t alt_plain[][2] PROGMEM = {
    {KC_J   , KC_K   },  // Down / Up.
    {KC_H   , KC_L   },  // Left / Right.
    // These two lines map W and E to B, and B to W.
    {KC_W   , KC_B   },  // Forward / Backward by word.
    {KC_E   , KC_B   },  // Forward / Backward by word.
};
static const uint8_t alt_common[][2] PROGMEM = {
    {KC_LEFT, KC_RGHT},  // Left / Right Arrow.
    {KC_UP  , KC_DOWN},  // Up / Down Arrow.
    {KC_HOME, KC_END },  // Home / End.
    {KC_PGUP, KC_PGDN},  // Page Up / Page Down.
    {KC_BSPC, KC_DEL },  // Backspace / Delete.
    {KC_LBRC, KC_RBRC},  // Brackets [ ] and { }.
#ifdef EXTRAKEY_ENABLE
    {KC_WBAK, KC_WFWD},  // Browser Back / Forward.
    {KC_MNXT, KC_MPRV},  // Next / Previous Media Track.
    {KC_MFFD, KC_MRWD},  // Fast Forward / Rewind Media.
    {KC_VOLU, KC_VOLD},  // Volume Up / Down.
    {KC_BRIU, KC_BRID},  // Brightness Up / Down.
#endif  // EXTRAKEY_ENABLE
#ifdef MOUSEKEY_ENABLE
    {KC_MS_L, KC_MS_R},  // Mouse Cursor Left / Right.
    {KC_MS_U, KC_MS_D},  // Mouse Cursor Up / Down.
    {KC_WH_L, KC_WH_R},  // Mouse Wheel Left / Right.
    {KC_WH_U, KC_WH_D},  // Mouse Wheel Up / Down.
#endif  // MOUSEKEY_ENABLE
};

#if defined(AK820_CLASSIC_INPUT) && defined(__SDCC_mcs51) && defined(NO_ACTION_TAPPING) && !defined(SWAP_HANDS_ENABLE) && defined(EXTRAKEY_ENABLE) && defined(MOUSEKEY_ENABLE)
#    define AK820_ALT_BUILTIN_ASM
_Static_assert(sizeof(alt_modified) == 10 && sizeof(alt_plain) == 8 && sizeof(alt_common) == 30, "Alt pair counts");
_Static_assert(QK_MODS == 0x100 && QK_MODS_MAX == 0x1fff && (MOD_LCTL | MOD_LALT | MOD_LGUI) == 13, "Alt prefix");
/* DPL is the basic usage, DPH is the encoded modifier prefix. Combine
 * both hands, then scan the selected CODE table followed by the common
 * pairs. R0 indexes a byte, R1 counts down and R2 holds the prefix. */
static uint16_t alt_builtin(uint16_t code, uint8_t mods) __naked {
    code; mods;
    __asm
        mov a,dph
        anl a,#0xe0
        jz 09601$
        mov dptr,#0
        ret
09601$:
        push ar0
        push ar1
        push ar2
        mov b,dpl
        mov r2,dph
        mov dptr,#_alt_builtin_PARM_2
        movx a,@dptr
        mov r0,a
        anl a,#0xf0
        jz 09602$
        orl ar2,#0x10
        swap a
09602$:
        orl a,r0
        anl a,#0x0f
        orl a,r2
        mov r2,a
        anl a,#0x0d
        jz 09603$
        mov dptr,#_alt_modified
        mov r1,#10
        sjmp 09604$
09603$:
        mov dptr,#_alt_plain
        mov r1,#8
09604$:
        clr c
09605$:
        mov r0,#0
09606$:
        mov a,r0
        movc a,@a+dptr
        xrl a,b
        jz 09607$
        inc r0
        djnz r1,09606$
        jc 09608$
        setb c
        mov dptr,#_alt_common
        mov r1,#30
        sjmp 09605$
09607$:
        mov a,r0
        xrl a,#1
        movc a,@a+dptr
        mov dpl,a
        mov dph,r2
        sjmp 09609$
09608$:
        mov dptr,#0
09609$:
        pop ar2
        pop ar1
        pop ar0
        ret
    __endasm;
}
#endif

/**
 * @brief Find alternate keycode from a table of opposing keycode pairs.
 * @param table Array of pairs of basic keycodes, declared as PROGMEM.
 * @param table_size_bytes The size of the table in bytes.
 * @param target The basic keycode to find.
 * @return The alternate basic keycode, or KC_NO if none was found.
 *
 * @note The table keycodes and target must be basic keycodes.
 *
 * This helper is used several times below to define alternate keys. Given a
 * table of pairs of basic keycodes, the function finds the pair containing
 * `target` and returns the other keycode in the pair.
 */
#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
/* All callers use static const tables in CODE. Avoid generic-pointer reads. */
#    define ALT_TABLE_MEM __code
#    define ALT_TABLE_READ(p) (*(p))
#else
#    define ALT_TABLE_MEM
#    define ALT_TABLE_READ(p) pgm_read_byte(p)
#endif
static uint8_t find_alt_keycode(const uint8_t ALT_TABLE_MEM (*table)[2], uint8_t table_size_bytes, uint8_t target) {
    const uint8_t ALT_TABLE_MEM *keycodes = (const uint8_t ALT_TABLE_MEM *)table;
    for (uint8_t i = 0; i < table_size_bytes; ++i) {
        if (target == ALT_TABLE_READ(keycodes + i)) {
            // Xor (i ^ 1) the index to get the other element in the pair.
            return ALT_TABLE_READ(keycodes + (i ^ 1));
        }
    }
    return KC_NO;
}
#undef ALT_TABLE_MEM
#undef ALT_TABLE_READ

#ifdef AK820_CLASSIC_INPUT
#    include "vial.h"
#    include "dynamic_keymap.h"
#    include "ak820_nvm.h"
#    include "ak820_extensions.h"
#    include "bitwise.h"

/* NVM writes are synchronous and flushed before returning to event dispatch.
 * CODE reads therefore see the committed row, without a second RAM table. */
#ifdef __SDCC_mcs51
/* Read each committed six-byte row in place. R7:R6 are the input usage
 * and mods, R3:R2 the winning usage and encoded QK_MODS prefix, R4 the
 * best specificity plus one. R5 tries forward, reverse, then default.
 * A prefix >= 0x20 is a dual-role tap and loses its hold function.
 * The caller checks storage health before entering this leaf. */
_Static_assert(AK820_NVM_BASE + AK820_ALT_REPEAT_ADDR == 0xdec0 &&
               AK820_ALT_REPEAT_SIZE == 6 && AK820_EXTENSION_ENTRIES == 8, "Alt Repeat CODE layout");
_Static_assert(KC_A == 4 && KC_EXSEL == 164 && QK_LAYER_MOD == 0x5000, "Alt Repeat key range");
static uint16_t ak820_alt_repeat(uint16_t code, uint8_t mods) __naked {
    code; mods;
    __asm
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        push ar5
        push ar6
        push ar7
        mov r7,dpl
        mov r4,#0
        mov r2,#0
        mov r3,#1
        mov a,r7
        jz 00031$
        mov a,dph
        cjne a,#0x50,00001$
    00001$:
        jc 00002$
    00031$:
        ljmp 00027$
    00002$:
        cjne a,#0x20,00003$
    00003$:
        jc 00004$
        clr a
    00004$:
        jnb acc.4,00005$
        swap a
        anl a,#0xf0
    00005$:
        mov r6,a
        mov dptr,#_ak820_alt_repeat_PARM_2
        movx a,@dptr
        orl a,r6
        mov r6,a
        mov dptr,#0xdec0
    00006$:
        mov a,#5
        movc a,@a+dptr
        anl a,#0xf8
        cjne a,#8,00009$
        ; Never dispatch an unvalidated action, including from damaged NVM.
        mov r5,#0
    00007$:
        mov a,r5
        inc a
        movc a,@a+dptr
        mov r0,a
        mov a,r5
        movc a,@a+dptr
        jz 00032$
        add a,#-4
        add a,#-161
        jc 00034$
        mov a,r0
        add a,#-0x50
        jc 00009$
        sjmp 00033$
    00032$:
        mov a,r0
        jnz 00009$
        sjmp 00033$
    00034$:
        ; A is usage minus 165. System, consumer and mouse codes
        ; accept no prefix or a nonempty QK_MODS prefix.
        add a,#-30
        jnc 00035$
        add a,#-10
        add a,#-19
        jc 00009$
    00035$:
        mov a,r0
        add a,#-32
        jc 00009$
        cjne r0,#16,00033$
        sjmp 00009$
    00033$:
        inc r5
        inc r5
        cjne r5,#4,00007$
        mov r5,#0
        sjmp 00011$
    00009$:
        ljmp 00026$
    00011$:
        mov a,#5
        movc a,@a+dptr
        mov b,a
        cjne r5,#4,00012$
        jnb b.0,00015$
        cjne r3,#1,00015$
        clr a
        sjmp 00016$
    00012$:
        mov a,r5
        jz 00013$
        jnb b.1,00015$
    00013$:
        movc a,@a+dptr
        cjne a,ar7,00015$
        mov a,r5
        inc a
        movc a,@a+dptr
        cjne a,#0x20,00014$
    00014$:
        jc 00028$
        clr a
    00028$:
        jnb acc.4,00016$
        swap a
        anl a,#0xf0
        sjmp 00016$
    00015$:
        sjmp 00025$
    00016$:
        mov r1,a
        mov a,#4
        movc a,@a+dptr
        orl a,r1
        mov r0,a
        jnb b.2,00017$
        swap a
        orl a,r0
        anl a,#15
        mov r0,a
        mov a,r1
        swap a
        orl a,r1
        anl a,#15
        mov r1,a
        mov a,r6
        swap a
        orl a,r6
        anl a,#15
        sjmp 00018$
    00017$:
        mov a,r6
    00018$:
        mov b,a
        anl a,r1
        cjne a,ar1,00025$
        mov a,r0
        cpl a
        anl a,b
        jnz 00025$
        cjne r5,#4,00019$
        sjmp 00022$
    00019$:
        mov b,#1
    00020$:
        mov a,r1
        jz 00021$
        dec a
        anl a,r1
        mov r1,a
        inc b
        sjmp 00020$
    00021$:
        mov a,r4
        clr c
        subb a,b
        jnc 00025$
        mov r4,b
    00022$:
        mov a,r5
        anl a,#2
        xrl a,#2
        mov r0,a
        movc a,@a+dptr
        mov r3,a
        mov a,r0
        inc a
        movc a,@a+dptr
        cjne a,#0x20,00023$
    00023$:
        jc 00024$
        clr a
    00024$:
        mov r2,a
    00025$:
        inc r5
        inc r5
        cjne r5,#6,00029$
    00026$:
        mov a,dpl
        add a,#6
        mov dpl,a
        cjne a,#0xf0,00030$
    00027$:
        mov dpl,r3
        mov dph,r2
        pop ar7
        pop ar6
        pop ar5
        pop ar4
        pop ar3
        pop ar2
        pop ar1
        pop ar0
        ret
    00029$:
        ljmp 00011$
    00030$:
        ljmp 00006$
    __endasm;
}
#else
static uint8_t alt_normalize(uint16_t code, uint8_t *mods) {
    if (code >= QK_MODS && code <= QK_MODS_MAX) {
        uint8_t m = QK_MODS_GET_MODS(code);
        *mods |= (m & 0x10) ? (m << 4) : m;
    } else if (code > QK_LAYER_TAP_MAX) return 0;
    return (uint8_t)code;
}
static bool alt_mods_match(uint8_t mods, uint8_t required, uint8_t allowed, uint8_t options) {
    allowed |= required;
    if (options & vial_arep_ignore_handedness) {
        mods = (mods & 15) | (mods >> 4);
        required = (required & 15) | (required >> 4);
        allowed = (allowed & 15) | (allowed >> 4);
    }
    return (mods & required) == required && !(mods & ~allowed);
}
static uint16_t alt_pack(uint8_t key, uint8_t mods) {
    uint8_t m = (mods & 0xf0) ? (uint8_t)(0x10 | (mods >> 4)) : mods;
    return ((uint16_t)m << 8) | key;
}
static bool alt_field(uint8_t low, uint8_t prefix) {
    if (!low) return !prefix;
    if (low >= KC_A && low <= KC_EXSEL) return prefix < 0x50;
    return prefix < 32 && prefix != 16 &&
           ((low >= 165 && low <= 194) || (low >= 205 && low <= 223));
}
static uint16_t ak820_alt_repeat(uint16_t keycode, uint8_t mods) {
    uint16_t result = KC_TRANSPARENT;
    int8_t best = -1;
    uint8_t input = alt_normalize(keycode, &mods);
    if (!ak820_nvm_ok()) return KC_NO;
    if (!input) return result;
    for (uint8_t i = 0; i < 8; ++i) {
        vial_alt_repeat_key_entry_t row;
        if (dynamic_keymap_get_alt_repeat(i, &row)) continue;
        const uint8_t *p = (const uint8_t *)&row;
        uint8_t options = p[5], a = p[0], b = p[2], am = 0, bm = 0;
        uint16_t ac = (uint16_t)a | ((uint16_t)p[1] << 8);
        uint16_t bc = (uint16_t)b | ((uint16_t)p[3] << 8);
        uint8_t allowed = p[4];
        if (!(options & vial_arep_enabled) || (options & 0xf0) ||
            !alt_field(a, p[1]) || !alt_field(b, p[3])) continue;
        a = alt_normalize(ac, &am); b = alt_normalize(bc, &bm);
        for (uint8_t direction = 0; direction < 2; ++direction) {
            uint8_t src = direction ? b : a, dst = direction ? a : b;
            uint8_t req = direction ? bm : am, dstmods = direction ? am : bm;
            if (direction && !(options & vial_arep_bidirectional)) break;
            if (input == src && alt_mods_match(mods, req, allowed, options)) {
                int8_t fit = bitpop(req);
                if (fit > best) { best = fit; result = alt_pack(dst, dstmods); }
            }
        }
        if ((options & vial_arep_default) && best < 0 && result == KC_TRANSPARENT &&
            alt_mods_match(mods, 0, allowed, options)) result = alt_pack(b, bm);
    }
    return result;
}
#endif
#endif

uint16_t get_alt_repeat_key_keycode(void) {
    uint16_t keycode = last_record.keycode;
    uint8_t  mods    = last_mods;

    // Call the user callback first to give it a chance to override the default
    // alternate key definitions that follow.
    uint16_t alt_keycode = get_alt_repeat_key_keycode_user(keycode, mods);
#ifdef AK820_CLASSIC_INPUT
    if (!ak820_nvm_ok()) return KC_NO;
    if (alt_keycode == KC_TRANSPARENT) alt_keycode = ak820_alt_repeat(keycode, mods);
#endif

    if (alt_keycode != KC_TRANSPARENT) {
        return alt_keycode;
    }

#ifdef AK820_ALT_BUILTIN_ASM
    return alt_builtin(keycode, mods);
#else
    // Convert 8-bit mods to the 5-bit format used in keycodes. This is lossy:
    // if left and right handed mods were mixed, they all become right handed.
    mods = ((mods & 0xf0) ? /* set right hand bit */ 0x10 : 0)
           // Combine right and left hand mods.
           | (((mods >> 4) | mods) & 0xf);

    // Explicit range predicates also compile with the pinned SDCC front end.
    if (keycode >= QK_MODS && keycode <= QK_MODS_MAX) {
        mods |= QK_MODS_GET_MODS(keycode);
        keycode = QK_MODS_GET_BASIC_KEYCODE(keycode);
#ifndef NO_ACTION_TAPPING
    } else if (keycode >= QK_MOD_TAP && keycode <= QK_MOD_TAP_MAX) {
        keycode = QK_MOD_TAP_GET_TAP_KEYCODE(keycode);
#    ifndef NO_ACTION_LAYER
    } else if (keycode >= QK_LAYER_TAP && keycode <= QK_LAYER_TAP_MAX) {
        keycode = QK_LAYER_TAP_GET_TAP_KEYCODE(keycode);
#    endif
#endif
#ifdef SWAP_HANDS_ENABLE
    } else if (keycode >= QK_SWAP_HANDS && keycode <= QK_SWAP_HANDS_MAX) {
        if (IS_SWAP_HANDS_KEYCODE(keycode)) return KC_NO;
        keycode = QK_SWAP_HANDS_GET_TAP_KEYCODE(keycode);
#endif
    }

    if (IS_QK_BASIC(keycode)) {
        if ((mods & (MOD_LCTL | MOD_LALT | MOD_LGUI))) {
            alt_keycode = find_alt_keycode(alt_modified, sizeof(alt_modified), keycode);
        } else {
            alt_keycode = find_alt_keycode(alt_plain, sizeof(alt_plain), keycode);
        }

        if (!alt_keycode) {
            alt_keycode = find_alt_keycode(alt_common, sizeof(alt_common), keycode);
        }

        if (alt_keycode) {
            // Combine basic keycode with mods.
            return (mods << 8) | alt_keycode;
        }
    }

    return KC_NO; // No alternate key found.
#endif
}

void alt_repeat_key_invoke(const keyevent_t AK820_RECORD_MEM *event) {
    // Share ownership with Repeat so overlapping mappings cannot strand keys.
    repeat_invoke(event, true);
}

// Default implementation of get_alt_repeat_key_keycode_user().
__attribute__((weak)) uint16_t get_alt_repeat_key_keycode_user(uint16_t keycode, uint8_t mods) {
    return KC_TRANSPARENT;
}
#endif // NO_ALT_REPEAT_KEY
