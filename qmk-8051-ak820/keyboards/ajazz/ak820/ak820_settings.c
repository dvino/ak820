// SPDX-License-Identifier: GPL-2.0-or-later
#include "ak820_settings.h"
#include "ak820_mouse_defaults.h"
#include "ak820_bytes.h"
#include "ak820_crc.h"
#include "ak820_leader_timeout.h"
#ifdef AK820_COMPACT_AUTOSHIFT
void ak820_autoshift_configure(uint8_t flags);
#endif
#ifdef AK820_QMK_SETTINGS
void ak820_magic_configure(uint16_t flags);
#endif
#ifdef CAPS_WORD_ENABLE
void ak820_caps_word_configure(uint8_t ru);
#endif

/* Keep the record on one 64-byte journal page. No generic QMK Settings struct
 * or callback table is used; enabling that implementation moves Combo data. */
_Static_assert((AK820_SETTINGS_ADDR & 63u) + AK820_SETTINGS_SIZE <= 64u, "settings page crossing");
_Static_assert(AK820_SETTINGS_ADDR == 0x780u, "settings ABI address");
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
static uint16_t checksum(void) { return ak820_crc16(candidate, 50); }
static void seal(void) { uint16_t crc = checksum(); candidate[50] = (uint8_t)crc; candidate[51] = (uint8_t)(crc >> 8); }
#ifdef __SDCC_mcs51
#    define SETTINGS_CODE __code
#else
#    define SETTINGS_CODE
#endif
/* Bytes 20..21 hold Leader timeout. Bytes 50..51 hold the CRC. */
const SETTINGS_CODE uint8_t ak820_settings_default_record[] = {
    'Q', 'S', AK820_SETTINGS_VERSION, 45, AK820_SETTINGS_CAPABILITIES, 0,
    40, 0, 200, 0, 0, 0, 80, 0, 175, 0, 0, 1, 0x88, 0x13,
    0, 0, 5, 5, 0, 200, 0, 0, 0, 0, 0, 0,
    10, 0, AK820_MOUSE_CURSOR_PERIOD, 0, AK820_MOUSE_CURSOR_STEP, 0, 10, 0, 30, 0,
    10, 0, AK820_MOUSE_WHEEL_PERIOD, 0, 8, 0, 40, 0
};
_Static_assert(sizeof(ak820_settings_default_record) + 2 == AK820_SETTINGS_SIZE, "settings layout");
const SETTINGS_CODE uint8_t ak820_leader_default_marker[6] = {
    'A', 'K', 'L', 1, AK820_LEADER_TIMEOUT & 255, AK820_LEADER_TIMEOUT >> 8
};
static void defaults(bool factory) {
    for (uint8_t i = 0; i < sizeof(ak820_settings_default_record); ++i) candidate[i] = ak820_settings_default_record[i];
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
static bool valid_fields(void) {
    uint8_t i;
    for (i = 0; i < 5; ++i)
        if (candidate[i] != ak820_settings_default_record[i]) return false;
    if (candidate[5] > 15 || candidate[16] > 127 || candidate[17] > 1 ||
        candidate[22] > 50 || candidate[23] > 100 || candidate[24] > 15 ||
        candidate[31] || !word(candidate + 20)) return false;
    /* The three runs of little-endian words cover the same numeric
     * limits at startup and after a Set. 24 and 31 are flag bytes. */
    static const SETTINGS_CODE uint16_t limits[] = {
        10000, 10000, 1000, 1000, 1000, 60000, 1000,
        10000, 10000, 1023,
        10000, 10000, 1000, 1000, 1000, 10000, 10000, 1000, 1000,
    };
    uint8_t pos = 6;
    for (i = 0; i < sizeof(limits) / sizeof(*limits); ++i) {
        if (word(candidate + pos) > limits[i]) return false;
        pos += 2;
        if (pos == 16) pos = 18;
        if (pos == 22) pos = 25;
        if (pos == 31) pos = 32;
    }
    return true;
}
/* Controls remain volatile when changed by a key. Explicit settings writes
 * and startup apply the saved selection, after successful validation/storage. */
static uint16_t live_tapping, live_auto;
void ak820_settings_adjust_term(uint8_t key) {
    /* Session controls only. Never copy a changed value into the saved
     * record or its CRC when Vial saves an unrelated field. */
    bool tapping = key >= 0x70;
    uint16_t term = tapping ? live_tapping : live_auto;
    uint16_t limit = tapping ? 10000 : 1000;
    if (key & 1) term = term > limit - 5 ? limit : term + 5;
    else term = term < 5 ? 0 : term - 5;
    if (tapping) live_tapping = term;
    else live_auto = term;
}
static void apply_controls(uint8_t id) {
    if (!id || id == 7 || id == 0x83) live_tapping = word(current + 8);
    if (!id || id == 4 || id == 0x83) live_auto = word(current + 14);
#ifdef AK820_COMPACT_AUTOSHIFT
    if (!id || id == 3 || id == 0x83) ak820_autoshift_configure(current[16]);
#endif
#ifdef CAPS_WORD_ENABLE
    if (!id || id == 0x56) ak820_caps_word_configure(current[17]);
#endif
#ifdef AK820_QMK_SETTINGS
    if (!id || id == 21 || id == 0x83) ak820_magic_configure(word(current + 29));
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
    for (i = 5; i < 50; ++i) if (current[i] != candidate[i]) break;
    if (i != 50) {
        seal();
        clear_keyboard();
        ak820_eeprom_update_block_xdata(candidate, (void *)AK820_SETTINGS_ADDR, sizeof(candidate));
        /* Flush the one-page record before publication even inside a Raw HID batch. */
        ak820_nvm_flush();
        if (!ak820_nvm_ok()) return -1;
        publish();
    } else if (id == 3 || id == 4 || id == 7 || id == 21) {
        return 0;
    }
    apply_controls(id);
    return 0;
}
void ak820_settings_init(void) {
    uint8_t i;
    ak820_eeprom_read_block_xdata(candidate, (const void *)AK820_SETTINGS_ADDR, sizeof(candidate));
    if (!valid_fields() || word(candidate + 50) != checksum()) {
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
static const SETTINGS_CODE uint8_t positions[28] = {0, 0x80u | 5, 6,
#ifdef AK820_COMPACT_AUTOSHIFT
    0x80u | 16, 14,
#else
    0, 0,
#endif
#ifdef AK820_COMPACT_ONESHOT
    0x80u | 22, 18,
#else
    0, 0,
#endif
    8, 0,
#if defined(MOUSEKEY_ENABLE) || defined(AK820_COMPACT_MOUSEKEY)
    32, 34, 36, 38, 40, 42, 44, 46, 48,
#else
    0, 0, 0, 0, 0, 0, 0, 0, 0,
#endif
    10, 12, 0x80u | 23, 29, 0x80u | 24, 0x80u | 24,
    0x80u | 24, 25, 0x80u | 24, 27
};
#ifdef __SDCC_mcs51
/* Vial admits only its fixed 32-byte raw packet before reaching these calls.
 * Keep its wire offsets here so pointer/capacity argument setup disappears. */
extern __xdata uint8_t raw_buffer[32];
/* R7 is the last selector. Walk positions 1..27 and leave the rest of the
 * packet filled with FF. Stop after sixteen IDs so discovery can paginate.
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
        cjne r7,#27,00002$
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
        mov a,r6
        jz 00005$
        sjmp 00001$
    00005$:
        ret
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
    for (uint8_t i = 1; i <= 27 && used + 2 <= size; ++i) {
        if (i > greater_than && positions[i]) { buffer[used++] = i; buffer[used++] = 0; }
    }
    while (used < size) buffer[used++] = 0xff;
}
#endif
#ifdef __SDCC_mcs51
/* Raw HID has already accepted the 32-byte packet. Keep the table in
 * CODE and decode the two namespaces before using any offset. R7 is the
 * commit selector (bit 6 means private), R6 the position plus width,
 * R5 a one-bit mask or zero, R4:R2 the wire value and R3 the operation.
 * This leaf follows the normal SDCC caller-saves ABI. Returns zero on a
 * completed read, FF for invalid input, or the selector to validate. */
_Static_assert(sizeof(positions) == 28 && AK820_SETTINGS_SIZE == 52, "QSID table ABI");
#ifdef AK820_CLASSIC_INPUT
extern int8_t ak820_header_setting(void);
#endif
static uint8_t access_field(void) __naked {
    __asm
        mov dptr,#_raw_buffer
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov r3,a
        inc dptr
        movx a,@dptr
        mov r7,a
        inc dptr
        movx a,@dptr
        jnz 00009$
        mov r5,#0
        mov a,b
        cjne a,#0xfd,00002$
#ifdef AK820_CLASSIC_INPUT
        mov a,r7
        anl a,#0xfe
        cjne a,#24,00029$
        ljmp _ak820_header_setting
    00029$:
#endif
        cjne r7,#22,00001$
        mov r7,#0x56
        mov r6,#0x91
        sjmp 00007$
    00001$:
#ifdef AK820_COMPACT_LEADER
        cjne r7,#23,00009$
        mov r7,#0x57
        mov r6,#20
        sjmp 00007$
#else
        sjmp 00009$
#endif
    00002$:
        cjne a,#0xfe,00009$
        cjne r7,#28,00003$
    00003$:
        jnc 00009$
        mov dptr,#_positions
        mov a,r7
        movc a,@a+dptr
        jz 00009$
        mov r6,a
        cjne a,#0x98,00007$
        ; One bit per switch at IDs 22, 23, 24 and 26.
        mov r5,#8
        cjne r7,#26,00004$
        sjmp 00007$
    00004$:
        mov a,r7
        add a,#-22
        mov r5,a
        mov a,#1
        cjne r5,#0,00005$
        sjmp 00006$
    00005$:
        rl a
        djnz r5,00005$
    00006$:
        mov r5,a
    00007$:
        mov a,r6
        anl a,#0x7f
        cjne r3,#0x0a,00014$
        add a,#_current
        mov dpl,a
        clr a
        addc a,#(_current >> 8)
        mov dph,a
        movx a,@dptr
        mov r2,a
        inc dptr
        movx a,@dptr
        mov r4,a
        mov a,r5
        jz 00010$
        anl a,r2
        jz 00008$
        mov a,#1
    00008$:
        mov r2,a
        sjmp 00010$
    00009$:
        mov dpl,#0xff
        ret
    00010$:
        mov dptr,#(_raw_buffer + 1)
        mov a,r2
        movx @dptr,a
        mov a,r6
        jb acc.7,00011$
        inc dptr
        mov a,r4
        movx @dptr,a
        cjne r7,#21,00011$
        inc dptr
        clr a
        movx @dptr,a
        inc dptr
        movx @dptr,a
    00011$:
        mov dpl,#0
        ret
    00014$:
        cjne r3,#0x0b,00009$
        mov dptr,#(_raw_buffer + 4)
        movx a,@dptr
        mov r2,a
        inc dptr
        movx a,@dptr
        mov r4,a
        cjne r7,#21,00015$
        inc dptr
        movx a,@dptr
        jnz 00009$
        inc dptr
        movx a,@dptr
        jnz 00009$
    00015$:
        mov a,r6
        anl a,#0x7f
        add a,#_candidate
        mov dpl,a
        clr a
        addc a,#(_candidate >> 8)
        mov dph,a
        mov a,r5
        jz 00018$
        cjne r2,#2,00016$
    00016$:
        jnc 00009$
        movx a,@dptr
        mov b,a
        mov a,r5
        cpl a
        anl a,b
        cjne r2,#1,00017$
        orl a,r5
    00017$:
        mov r2,a
    00018$:
        mov a,r2
        movx @dptr,a
        mov a,r6
        jb acc.7,00019$
        inc dptr
        mov a,r4
        movx @dptr,a
    00019$:
        mov dpl,r7
        ret
    __endasm;
}
int8_t ak820_settings_access_packet(void) {
    if (raw_buffer[1] == 0x0b) ak820_copy_bytes(candidate, current, AK820_SETTINGS_SIZE);
    uint8_t id = access_field();
    if (!id) return 0;
    if (id == 0xff || !valid_fields()) return -1;
    return commit(id);
}
#else
int ak820_settings_access(uint8_t prefix, uint16_t id, uint8_t *out, const uint8_t *in, uint8_t capacity) {
    if ((!out) == (!in)) return -1;
#    define reading (out != NULL)
    uint8_t pos, single, mask = 0;
    if (prefix == 0xfd) {
        if (id == 22) pos = 0x80u | 17;
#ifdef AK820_COMPACT_LEADER
        else if (id == 23) pos = 20;
#endif
        else return -1;
    } else {
        if (prefix != 0xfe || id >= sizeof(positions)) return -1;
        pos = positions[(uint8_t)id];
        if (!pos) return -1;
        if (id == 22 || id == 23 || id == 24 || id == 26)
            mask = (uint8_t)(1u << (id == 26 ? 3 : id - 22));
    }
    single = pos & 0x80u;
    pos &= 0x7fu;
    if (capacity < (id == 21 && prefix == 0xfe ? 4 : single ? 1 : 2)) return -1;
    if (reading) {
        if (mask) out[0] = !!(current[pos] & mask);
        else ak820_copy_bytes(out, current + pos, single ? 1 : 2);
        if (prefix == 0xfe && id == 21) out[2] = out[3] = 0;
        return 0;
    }
    if (mask && in[0] > 1) return -1;
    if (prefix == 0xfe && id == 21 && (in[2] || in[3])) return -1;
    ak820_copy_bytes(candidate, current, AK820_SETTINGS_SIZE);
    if (mask) candidate[pos] = (candidate[pos] & ~mask) | (in[0] ? mask : 0);
    else ak820_copy_bytes(candidate + pos, in, single ? 1 : 2);
    if (!valid_fields()) return -1;
    return commit((uint8_t)id | (prefix == 0xfd ? 0x40 : 0));
}
#undef reading
#endif
int8_t ak820_settings_reset(bool factory) {
    defaults(factory);
    return commit(factory ? 0 : CLASSIC_RESET);
}
uint8_t ak820_settings_grave_esc(void) { return current[5]; }
uint16_t ak820_settings_combo_term(void) { return word(current + 6); }
uint16_t ak820_settings_tapping_term(void) { return live_tapping; }
uint16_t ak820_settings_tap_code_delay(void) { return word(current + 10); }
uint16_t ak820_settings_caps_delay(void) { return word(current + 12); }
uint16_t ak820_settings_autoshift_timeout(void) { return live_auto; }
uint8_t ak820_settings_autoshift_flags(void) { return current[16]; }
uint8_t ak820_settings_caps_word_language(void) { return current[17]; }
uint16_t ak820_settings_oneshot_timeout(void) { return word(current + 18); }
uint16_t ak820_settings_leader_timeout(void) { return word(current + 20); }

uint8_t ak820_settings_tapping_flags(void) { return current[24]; }
uint8_t ak820_settings_oneshot_toggle(void) { return current[22]; }
uint8_t ak820_settings_tapping_toggle(void) { return current[23]; }
uint16_t ak820_settings_quick_tap_term(void) { return word(current + 25); }
uint16_t ak820_settings_flow_tap_term(void) { return word(current + 27); }
uint16_t ak820_settings_magic(void) { return word(current + 29); }
#ifdef __SDCC_mcs51
/* Indexed little-endian word. The motion routine keeps the current
 * axis mask in R5..R7 across this call. */
uint16_t ak820_settings_mouse(uint8_t index) __naked {
    index;
    __asm
        mov a,dpl
        cjne a,#9,00001$
    00001$:
        jnc 00002$
        add a,acc
        add a,#(_current + 32)
        mov dpl,a
        clr a
        addc a,#((_current + 32) >> 8)
        mov dph,a
        ljmp _word
    00002$:
        mov dptr,#0
        ret
    __endasm;
}
#else
uint16_t ak820_settings_mouse(uint8_t index) { return index < 9 ? word(current + 32 + 2 * index) : 0; }
#endif
