// SPDX-License-Identifier: GPL-2.0-or-later
#include "ak820_predicate.h"
#include "quantum.h"
#include "ak820_combo.h"
#if defined(AK820_COMBO_AUTOSHIFT) && (!defined(AK820_COMPACT_COMBO) || !defined(AK820_COMPACT_AUTOSHIFT) || !defined(AK820_COMPACT_TAPPING))
#    error "AK820_COMBO_AUTOSHIFT requires compact Combo, Auto Shift and tapping"
#endif
#ifdef AK820_COMPACT_AUTOSHIFT
#    include "ak820_autoshift.h"
#endif
#ifdef AK820_QMK_SETTINGS
#    include "ak820_settings.h"
#    define AK820_COMBO_TERM ak820_settings_combo_term()
#else
#    define AK820_COMBO_TERM 40
#endif
#include "dynamic_keymap.h"
#include <stddef.h>

#define NONE 255
/* Matrix keys can also contribute system, media and Mouse Keys usages.
 * No generated record re-enters this engine. */
#define COMBO_INPUT(code) (((code) >= KC_A && (code) <= KC_LAUNCHPAD) || ((code) >= 0xcd && (code) <= 0xdf))
/* Validator inputs are bytes; event keycodes must use the full-width check. */
#define COMBO_INPUT_BYTE(code) ((uint8_t)((code) - KC_A) <= (KC_LAUNCHPAD - KC_A) || (uint8_t)((code) - 0xcd) < 19)
/* Each valid slot owns one bit. The current mask is the intersection of
 * slots containing all buffered inputs. A shorter complete match is kept
 * until its last longer alternative fails, expires or completes. */
#ifdef __SDCC_mcs51
#    include "ak820_nvm.h"
#    define slots ((const __code vial_combo_entry_t *)(AK820_NVM_BASE + 0x658))
static __data uint8_t held;
#else
static vial_combo_entry_t slots[VIAL_COMBO_ENTRIES];
static uint8_t held;
#endif
static union {
    keyrecord_t press[4];
    vial_combo_entry_t row;
} work;
#define saved work.press[0]
static uint8_t owners[4], valid, possible, prefix, replay_end;
static uint16_t winner;
static ak820_flag_t active, cancelled, enabled = true;
#ifdef AK820_COMBO_AUTOSHIFT
static ak820_flag_t combo_shift_owner;
#endif
_Static_assert(VIAL_COMBO_ENTRIES == 8 && sizeof(vial_combo_entry_t) == 10 &&
               offsetof(vial_combo_entry_t, output) == 8, "Combo masks and wire layout");

/* Combo and Tap Dance both send their outputs through process_record().
 * Admit only actions handled in that path, without new physical tap state,
 * device management or NKRO report switches. M0..M15 use the existing
 * guarded macro interpreter. Its primitive events bypass chord admission. */
#ifdef __SDCC_mcs51
_Static_assert(KC_MEH == 0x0700 && KC_HYPR == 0x0f00 && QK_KEY_OVERRIDE_TOGGLE == 0x7c5d &&
               QK_KEY_OVERRIDE_OFF == 0x7c5f, "generated modifier and override actions");
_Static_assert(QK_MACRO == 0x7700 && KC_SYSTEM_POWER == 165 && QK_MAGIC_SWAP_CONTROL_CAPS_LOCK == 0x7000 &&
               QK_MAGIC_NKRO_ON == 0x7011 && QK_MAGIC_TOGGLE_NKRO == 0x7013 && QK_MAGIC_TOGGLE_CTL_GUI == 0x701d,
               "generated system, Magic and macro actions");
_Static_assert(KC_A == 4 && KC_EXSEL == 164 && KC_LEFT_CTRL == 224 && KC_RIGHT_GUI == 231 &&
               KC_MS_UP == 205 && KC_MS_ACCEL2 == 223 && KC_AUDIO_MUTE == 168 && KC_LAUNCHPAD == 194 && QK_CAPS_WORD_TOGGLE == 0x7c73,
               "generated keyboard action ranges");
_Static_assert(MAX_LAYER == 6 && QK_LAYER_MOD == 0x5000 && QK_TO == 0x5200 &&
               QK_MOMENTARY == 0x5220 && QK_DEF_LAYER == 0x5240 && QK_TOGGLE_LAYER == 0x5260,
               "generated layer action ranges");
_Static_assert(RGB_TOG == 0x7820 && RGB_MODE_RAINBOW == 0x782d && QK_REPEAT_KEY == 0x7c79 &&
               QK_ALT_REPEAT_KEY == 0x7c7a && QK_AUTO_SHIFT_DOWN == 0x7c10 && QK_AUTO_SHIFT_TOGGLE == 0x7c15 &&
               DM_REC1 == 0x7c53 && DM_PLY2 == 0x7c57 && DT_PRNT == 0x7c70 && DT_DOWN == 0x7c72,
               "generated RGB, timing, recording and repeat controls");
/* DPTR holds a keycode. Only A and carry change. */
ak820_predicate_t ak820_output_valid(uint16_t code) __naked {
    code;
    __asm
        mov a,dph
        add a,#-32
        jc 00002$
        mov a,dpl
        jz 00011$
        add a,#-4
        add a,#-161
        jnc 00008$
        add a,#-30
        jnc 00007$
        add a,#-10
        add a,#-19
        jnc 00007$
        add a,#-8
        jnc 00008$
        sjmp 00009$
    00011$:
        mov a,dph
        jz 00008$
        anl a,#15
        jnz 00008$
        sjmp 00009$
    00007$:
        mov a,dph
        cjne a,#16,00008$
    00009$:
        clr c
        ret
    00008$:
        setb c
        ret
    00002$:
        mov a,dph
        cjne a,#0x50,00003$
        mov a,dpl
        subb a,#192
        ret
    00003$:
        cjne a,#0x52,00004$
        mov a,dpl
        jb acc.7,00009$
        anl a,#31
        subb a,#6
        ret
    00004$:
        cjne a,#0x77,00005$
        mov a,dpl
        subb a,#16
        ret
    00005$:
        cjne a,#0x70,00006$
        mov a,dpl
        subb a,#17
        jc 00008$
        add a,#-3
        add a,#-10
        jnc 00008$
        sjmp 00009$
    00006$:
        cjne a,#0x78,00012$
        mov a,dpl
        add a,#-32
        add a,#-14
        jnc 00008$
        sjmp 00009$
    00012$:
        cjne a,#0x7c,00009$
        mov a,dpl
        add a,#-0x10
        add a,#-6
        jnc 00008$
        add a,#-0x3d
        add a,#-5
        jnc 00008$
        add a,#-2
        add a,#-6
        jnc 00008$
        add a,#-0x10
        add a,#-4
        jnc 00008$
        add a,#-5
        add a,#-3
        jnc 00008$
        clr c
        ret
    __endasm;
}

/* DPTR traverses one <5H> row. R1..R3 retain the last three input
 * bytes, including holes. A zero is never compared as a duplicate.
 * Return with the caller's bank-zero registers intact on every path. */
ak820_combo_result_t ak820_combo_valid(const vial_combo_entry_t AK820_STATE_MEM *entry) __naked {
    entry;
    __asm
        push ar0
        push ar1
        push ar2
        push ar3
        mov r0,#4
        clr a
        mov r1,a
        mov r2,a
        mov r3,a
    00001$:
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        jnz 00005$
        inc dptr
        mov a,b
        jz 00004$
        add a,#-4
        add a,#-191
        jnc 00007$
        add a,#-10
        add a,#-19
        jc 00005$
    00007$:
        mov a,b
        xrl a,r1
        jz 00005$
        mov a,b
        xrl a,r2
        jz 00005$
        mov a,b
        xrl a,r3
        jz 00005$
    00004$:
        mov ar1,r2
        mov ar2,r3
        mov r3,b
        djnz r0,00001$
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov dph,a
        mov dpl,b
        lcall _ak820_output_valid
        sjmp 00006$
    00005$:
        clr c
    00006$:
        pop ar3
        pop ar2
        pop ar1
        pop ar0
        ret
    __endasm;
}
#else
ak820_predicate_t ak820_output_valid(uint16_t code) {
    uint8_t lo = code;
    if (!code || (code >= 0x7820 && code <= 0x782d) || (code >= 0x7c10 && code <= 0x7c15) ||
        (code >= 0x7c53 && code <= 0x7c57) || (code >= 0x7c70 && code <= 0x7c73) ||
        (code >= 0x7c79 && code <= 0x7c7b)) return true;
    if (code < 0x2000 && ((lo >= 0xa5 && lo <= 0xc2) || (lo >= 0xcd && lo <= 0xdf)))
        return (code >> 8) != 16;
    if ((code >= 0x7700 && code < 0x7710) || (code >= 0x7000 && code < 0x7011) ||
        (code >= 0x7014 && code < 0x701e)) return true;
    if (code >= 0x7c5a && code <= 0x7c5f) return true;
    if (code < 0x2000) return (!lo && (code & 0x0f00)) || (lo >= 4 && lo <= 164) || (lo >= 224 && lo <= 231);
    if (code >= 0x5000 && code < 0x50c0) return true;
    return code >= 0x5200 && code < 0x5280 && (lo & 31) < 6;
}

ak820_combo_result_t ak820_combo_valid(const vial_combo_entry_t AK820_STATE_MEM *entry) {
    /* Vial edits individual fields. Preserve empty inputs and an unset
     * output, but never start a chord with fewer than two distinct inputs. */
    const uint8_t AK820_STATE_MEM *bytes = (const uint8_t AK820_STATE_MEM *)entry;
    for (uint8_t i = 0; i != 8; i += 2) {
        uint8_t v = bytes[i];
        if (bytes[i + 1]) return false;
        if (!v) continue;
        if (!COMBO_INPUT_BYTE(v)) return false;
        for (uint8_t j = 0; j < i; j += 2) if (bytes[j] == v) return false;
    }
    return ak820_output_valid(entry->output);
}
#endif

void ak820_combo_cancel(void) {
    held = prefix = 0;
    active = false;
#ifdef AK820_COMBO_AUTOSHIFT
    combo_shift_owner = false;
#endif
    cancelled = true;
}
void ak820_combo_reload(void) {
    /* Only startup and a successful Set after clear_keyboard use the
     * scratch row. A failed write cannot admit any more CODE lookups. */
    valid = 0;
    for (uint8_t i = 0, bit = 1; i < VIAL_COMBO_ENTRIES; ++i, bit <<= 1) {
        if (dynamic_keymap_get_combo(i, &work.row) || !work.row.output) continue;
#ifndef __SDCC_mcs51
        slots[i] = work.row;
#endif
        valid |= bit;
    }
}
#ifndef __SDCC_mcs51
static ak820_predicate_t match(uint8_t key) {
    uint8_t bit = 128, mask = held ? possible : valid;
    possible = 0;
    for (uint8_t i = 8; i; bit >>= 1) {
        --i;
        if (!(mask & bit)) continue;
        uint8_t size = 0;
        bool hit = false;
        for (uint8_t j = 0; j < 4; ++j) {
            uint8_t candidate = slots[i].input[j];
            if (candidate == key) hit = true;
            if (candidate) ++size;
        }
        if (!hit || size < 2) continue;
        if (size > held + 1) possible |= bit;
        else {
            prefix = size;
            winner = slots[i].output;
        }
    }
    return possible || prefix == held + 1;
}
#else
/* A slot never straddles a journal page. Its inputs and output therefore
 * come from the same committed record as the validation pass. R2 is the
 * key, R3 the slot bit, R4 the input mask, R5 the longer matches, R6 the
 * number of keys needed now and R7 the non-empty inputs in this row. */
_Static_assert(AK820_NVM_BASE + 0x658 == 0xdd58, "Combo table CODE address");
static ak820_predicate_t match(uint8_t key) __naked {
    key;
    __asm
        ; SDCC may keep the physical source and keycode live over this
        ; local naked call. All bank-zero registers survive both returns.
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        push ar5
        push ar6
        push ar7
        mov r2,dpl
        mov r3,#0x80
        mov r5,#0
        mov a,_held
        mov r6,a
        inc r6
        mov dptr,#_valid
        jz 00001$
        mov dptr,#_possible
    00001$:
        movx a,@dptr
        mov r4,a
        mov dptr,#0xdd9e
    00002$:
        mov a,r3
        anl a,r4
        jz 00007$
        mov r0,#4
        mov r1,#0
        mov r7,#0
    00003$:
        clr a
        movc a,@a+dptr
        jz 00004$
        inc r7
        xrl a,r2
        jnz 00004$
        inc r1
    00004$:
        inc dptr
        inc dptr
        djnz r0,00003$
        mov a,r1
        jz 00006$
        mov a,r7
        cjne a,#1,00005$
        sjmp 00006$
    00005$:
        xrl a,r6
        jnz 00008$
        ; Reverse traversal lets the lowest matching slot win a tie.
        clr a
        movc a,@a+dptr
        mov r0,a
        mov a,#1
        movc a,@a+dptr
        mov r1,a
        push dpl
        mov dptr,#_winner
        mov a,r0
        movx @dptr,a
        inc dptr
        mov a,r1
        movx @dptr,a
        mov dptr,#_prefix
        mov a,r6
        movx @dptr,a
        mov dph,#0xdd
        pop dpl
        sjmp 00006$
    00008$:
        mov a,r5
        orl a,r3
        mov r5,a
    00006$:
        mov a,dpl
        add a,#-8
        mov dpl,a
    00007$:
        mov a,dpl
        add a,#-10
        mov dpl,a
        mov a,r3
        clr c
        rrc a
        mov r3,a
        jnz 00002$
        mov dptr,#_possible
        mov a,r5
        movx @dptr,a
        jnz 00009$
        mov dptr,#_prefix
        movx a,@dptr
        xrl a,r6
        jnz 00010$
    00009$:
        setb c
        sjmp 00011$
    00010$:
        clr c
    00011$:
        pop ar7
        pop ar6
        pop ar5
        pop ar4
        pop ar3
        pop ar2
        pop ar1
        pop ar0
        ret
    __endasm;
}
#endif
static ak820_predicate_t settle(void) {
    /* Only the physical dispatcher buffers members. Generated outputs
     * bypass it. During synchronous replay prefix becomes the cursor.
     * Keep it and the cancellation flag out of nested report call frames. */
    cancelled = false;
    replay_end = held;
    held = prefix;
    if (held) {
        active = true;
        saved.keycode = winner;
#ifdef AK820_COMBO_AUTOSHIFT
        combo_shift_owner = saved.keycode < 0x100 && !ak820_autoshift_process(&saved) && !cancelled;
        if (!combo_shift_owner && !cancelled)
#endif
            process_record(&saved);
    }
    /* A callback may cancel every owner. Never replay a stale suffix. */
    while (!cancelled && prefix < replay_end) {
        process_record(&work.press[prefix]);
        ++prefix;
    }
    prefix = 0;
    return !cancelled;
}
ak820_predicate_t ak820_combo_tick(uint16_t now) {
    if (held && !active && (uint16_t)(now - saved.event.time) >= AK820_COMBO_TERM) return settle();
    return true;
}

#ifdef AK820_COMBO_AUTOSHIFT
bool ak820_combo_autoshift_end(void) {
    if (!combo_shift_owner) return false;
    combo_shift_owner = false;
    saved.event.pressed = false;
    return true;
}
#endif
static ak820_predicate_t release(const keyevent_t AK820_STATE_MEM *event, uint8_t id) {
#ifndef AK820_COMBO_AUTOSHIFT
    (void)event;
#endif
    for (uint8_t i = 0; i < held; ++i) {
        if (owners[i] != id) continue;
#ifdef AK820_COMBO_AUTOSHIFT
        if (!combo_shift_owner && !ak820_autoshift_before(event)) return false;
        if (!active) return false;
#endif
        owners[i] = owners[--held];
        if (!held) {
            active = false;
            if (saved.event.pressed) {
                saved.event.pressed = false;
#ifdef AK820_COMBO_AUTOSHIFT
                if (combo_shift_owner) {
                    saved.event.time = event->time;
                    ak820_autoshift_before(&saved.event);
                    combo_shift_owner = false;
                } else
#endif
                    process_record(&saved);
            }
        }
        return false;
    }
    return true;
}
#ifdef AK820_COMBO_AUTOSHIFT
ak820_predicate_t ak820_combo_before(const keyevent_t AK820_STATE_MEM *event) {
    if (!held || IS_NOEVENT(*event) || event->pressed ||
        event->key.row >= MATRIX_ROWS || event->key.col >= MATRIX_COLS) return true;
    if (!active && !settle()) return false;
    if (!active) return true;
    return release(event, event->key.row * MATRIX_COLS + event->key.col);
}
#endif
ak820_combo_result_t ak820_combo_process(keyrecord_t AK820_STATE_MEM *record) {
    if (IS_NOEVENT(record->event)) return true;
    if (record->event.key.row >= MATRIX_ROWS || record->event.key.col >= MATRIX_COLS)
        return !held || active || settle();
    uint16_t code = record->keycode;
    if (code >= QK_COMBO_ON && code <= QK_COMBO_TOGGLE) {
        if (record->event.pressed) {
            bool next = code == QK_COMBO_ON || (code == QK_COMBO_TOGGLE && !enabled);
            if (next != enabled) {
                if (held && !active && !settle()) return false;
                enabled = next;
                clear_keyboard();
            }
        }
        return false;
    }
    if (!enabled || !valid) return true;
#ifndef AK820_COMBO_AUTOSHIFT
    if (!record->event.pressed) {
        if (held && !active && !settle()) return false;
        return !active || release(&record->event, record->event.key.row * MATRIX_COLS + record->event.key.col);
    }
#endif
    if (active) return true;
    if (!record->event.pressed || !COMBO_INPUT(code)) return !held || settle();
#ifdef __SDCC_mcs51
    if (!ak820_nvm_ok()) return !held || settle();
#endif
    if (held) {
        for (uint8_t i = 0; i < held; ++i)
            if ((uint8_t)work.press[i].keycode == (uint8_t)code) goto unmatched;
        if (match(code)) goto accept;
unmatched:
        if (!settle()) return false;
        if (active) return true;
    }
    if (!match(record->keycode)) return true;
accept:
#ifdef AK820_COMPACT_AUTOSHIFT
    ak820_autoshift_forget();
#endif
    owners[held] = record->event.key.row * MATRIX_COLS + record->event.key.col;
    AK820_COPY_RECORD(work.press[held], record);
    ++held;
    if (!possible) settle();
    return false;
}
