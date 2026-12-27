/* SPDX-License-Identifier: GPL-2.0-or-later
 * Mouse Keys for the AK820's nonblocking shared HID endpoint.
 */
#ifdef AK820_MOUSEKEY_HOST_TEST
#    include "mousekey_test.h"
#else
#    include "mousekey.h"
#    include "keycodes.h"
#    include "timer.h"
#    include "usb_device.h"
#    include "usb_ak820.h"
#    ifdef AK820_QMK_SETTINGS
#        include "ak820_settings.h"
#    endif
#endif

#include "ak820_mouse_defaults.h"

static uint8_t directions;
static uint8_t immediate;
static uint8_t buttons;
static uint8_t accepted_buttons;
static uint16_t cursor_time;
static uint16_t wheel_time;
static report_mouse_t mouse_report;
#ifdef AK820_QMK_SETTINGS
static uint16_t cursor_repeat, wheel_repeat;
static uint8_t acceleration;

/* Classic QMK's linear repeat ramp, with wider intermediates for Vial's
 * 0..1000 fields and saturation before conversion to signed HID bytes. */
#ifdef __SDCC_mcs51
/* Vial bounds each factor and divisor by 1000. Keep just 17 bits of
 * numerator: 2^17 / 1000 already exceeds a signed HID axis, and the
 * second multiplication, if present, is always by a positive integer.
 * R7:R6:R5 = numerator, R4:R1:R0 = multiplicand, R3:R2 = multiplier.
 * DPTR carries the second factor. Divide in seven trials, clamping the
 * quotient to 1..127. No 32-bit multiply/divide library call on this MCU.
 * All R registers survive the local naked call. */
static uint8_t unit(uint16_t delta, uint16_t maximum, uint16_t repeat, uint16_t time_to_max) __naked {
    delta; maximum; repeat; time_to_max;
    __asm
        push ar0
        push ar1
        push ar2
        push ar3
        push ar4
        push ar5
        push ar6
        push ar7
        mov r5,dpl
        mov r6,dph
        mov r7,#0
        mov r2,#1
        mov r3,#0
        mov dptr,#_acceleration
        movx a,@dptr
        jz 00001$
        jb acc.0,00002$
        jnb acc.1,00004$
        mov r2,#2
        sjmp 00004$
    00002$:
        mov r2,#4
        sjmp 00004$
    00001$:
        mov dptr,#_unit_PARM_3
        movx a,@dptr
        mov r0,a
        inc dptr
        movx a,@dptr
        mov r1,a
        orl a,r0
        jnz 00003$
        ; Initial motion uses delta alone.
        push ar2
        push ar3
        sjmp 00010$
    00003$:
        mov dptr,#_unit_PARM_4
        movx a,@dptr
        mov r2,a
        inc dptr
        movx a,@dptr
        mov r3,a
        clr c
        mov a,r0
        subb a,r2
        mov a,r1
        subb a,r3
        jc 00005$
        mov r2,#1
        mov r3,#0
    00004$:
        mov r0,#0
        mov r1,#0
    00005$:
        push ar2
        push ar3
        mov dptr,#_unit_PARM_2
        movx a,@dptr
        mov r2,a
        inc dptr
        movx a,@dptr
        mov r3,a
        mov dpl,r0
        mov dph,r1
    00006$:
        mov a,r5
        mov r0,a
        mov a,r6
        mov r1,a
        mov a,r7
        mov r4,a
        clr a
        mov r5,a
        mov r6,a
        mov r7,a
    00007$:
        clr c
        mov a,r3
        rrc a
        mov r3,a
        mov a,r2
        rrc a
        mov r2,a
        jnc 00008$
        mov a,r5
        add a,r0
        mov r5,a
        mov a,r6
        addc a,r1
        mov r6,a
        mov a,r7
        addc a,r4
        mov r7,a
        jb acc.1,00013$
    00008$:
        mov a,r3
        orl a,r2
        jz 00009$
        mov a,r0
        add a,r0
        mov r0,a
        mov a,r1
        addc a,r1
        mov r1,a
        mov a,r4
        addc a,r4
        mov r4,a
        jb acc.1,00013$
        sjmp 00007$
    00009$:
        mov r2,dpl
        mov r3,dph
        mov dptr,#0
        mov a,r2
        orl a,r3
        jnz 00006$
    00010$:
        pop ar3
        pop ar2
        ; Divisor << 6 is at most 64000.
        mov a,r2
        mov b,#64
        mul ab
        mov r2,a
        mov a,r3
        rr a
        rr a
        orl a,b
        mov r3,a
        mov r0,#7
        mov r1,#0
    00011$:
        clr c
        mov a,r5
        subb a,r2
        mov dpl,a
        mov a,r6
        subb a,r3
        mov dph,a
        mov a,r7
        subb a,#0
        jc 00012$
        mov r7,a
        mov r5,dpl
        mov r6,dph
    00012$:
        cpl c
        mov a,r1
        rlc a
        mov r1,a
        clr c
        mov a,r3
        rrc a
        mov r3,a
        mov a,r2
        rrc a
        mov r2,a
        djnz r0,00011$
        mov a,r1
        jnz 00014$
        inc a
        sjmp 00014$
    00013$:
        pop ar3
        pop ar2
        mov a,#127
    00014$:
        mov dpl,a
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
#else
static uint8_t unit(uint16_t delta, uint16_t maximum, uint16_t repeat, uint16_t time_to_max) {
    uint32_t value;
    if (acceleration & 1) value = ((uint32_t)delta * maximum) / 4;
    else if (acceleration & 2) value = ((uint32_t)delta * maximum) / 2;
    else if (acceleration & 4 || (repeat && repeat >= time_to_max)) value = (uint32_t)delta * maximum;
    else if (!repeat) value = delta;
    else value = ((uint32_t)delta * maximum * repeat) / time_to_max;
    if (value > 127) return 127;
    return value ? (uint8_t)value : 1;
}
#endif
#endif

/* Each mapped position can own the same action. Only first press and
 * last release change the report or restart a movement timer. */
_Static_assert(KC_MS_BTN1 == KC_MS_UP + 4 && KC_MS_WH_UP == KC_MS_UP + 12 &&
               KC_MS_WH_RIGHT == KC_MS_UP + 15, "mouse key order");
static const uint8_t mouse_masks[] = {
    1, 2, 4, 8,  /* cursor */
    1, 2, 4, 8, 16, 32, 64, 128,  /* buttons */
    16, 32, 64, 128,  /* wheel */
#ifdef AK820_QMK_SETTINGS
    1, 2, 4,  /* acceleration */
#endif
};
static uint8_t mouse_refs[sizeof(mouse_masks)];

#ifdef __SDCC_mcs51
_Static_assert(KC_MS_UP == 0xcd && KC_MS_WH_RIGHT == 0xdc, "mouse reference range");
#    ifdef AK820_QMK_SETTINGS
_Static_assert(KC_MS_ACCEL0 == 0xdd && KC_MS_ACCEL2 == 0xdf, "acceleration range");
#    endif
/* DPH selects press (1) or release (0). Preserve the register bank across
 * both this routine and timer_read; DPL/DPH, A, B and flags are volatile. */
void mousekey_change_8051(void) __naked {
    __asm
        push ar5
        push ar6
        push ar7
        mov r7,dph
        mov a,dpl
        add a,#0x33  ; subtract low byte of KC_MS_UP (0xcd)
        mov r6,a
#ifdef AK820_QMK_SETTINGS
        clr c
        subb a,#19
#else
        clr c
        subb a,#16
#endif
        jc 00001$
        ljmp 00019$
    00001$:
        mov a,r6
        add a,#_mouse_refs
        mov dpl,a
        clr a
        addc a,#(_mouse_refs >> 8)
        mov dph,a
        movx a,@dptr
        mov b,a
        mov a,r7
        jz 00003$
        mov a,b
        inc a
        movx @dptr,a
        mov a,b
        jz 00005$
        ljmp 00019$
    00003$:
        mov a,b
        jnz 00004$
        ljmp 00019$
    00004$:
        dec a
        movx @dptr,a
        jz 00005$
        ljmp 00019$
    00005$:
        ; The mask table is in code space and the reference array is xdata.
        mov dptr,#_mouse_masks
        mov a,r6
        movc a,@a+dptr
        mov r5,a
#ifdef AK820_QMK_SETTINGS
        mov a,r6
        clr c
        subb a,#16
        jc 00006$
        mov dptr,#_acceleration
        sjmp 00008$
    00006$:
#endif
        mov a,r6
        clr c
        subb a,#4
        jc 00010$
        clr c
        subb a,#8
        jnc 00010$
        mov dptr,#_buttons
    00008$:
        ; A button or speed selector changes only on a reference edge.
        movx a,@dptr
        xrl a,r5
        movx @dptr,a
        sjmp 00019$
    00010$:
        mov a,r7
        jz 00013$
        mov dptr,#_immediate
        movx a,@dptr
        orl a,r5
        movx @dptr,a
        mov dptr,#_directions
        movx a,@dptr
        orl a,r5
        movx @dptr,a
        ; Save the selected timer address before calling timer_read.
        mov dptr,#_wheel_time
        mov a,r5
        anl a,#15
        jz 00011$
        mov dptr,#_cursor_time
    00011$:
        push dpl
        push dph
        lcall _timer_read
        mov a,dpl
        mov b,dph
        pop dph
        pop dpl
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
        ljmp 00019$
    00013$:
        mov a,r5
        cpl a
        mov r5,a
        mov dptr,#_immediate
        movx a,@dptr
        anl a,r5
        movx @dptr,a
        mov dptr,#_directions
        movx a,@dptr
        anl a,r5
        movx @dptr,a
#ifdef AK820_QMK_SETTINGS
        mov r5,a
        anl a,#15
        jnz 00014$
        mov dptr,#_cursor_repeat
        clr a
        movx @dptr,a
        inc dptr
        movx @dptr,a
    00014$:
        mov a,r5
        anl a,#240
        jnz 00019$
        mov dptr,#_wheel_repeat
        clr a
        movx @dptr,a
        inc dptr
        movx @dptr,a
#endif
    00019$:
        pop ar7
        pop ar6
        pop ar5
        ret
    __endasm;
}
void mousekey_on(uint8_t code) __naked {
    code;
    __asm
        mov dph,#1
        ljmp _mousekey_change_8051
    __endasm;
}
void mousekey_off(uint8_t code) __naked {
    code;
    __asm
        mov dph,#0
        ljmp _mousekey_change_8051
    __endasm;
}
#else
void mousekey_on(uint8_t code) {
    uint8_t index = code - KC_MS_UP;
    if (index >= sizeof(mouse_masks) || mouse_refs[index]++) return;
    uint8_t mask = mouse_masks[index];
#ifdef AK820_QMK_SETTINGS
    if (code >= KC_MS_ACCEL0) acceleration |= mask;
    else
#endif
    if (code >= KC_MS_BTN1 && code <= KC_MS_BTN8) buttons |= mask;
    else {
        immediate |= mask;
        directions |= mask;
        if (mask & 0x0f) cursor_time = timer_read();
        else wheel_time = timer_read();
    }
}

void mousekey_off(uint8_t code) {
    uint8_t index = code - KC_MS_UP;
    if (index >= sizeof(mouse_masks) || !mouse_refs[index] || --mouse_refs[index]) return;
    uint8_t keep = (uint8_t)~mouse_masks[index];
#ifdef AK820_QMK_SETTINGS
    if (code >= KC_MS_ACCEL0) acceleration &= keep;
    else
#endif
    if (code >= KC_MS_BTN1 && code <= KC_MS_BTN8) buttons &= keep;
    else {
        directions &= keep;
        immediate &= keep;
#ifdef AK820_QMK_SETTINGS
        if (!(directions & 0x0f)) cursor_repeat = 0;
        if (!(directions & 0xf0)) wheel_repeat = 0;
#endif
    }
}

#endif

#if defined(AK820_QMK_SETTINGS) && defined(__SDCC_mcs51)
_Static_assert(offsetof(report_mouse_t, x) == 2 && offsetof(report_mouse_t, y) == 3 &&
               offsetof(report_mouse_t, v) == 4 && offsetof(report_mouse_t, h) == 5,
               "shared mouse report axes");
/* One path handles the cursor and the wheel. R7 holds the input, R6 the
 * maximum-speed setting index, R5 the current nibble. The two callees
 * preserve all R registers. This local naked helper must also preserve
 * the caller's bank. R4:R3 are the positive and negative step.
 * Suppressed opposite directions have already been removed. */
static void motion(uint8_t selected) __naked {
    selected;
    __asm
        push ar3
        push ar4
        push ar5
        push ar6
        push ar7
        mov r7,dpl
        mov r6,#3
    00001$:
        mov a,r7
        anl a,#15
        mov r5,a
        mov r4,#0
        jz 00005$
        mov dpl,r6
        lcall _ak820_settings_mouse
        mov a,dpl
        mov b,dph
        mov dptr,#_unit_PARM_2
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
        mov dptr,#_cursor_repeat
        cjne r6,#3,00002$
        sjmp 00003$
    00002$:
        mov dptr,#_wheel_repeat
    00003$:
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        xch a,b
        mov dptr,#_unit_PARM_3
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
        mov a,r6
        inc a
        mov dpl,a
        lcall _ak820_settings_mouse
        mov a,dpl
        mov b,dph
        mov dptr,#_unit_PARM_4
        movx @dptr,a
        inc dptr
        mov a,b
        movx @dptr,a
        mov dptr,#AK820_MOUSE_WHEEL_STEP
        cjne r6,#3,00004$
        mov dpl,#2
        lcall _ak820_settings_mouse
    00004$:
        lcall _unit
        mov r4,dpl
        mov a,r5
        anl a,#3
        jz 00005$
        mov a,r5
        anl a,#12
        jz 00005$
        ; QMK rounds magnitude * 181/256 before applying the sign.
        mov a,r4
        mov b,#181
        mul ab
        add a,#128
        clr a
        addc a,b
        mov r4,a
    00005$:
        clr a
        clr c
        subb a,r4
        mov r3,a
        mov b,r5
        ; The upper pair is X for the cursor and H for the wheel.
        clr a
        jnb b.2,00006$
        mov a,r3
    00006$:
        jnb b.3,00007$
        mov a,r4
    00007$:
        mov dptr,#(_mouse_report + 2)
        cjne r6,#3,00010$
        movx @dptr,a
        inc dptr
        clr a
        jnb b.0,00008$
        mov a,r3
    00008$:
        jnb b.1,00009$
        mov a,r4
    00009$:
        movx @dptr,a
        mov a,r7
        swap a
        mov r7,a
        mov r6,#7
        ljmp 00001$
    00010$:
        mov dptr,#(_mouse_report + 5)
        movx @dptr,a
        mov dptr,#(_mouse_report + 4)
        clr a
        jnb b.0,00011$
        mov a,r4
    00011$:
        jnb b.1,00012$
        mov a,r3
    00012$:
        movx @dptr,a
        pop ar7
        pop ar6
        pop ar5
        pop ar4
        pop ar3
        ret
    __endasm;
}
#else
/* Opposing held directions cancel even when only one was newly pressed. */
static int8_t axis(uint8_t selected) {
    if (selected & 1) return -1;
    if (selected & 2) return 1;
    return 0;
}

#endif

void mousekey_send(void) {
    uint8_t selected = immediate;
    uint8_t opposed = directions & (directions >> 1) & 0x55;
    selected &= (uint8_t)~(opposed | (opposed << 1));
    immediate = 0; /* Relative movement never accumulates behind a busy endpoint. */
#ifdef MOUSE_SHARED_EP
    mouse_report.report_id = REPORT_ID_MOUSE;
#endif
    if (!selected && buttons == accepted_buttons) return;
    mouse_report.buttons = buttons;
#if defined(AK820_QMK_SETTINGS) && defined(__SDCC_mcs51)
    motion(selected);
#else
#    ifdef AK820_QMK_SETTINGS
    uint8_t cursor_unit = (selected & 0x0f) ? unit(ak820_settings_mouse(2), ak820_settings_mouse(3), cursor_repeat, ak820_settings_mouse(4)) : 0;
    uint8_t wheel_unit = (selected & 0xf0) ? unit(AK820_MOUSE_WHEEL_STEP, ak820_settings_mouse(7), wheel_repeat, ak820_settings_mouse(8)) : 0;
    if ((selected & 3) && (selected & 12)) cursor_unit = (cursor_unit * 181u + 128u) >> 8;
    if ((selected & 48) && (selected & 192)) wheel_unit = (wheel_unit * 181u + 128u) >> 8;
#    define CURSOR_STEP cursor_unit
#    define WHEEL_STEP wheel_unit
#else
#    define CURSOR_STEP AK820_MOUSE_CURSOR_STEP
#    define WHEEL_STEP AK820_MOUSE_WHEEL_STEP
#endif
    mouse_report.x = axis(selected >> 2) * CURSOR_STEP;
    mouse_report.y = axis(selected) * CURSOR_STEP;
    mouse_report.v = ((selected & 0x20) ? -1 : ((selected & 0x10) ? 1 : 0)) * WHEEL_STEP;
    mouse_report.h = axis(selected >> 6) * WHEEL_STEP;
#endif
    if (ak820_usb_try_send(MOUSE_IN_EPNUM, (const uint8_t __xdata *)&mouse_report, sizeof(mouse_report))) accepted_buttons = buttons;
}

void mousekey_task(void) {
    uint16_t now = timer_read();
#ifdef AK820_QMK_SETTINGS
    if ((directions & 0x0f) && (uint16_t)(now - cursor_time) > ak820_settings_mouse(cursor_repeat ? 1 : 0)) {
        cursor_time = now;
        if (cursor_repeat < 1000) ++cursor_repeat;
        immediate |= directions & 0x0f;
    }
    if ((directions & 0xf0) && (uint16_t)(now - wheel_time) > ak820_settings_mouse(wheel_repeat ? 6 : 5)) {
        wheel_time = now;
        if (wheel_repeat < 1000) ++wheel_repeat;
        immediate |= directions & 0xf0;
    }
#else
    if ((uint16_t)(now - cursor_time) >= AK820_MOUSE_CURSOR_PERIOD) {
        cursor_time = now;
        immediate |= directions & 0x0f;
    }
    if ((uint16_t)(now - wheel_time) >= AK820_MOUSE_WHEEL_PERIOD) {
        wheel_time = now;
        immediate |= directions & 0xf0;
    }
#endif
    mousekey_send();
}

#ifdef __SDCC_mcs51
void mousekey_clear(void) __naked {
    __asm
        push ar7
        mov dptr,#_mouse_refs
#ifdef AK820_QMK_SETTINGS
        mov r7,#19
#else
        mov r7,#16
#endif
        clr a
    00001$:
        movx @dptr,a
        inc dptr
        djnz r7,00001$
        mov dptr,#_directions
        movx @dptr,a
        mov dptr,#_immediate
        movx @dptr,a
        mov dptr,#_buttons
        movx @dptr,a
#ifdef AK820_QMK_SETTINGS
        mov dptr,#_cursor_repeat
        movx @dptr,a
        inc dptr
        movx @dptr,a
        mov dptr,#_wheel_repeat
        movx @dptr,a
        inc dptr
        movx @dptr,a
        mov dptr,#_acceleration
        movx @dptr,a
#endif
        pop ar7
        ret
    __endasm;
}
#else
void mousekey_clear(void) {
    for (uint8_t i = 0; i < sizeof(mouse_refs); ++i) mouse_refs[i] = 0;
    directions = 0;
    immediate = 0;
    buttons = 0;
#ifdef AK820_QMK_SETTINGS
    cursor_repeat = wheel_repeat = 0;
    acceleration = 0;
#endif
    /* Keep accepted_buttons until a zero-button report is accepted. */
}
#endif
