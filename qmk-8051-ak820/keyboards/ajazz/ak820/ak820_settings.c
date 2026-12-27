// SPDX-License-Identifier: GPL-2.0-or-later
#include "ak820_settings.h"
#include "ak820_bytes.h"
#include "ak820_crc.h"
#include "ak820_leader_timeout.h"
#ifdef AK820_COMPACT_AUTOSHIFT
void ak820_autoshift_configure(uint8_t flags);
#endif
#ifdef CAPS_WORD_ENABLE
void ak820_caps_word_configure(uint8_t ru);
#endif

/* Keep the record on one 64-byte journal page. No generic QMK Settings struct
 * or callback table is used; enabling that implementation moves Combo data. */
_Static_assert((AK820_SETTINGS_ADDR & 63u) + AK820_SETTINGS_SIZE <= 64u, "settings page crossing");
_Static_assert(AK820_SETTINGS_ADDR == 0x6A8u, "settings ABI address");
static uint8_t AK820_XDATA current[AK820_SETTINGS_SIZE];
static uint8_t AK820_XDATA candidate[AK820_SETTINGS_SIZE];
extern void clear_keyboard(void);

#if defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
/* XDATA pointer in DPTR, little-endian word returned in DPTR. R0-R7
 * remain unchanged; only A/B/DPTR and accumulator parity are scratch. */
static uint16_t word(const uint8_t AK820_XDATA *p) __naked {
    p;
    __asm
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov dph,a
        mov dpl,b
        ret
    __endasm;
}
#else
static uint16_t word(const uint8_t AK820_XDATA *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}
#endif
static uint16_t checksum(void) { return ak820_crc16(candidate, 22); }
static void seal(void) { uint16_t crc = checksum(); candidate[22] = (uint8_t)crc; candidate[23] = (uint8_t)(crc >> 8); }
#ifdef __SDCC_mcs51
#    define SETTINGS_CODE __code
#else
#    define SETTINGS_CODE
#endif
/* Bytes 20..21 hold the configured Leader timeout. The last two bytes
 * are the CRC of the completed record. */
static const SETTINGS_CODE uint8_t default_record[] = {
    'Q', 'S', AK820_SETTINGS_VERSION, 17, AK820_SETTINGS_CAPABILITIES, 0,
    40, 0, 200, 0, 0, 0, 80, 0, 175, 0, 0, 1, 0, 0
};
_Static_assert(sizeof(default_record) + 4 == AK820_SETTINGS_SIZE, "settings layout");
const SETTINGS_CODE uint8_t ak820_leader_default_marker[6] = {
    'A', 'K', 'L', 1, AK820_LEADER_TIMEOUT & 255, AK820_LEADER_TIMEOUT >> 8
};
static void defaults(bool factory) {
    for (uint8_t i = 0; i < sizeof(default_record); ++i) candidate[i] = default_record[i];
    if (factory) {
        candidate[20] = ak820_leader_default_marker[4];
        candidate[21] = ak820_leader_default_marker[5];
    } else {
        candidate[17] = current[17];
        candidate[20] = current[20];
        candidate[21] = current[21];
    }
}
/* Boot and Set validate a complete staged record. Invalid input is rejected
 * before cancellation. A later storage fault leaves the old live settings in
 * effect, with input owners already cancelled. Boot checks CRC separately. */
#if defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
_Static_assert(AK820_SETTINGS_VERSION == 3 && AK820_SETTINGS_CAPABILITIES == 255, "settings header");
/* DPTR walks the header and eight little-endian pairs exactly once.
 * R7 counts pairs left including the current one. R5:R6 hold low:high.
 * SUBB propagates the low-byte borrow. Return in C. Preserve R5..R7 for SDCC. */
static __bit valid_fields(void) __naked {
    __asm
        push ar5
        push ar6
        push ar7
        mov dptr,#_candidate
        movx a,@dptr
        cjne a,#0x51,00009$
        inc dptr
        movx a,@dptr
        cjne a,#0x53,00009$
        inc dptr
        movx a,@dptr
        cjne a,#3,00009$
        inc dptr
        movx a,@dptr
        cjne a,#17,00009$
        inc dptr
        movx a,@dptr
        cjne a,#0xff,00009$
        inc dptr
        movx a,@dptr
        anl a,#0xf0
        jnz 00009$
        inc dptr
        mov r7,#8
    00001$:
        movx a,@dptr
        mov r5,a
        inc dptr
        movx a,@dptr
        mov r6,a
        inc dptr
        cjne r7,#3,00002$
        ; Bytes 16 and 17 are independent flags and language.
        anl a,#0xfe
        jnz 00009$
        mov a,r5
        jb acc.7,00009$
        sjmp 00008$
    00002$:
        cjne r7,#2,00003$
        ; One Shot up to 60000 ms.
        mov a,#0x60
        clr c
        subb a,r5
        mov a,#0xea
        sjmp 00007$
    00003$:
        cjne r7,#1,00004$
        ; Leader has a nonzero minimum.
        orl a,r5
        jz 00009$
    00004$:
        mov a,r7
        clr c
        subb a,#7
        jc 00005$
        ; Combo and tapping terms up to 10000 ms.
        mov a,#0x10
        subb a,r5
        mov a,#0x27
        sjmp 00007$
    00005$:
        ; Tap delays, Auto Shift and Leader up to 1000 ms.
        mov a,#0xe8
        clr c
        subb a,r5
        mov a,#3
    00007$:
        subb a,r6
        jc 00009$
    00008$:
        djnz r7,00001$
        setb c
        sjmp 00010$
    00009$:
        clr c
    00010$:
        pop ar7
        pop ar6
        pop ar5
        ret
    __endasm;
}
#else
static bool valid_fields(void) {
    for (uint8_t i = 0; i < 5; ++i)
        if (candidate[i] != default_record[i]) return false;
    return candidate[5] <= 0x0f && word(candidate + 6) <= 10000 &&
           word(candidate + 8) <= 10000 && word(candidate + 10) <= 1000 &&
           word(candidate + 12) <= 1000 && word(candidate + 14) <= 1000 &&
           candidate[16] <= 0x7f && candidate[17] <= 1 &&
           word(candidate + 18) <= 60000 && word(candidate + 20) != 0 &&
           word(candidate + 20) <= 1000;
}
#endif
/* Controls remain volatile when changed by a key. Explicit settings writes
 * and startup apply the saved selection, after successful validation/storage. */
static void apply_controls(uint8_t id) {
#ifdef AK820_COMPACT_AUTOSHIFT
    if (!id || id == 3) ak820_autoshift_configure(current[16]);
#endif
#ifdef CAPS_WORD_ENABLE
    if (!id || id == 22) ak820_caps_word_configure(current[17]);
#endif
    (void)id;
}
/* A settings change cancels all pending/active owners before persistence.
 * clear_keyboard's board cancellation blocks still-held physical sources.
 * Never publish candidate RAM after a storage fault. No retry or rollback. */
static void publish(void) {
    ak820_copy_bytes(current, candidate, AK820_SETTINGS_SIZE);
}
/* Vial saves the entire form. An unchanged field 3 must leave a session
 * AS_ON/OFF selection alone. An explicit reset always applies its default. */
#define CLASSIC_RESET 0x83u
static int8_t commit(uint8_t id) {
    if (!ak820_nvm_ok()) return -1;
    uint8_t i;
    for (i = 5; i < 22; ++i) if (current[i] != candidate[i]) break;
    if (i != 22) {
        seal();
        clear_keyboard();
        ak820_eeprom_update_block_xdata(candidate, (void *)AK820_SETTINGS_ADDR, sizeof(candidate));
        /* Flush the one-page record before publication even inside a Raw HID batch. */
        ak820_nvm_flush();
        if (!ak820_nvm_ok()) return -1;
        publish();
    } else if (id == 3) {
        return 0;
    }
    apply_controls(id & 0x7fu);
    return 0;
}
void ak820_settings_init(void) {
    uint8_t i;
    ak820_eeprom_read_block_xdata(candidate, (const void *)AK820_SETTINGS_ADDR, sizeof(candidate));
    if (!valid_fields() || word(candidate + 22) != checksum()) {
        /* Only blank storage may start with defaults. Any other invalid
         * record blocks writes and remains intact for diagnosis. */
        uint8_t reference = candidate[0];
        if (reference != 0 && reference != 0xFF) {
            ak820_nvm_schema_fault();
        } else {
            for (i = 1; i < sizeof(candidate); ++i) {
                if (candidate[i] != reference) {
                    ak820_nvm_schema_fault();
                    break;
                }
            }
        }
        defaults(true);
        seal();
    }
    publish();
    apply_controls(0);
}
/* Direct QSID indexing avoids two tables and a linear search per Get/Set.
 * A zero position is unavailable; all actual fields start at byte five. */
static const SETTINGS_CODE uint8_t positions[24] = {0, 0x80u | 5, 6,
#ifdef AK820_COMPACT_AUTOSHIFT
    0x80u | 16, 14,
#else
    0, 0,
#endif
    0,
#ifdef AK820_COMPACT_ONESHOT
    18,
#else
    0,
#endif
    8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 12, 0, 0, 0x80u | 17,
#ifdef AK820_COMPACT_LEADER
    20
#else
    0
#endif
};
#ifdef __SDCC_mcs51
/* Vial admits only its fixed 32-byte raw packet before reaching these calls.
 * Keep its wire offsets here so pointer/capacity argument setup disappears. */
extern __xdata uint8_t raw_buffer[32];
/* R7 is the last selector. Walk positions 1..19 and leave the rest of the
 * packet filled with FF. At most eight 16-bit standard IDs are available.
 * A nonzero high byte of the cursor always selects the empty tail. */
void ak820_settings_query_packet(void) __naked {
    __asm
        mov dptr,#(_raw_buffer+2)
        movx a,@dptr
        mov r7,a
        inc dptr
        movx a,@dptr
        mov r6,#32
        mov dptr,#_raw_buffer
        jnz 00003$
    00001$:
        cjne r7,#19,00002$
    00002$:
        jnc 00003$
        inc r7
        push dpl
        push dph
        mov dptr,#_positions
        mov a,r7
        movc a,@a+dptr
        pop dph
        pop dpl
        jz 00001$
        mov a,r7
        movx @dptr,a
        inc dptr
        clr a
        movx @dptr,a
        inc dptr
        dec r6
        dec r6
        sjmp 00001$
    00003$:
        mov a,#0xff
    00004$:
        movx @dptr,a
        inc dptr
        djnz r6,00004$
        ret
    __endasm;
}
#else
void ak820_settings_query(uint16_t greater_than, uint8_t *buffer, uint8_t size) {
    uint8_t used = 0;
    for (uint8_t i = 1; i <= 19 && used + 2 <= size; ++i) {
        if (i > greater_than && positions[i]) { buffer[used++] = i; buffer[used++] = 0; }
    }
    while (used < size) buffer[used++] = 0xff;
}
#endif
#ifdef __SDCC_mcs51
int8_t ak820_settings_access_packet(void) {
    uint8_t id = raw_buffer[2];
    if (raw_buffer[3]) return -1;
#    define prefix raw_buffer[0]
#    define reading (raw_buffer[1] == 0x0a)
#    define out (raw_buffer + 1)
#    define in (raw_buffer + 4)
#else
int ak820_settings_access(uint8_t prefix, uint16_t id, uint8_t *out, const uint8_t *in, uint8_t capacity) {
    if ((!out) == (!in)) return -1;
#    define reading (out != NULL)
#endif
    /* Stock Vial can issue Set on import without first discovering an ID.
     * Reject both cross-namespace directions before touching storage. */
    uint8_t pos;
    if (id >= sizeof(positions) || prefix != (id < 22 ? 0xfe : 0xfd)) return -1;
    pos = positions[(uint8_t)id];
    if (!pos) return -1;
    uint8_t single = pos & 0x80u;
    pos &= 0x7fu;
#ifndef __SDCC_mcs51
    if (capacity < (single ? 1 : 2)) return -1;
#endif
    if (reading) {
        ak820_copy_bytes(out, current + pos, single ? 1 : 2);
        return 0;
    }
    ak820_copy_bytes(candidate, current, AK820_SETTINGS_SIZE);
    ak820_copy_bytes(candidate + pos, in, single ? 1 : 2);
    if (!valid_fields()) return -1;
    return commit((uint8_t)id);
}
#undef reading
#ifdef __SDCC_mcs51
#    undef prefix
#    undef out
#    undef in
#endif
int8_t ak820_settings_reset(bool factory) {
    defaults(factory);
    return commit(factory ? 0 : CLASSIC_RESET);
}
uint8_t ak820_settings_grave_esc(void) { return current[5]; }
uint16_t ak820_settings_combo_term(void) { return word(current + 6); }
uint16_t ak820_settings_tapping_term(void) { return word(current + 8); }
uint16_t ak820_settings_tap_code_delay(void) { return word(current + 10); }
uint16_t ak820_settings_caps_delay(void) { return word(current + 12); }
uint16_t ak820_settings_autoshift_timeout(void) { return word(current + 14); }
uint8_t ak820_settings_autoshift_flags(void) { return current[16]; }
uint8_t ak820_settings_caps_word_language(void) { return current[17]; }
uint16_t ak820_settings_oneshot_timeout(void) { return word(current + 18); }
uint16_t ak820_settings_leader_timeout(void) { return word(current + 20); }
