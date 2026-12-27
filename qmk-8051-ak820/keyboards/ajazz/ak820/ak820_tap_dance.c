// SPDX-License-Identifier: GPL-2.0-or-later
#include <stddef.h>
#include "quantum.h"
#include "ak820_tap_dance.h"
#include "ak820_combo.h"
#include "ak820_tapping.h"
#include "dynamic_keymap.h"

#define TD_NONE 255
#define TD_DOWN 4
#define TD_DONE 8
#define TD_MATRIX (MATRIX_ROWS * MATRIX_COLS)
#define TD_SOURCES (TD_MATRIX + 2)
#if defined(__SDCC_mcs51) && defined(AK820_CLASSIC_INPUT)
#    define td_source(key) ak820_tapping_source_ptr(&(key))
#else
static uint8_t td_source(keypos_t key) {
    if (key.row < MATRIX_ROWS && key.col < MATRIX_COLS) return key.row * MATRIX_COLS + key.col;
    if (!key.col && (key.row == 253 || key.row == 252)) return TD_MATRIX + 253 - key.row;
    return TD_NONE;
}
#endif
_Static_assert(VIAL_TAP_DANCE_ENTRIES == 8, "compact Tap Dance slot count");
_Static_assert(TD_SOURCES < TD_NONE, "Tap Dance source width");
/* One pending snapshot; resolved holds need only source and output. */
struct td_slot { uint16_t output; uint8_t source, state; };
static struct td_slot td_slots[VIAL_TAP_DANCE_ENTRIES];
static struct td_slot AK820_STATE_MEM *td_wait, *td_work;
_Static_assert(offsetof(vial_tap_dance_entry_t, on_tap) == 0 &&
               offsetof(vial_tap_dance_entry_t, on_hold) == 2 &&
               offsetof(vial_tap_dance_entry_t, on_double_tap) == 4 &&
               offsetof(vial_tap_dance_entry_t, on_tap_hold) == 6 &&
               offsetof(vial_tap_dance_entry_t, custom_tapping_term) == 8 &&
               sizeof(vial_tap_dance_entry_t) == 10, "Tap Dance field layout");
/* Access the common uint16_t representations through the union array. */
static union { vial_tap_dance_entry_t entry; uint16_t values[5]; } td_store;
#define td_entry td_store.entry
static uint16_t td_time;
/* Only the eight accepted slots need a mapping. A rejected press
 * transfers to tapping's existing block-until-release state. */
static uint8_t td_map_get(uint8_t id) {
    return ak820_source_state[id] >> 5;
}
static void td_map_set(uint8_t id, uint8_t slot) {
    ak820_source_state[id] = (ak820_source_state[id] & AK820_SOURCE_FLAGS) | (slot << 5);
}
static keyrecord_t td_record;
/* Number of waiting and resolved slots. Zero bypasses idle scanning. */
#ifdef __SDCC_mcs51
static __data uint8_t td_count, td_step;
#else
static uint8_t td_count, td_step;
#endif
static bool ak820_td_invoking;

ak820_predicate_t ak820_tap_dance_valid(const vial_tap_dance_entry_t AK820_STATE_MEM *entry) {
    if (entry->custom_tapping_term > 32767) return false;
    return ak820_output_valid(entry->on_tap) && ak820_output_valid(entry->on_hold) &&
           ak820_output_valid(entry->on_double_tap) && ak820_output_valid(entry->on_tap_hold);
}
/* process_record re-enters Quantum record processors, bypassing admission.
 * td_work/td_record are private to this engine; shared clear can cancel state. */
static void td_prepare(void) {
    uint8_t id = td_work->source;
    if (id >= TD_MATRIX) {
        td_record.event.key.row = KEYLOC_ENCODER_CW - (id - TD_MATRIX);
        td_record.event.key.col = 0;
        td_record.event.type = ENCODER_CW_EVENT + (id - TD_MATRIX);
    } else {
        td_record.event.key.row = id / MATRIX_COLS;
        td_record.event.key.col = id % MATRIX_COLS;
        td_record.event.type = KEY_EVENT;
    }
    td_record.event.time = td_time;
    td_record.tap.count = 1;
}
/* 0 timeout, 1 interrupted, 2 third press, 3 later press. */
#ifdef __SDCC_mcs51
/* Read the waiting slot once, choose the final output and count the HID
 * edges still due. R1:R0 hold the slot and R3 the reason, then edge count.
 * Keep all bank registers intact. No record is dispatched from assembly. */
_Static_assert(offsetof(struct td_slot, output) == 0 && offsetof(struct td_slot, state) == 3 &&
               TD_DOWN == 4 && TD_DONE == 8, "Tap Dance slot layout");
static ak820_predicate_t td_resolve(uint8_t reason) __naked {
    (void)reason;
    __asm
        push ar0
        push ar1
        push ar2
        push ar3
        mov r3,dpl
        mov dptr,#_td_wait
        movx a,@dptr
        mov r0,a
        inc dptr
        movx a,@dptr
        mov r1,a
        orl a,r0
        jnz 00951$
        ljmp 00959$
    00951$:
        mov dptr,#_td_work
        mov a,r0
        movx @dptr,a
        inc dptr
        mov a,r1
        movx @dptr,a
        mov dpl,r0
        mov dph,r1
        inc dptr
        inc dptr
        inc dptr
        mov a,r3
        jnb acc.1,00952$
        mov a,#7
        movx @dptr,a
        cjne r3,#2,00953$
        mov r3,#6
        sjmp 00958$
    00953$:
        mov r3,#2
        sjmp 00958$
    00952$:
        movx a,@dptr
        mov r2,a
        orl a,#8
        movx @dptr,a
        mov dptr,#_td_wait
        clr a
        movx @dptr,a
        inc dptr
        movx @dptr,a
        mov a,r2
        anl a,#3
        cjne a,#3,00954$
        mov dpl,r0
        mov dph,r1
        inc dptr
        inc dptr
        inc dptr
        clr a
        movx @dptr,a
        dec _td_count
        sjmp 00959$
    00954$:
        mov a,r3
        mov r3,#2
        jz 00955$
        mov a,r2
        jnb acc.1,00956$
        mov r3,#4
        sjmp 00956$
    00955$:
        mov a,r2
        jnb acc.1,00960$
        mov dptr,#(_td_store + 4)
        jnb acc.2,00963$
        inc dptr
        inc dptr
    00963$:
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        orl a,b
        jnz 00957$
        mov r3,#4
        mov a,r2
    00960$:
        jnb acc.2,00956$
        mov dptr,#(_td_store + 2)
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        orl a,b
        jnz 00957$
    00956$:
        mov dptr,#_td_store
        movx a,@dptr
        mov b,a
        inc dptr
    00957$:
        movx a,@dptr
        mov dpl,r0
        mov dph,r1
        xch a,b
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
    00958$:
        mov _td_step,r3
        setb c
        sjmp 00964$
    00959$:
        clr c
    00964$:
        pop ar3
        pop ar2
        pop ar1
        pop ar0
        ret
    __endasm;
}
#else
static bool td_resolve(uint8_t reason) {
    uint8_t choice = 0, state;
    bool extra = false;
    if (!td_wait) return false;
    td_work = td_wait;
    state = td_work->state;
    /* A third tap emits all three singles immediately. Keep the snapshot
     * so later presses in the same series each emit one more single. */
    if (reason >= 2) {
        td_work->state = TD_DOWN | 3;
        td_step = reason == 2 ? 6 : 2;
    } else {
        td_wait = 0;
        if ((state & 3) == 3) {
            td_work->state = 0;
            --td_count;
            return false;
        }
        td_work->state = state | TD_DONE;
        if ((state & 3) == 1) {
            if ((state & TD_DOWN) && !reason) choice = 1;
        } else if (reason) extra = true;
        else choice = (state & TD_DOWN) ? 3 : 2;
        td_work->output = td_store.values[choice];
        if (!td_work->output) {
            if (choice >= 2) extra = true;
            td_work->output = choice == 3 && td_entry.on_hold ? td_entry.on_hold : td_entry.on_tap;
        }
        td_step = extra ? 4 : 2;
    }
    return true;
}
#endif
static void td_finish(uint8_t reason) {
    if (ak820_td_invoking) return;
    if (!td_resolve(reason)) return;
    ak820_td_invoking = true;
    td_record.keycode = td_entry.on_tap;
    td_prepare();
    /* No local is live across dispatch. A report callback may clear all
     * owners, but cannot re-enter this admission-only engine. */
    for (; td_step; --td_step) {
        if (td_work->state & TD_DONE) {
            if (td_step == 2) td_record.keycode = td_work->output;
            if (td_step == 1 && (td_work->state & TD_DOWN)) break;
        }
        td_record.event.pressed = !(td_step & 1);
        if (td_record.keycode) process_record(&td_record);
        if (!td_work->state) goto done;
    }
    if (!(td_work->state & TD_DOWN)) {
        td_work->state = 0;
        --td_count;
    }
done:
    ak820_td_invoking = false;
}
#ifdef __SDCC_mcs51
/* DPTR carries now. An idle task need only check the waiting pointer.
 * Reuse B and one stack byte for each half of the 16-bit subtraction.
 * Only expire once elapsed > term, including an explicit zero term. */
_Static_assert(sizeof(td_wait) == 2, "XDATA waiting pointer");
void ak820_tap_dance_task(uint16_t now) __naked {
    (void)now;
    __asm
        mov b,dpl
        push dph
        mov dptr,#_td_wait
        movx a,@dptr
        jnz 00961$
        inc dptr
        movx a,@dptr
        jnz 00961$
        pop dph
        ret
00961$:
        mov dptr,#_td_time
        movx a,@dptr
        xch a,b
        clr c
        subb a,b
        mov b,a
        inc dptr
        movx a,@dptr
        pop dpl
        xch a,dpl
        subb a,dpl
        push acc
        mov dptr,#(_td_store + 8)
        movx a,@dptr
        clr c
        subb a,b
        inc dptr
        movx a,@dptr
        pop b
        subb a,b
        jnc 00962$
        mov dpl,#0
        ljmp _td_finish
00962$:
        ret
    __endasm;
}
#else
void ak820_tap_dance_task(uint16_t now) {
    if (td_wait && (uint16_t)(now - td_time) > td_entry.custom_tapping_term) td_finish(false);
}
#endif
ak820_predicate_t ak820_tap_dance_before(const keyevent_t AK820_STATE_MEM *event) {
    uint8_t id;
    struct td_slot AK820_STATE_MEM *slot;
    if (!td_count) return true;
    ak820_tap_dance_task(event->time);
    if (IS_NOEVENT(*event)) return true;
    id = td_source(event->key);
    if (id == TD_NONE) {
        if (event->pressed) td_finish(true);
        return true;
    }
    if (event->pressed && td_wait && td_wait->source != id) td_finish(true);
    slot = td_slots + td_map_get(id);
    if (slot->state && slot->source == id) {
        if (event->pressed) return !(slot->state & TD_DONE);
        slot->state &= ~TD_DOWN;
        if (slot->state & TD_DONE) {
            td_work = slot;
            td_record.keycode = slot->output;
            slot->state = 0;
            --td_count;
            td_prepare();
            td_record.event.pressed = false;
            if (td_record.keycode) process_record(&td_record);
        }
        return false;
    }
    return true;
}
ak820_predicate_t ak820_tap_dance_process(keyrecord_t AK820_STATE_MEM *record) {
    uint8_t index, id;
    struct td_slot AK820_STATE_MEM *slot;
    if (!td_count && (record->keycode >> 8) != (QK_TAP_DANCE >> 8)) return true;
    id = td_source(record->event.key);
    if (get_repeat_key_count() || ak820_macro_primitive || id == TD_NONE ||
        record->event.type < KEY_EVENT || record->event.type > ENCODER_CCW_EVENT ||
        !record->event.pressed) return (record->keycode >> 8) != (QK_TAP_DANCE >> 8);
    /* Only id remains live across finishing the old gesture. */
    if (td_wait && !(td_wait->state & TD_DOWN) && td_wait->source == id &&
        record->keycode != (QK_TAP_DANCE | td_map_get(id))) td_finish(true);
    if ((record->keycode >> 8) != (QK_TAP_DANCE >> 8)) return true;
    index = (uint8_t)record->keycode;
    slot = td_slots + (index & 7);
    if (index >= VIAL_TAP_DANCE_ENTRIES || (slot->state && slot->source != id)) goto suppress;
    if (!slot->state) {
        if (dynamic_keymap_get_tap_dance(index, &td_entry)) goto suppress;
        slot->source = id;
        ++td_count;
    }
    td_time = record->event.time;
    td_wait = slot;
    td_map_set(id, index);
    uint8_t count = slot->state & 3;
    if (count < 2) slot->state = count + 1 + TD_DOWN;
    else td_finish(count);
    return false;
suppress:
    /* Tapping has already admitted this press. Drop its active bit and
     * consume the eventual release even if the slot becomes free first. */
    ak820_source_state[id] = AK820_SOURCE_BLOCKED;
    return false;
}
void ak820_tap_dance_cancel(void) {
    td_count = 0;
    td_wait = 0;
    for (uint8_t i = 0; i < VIAL_TAP_DANCE_ENTRIES; ++i) td_slots[i].state = 0;
}
