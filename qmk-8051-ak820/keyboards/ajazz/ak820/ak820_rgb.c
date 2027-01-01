#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
/* SDCC 4.6: keep loop expressions local to reduce AK820 CODE. */
#pragma noinvariant
#endif

/* SPDX-License-Identifier: GPL-2.0-or-later
 * Compact QMK RGB Matrix API for the AK820 8051 target.
 * Effects: solid, breathing, cycle-all, cycle-left-right, and Vial direct.
 * Configuration deliberately retains QMK's eight-byte EEPROM representation.
 * Render at most eight LEDs per task so USB/keyboard tasks remain cooperative.
 */
#include "rgb_matrix.h"
#include "eeprom.h"
#include "eeconfig.h"
#include "timer.h"
#include "vialrgb.h"
#include "ak820_board.h"
#include "ak820_nvm.h"
#include "led_tables.h"
#include <stddef.h>
#include "ak820_bytes.h"

rgb_config_t rgb_matrix_config;
#ifndef VIALRGB_NO_DIRECT
extern HSV g_direct_mode_colors[RGB_MATRIX_LED_COUNT];
#endif

#if defined(__SDCC_mcs51)
#    define AK820_FLAG __bit
#else
#    define AK820_FLAG bool
#endif

static AK820_FLAG suspended;
static AK820_FLAG dirty;
static AK820_FLAG rendering;
#ifndef VIALRGB_NO_DIRECT
static AK820_FLAG direct_rendering;
#endif
static uint16_t changed_at;
static uint16_t frame_at;
static uint16_t phase;
#ifdef __SDCC_mcs51
#    define FRAME_DATA __data
#else
#    define FRAME_DATA
#endif
static FRAME_DATA uint8_t led_index;
static FRAME_DATA uint8_t frame_mode;
static FRAME_DATA uint8_t frame_hue;
static FRAME_DATA uint8_t frame_sat;
static FRAME_DATA uint8_t frame_val;
static FRAME_DATA uint8_t frame_flags;
static FRAME_DATA uint8_t frame_phase;
/* Ages use 16-ms ticks: at most 4080 ms, refreshed independently per LED.
 * A press restarts the fade; releases never extinguish another held key. */
static uint8_t reactive_age[RGB_MATRIX_LED_COUNT];
static uint16_t reactive_at;

static void clear_reactive(void) {
    AK820_ZERO_OBJECT(reactive_age);
    reactive_at = timer_read();
}

#if defined(__SDCC_mcs51)
/* Subtract with saturation. DPTR walks all 82 ages, even across a page.
 * With fewer than 256 slots only the end address can match this low byte.
 * Use only A, B and DPTR so callers can keep all eight registers live. */
static void fade_reactive(uint8_t decay) __naked {
    _Static_assert(RGB_MATRIX_LED_COUNT > 0 && RGB_MATRIX_LED_COUNT < 256, "reactive span");
    decay;
    __asm
        mov b,dpl
        mov dptr,#_reactive_age
00931$:
        movx a,@dptr
        clr c
        subb a,b
        jnc 00932$
        clr a
00932$:
        movx @dptr,a
        inc dptr
        mov a,dpl
        cjne a,#<(_reactive_age + RGB_MATRIX_LED_COUNT),00931$
        ret
    __endasm;
}
#else
static void fade_reactive(uint8_t decay) {
    for (uint8_t i = 0; i < RGB_MATRIX_LED_COUNT; ++i) {
        reactive_age[i] = decay >= reactive_age[i] ? 0 : reactive_age[i] - decay;
    }
}
#endif

static void age_reactive(void) {
    uint16_t ticks = timer_elapsed(reactive_at) >> 4;
    if (!ticks) return;
    reactive_at += ticks << 4;
    fade_reactive(ticks > 255 ? 255 : (uint8_t)ticks);
}

#if defined(__SDCC_mcs51)
/* Exact byte saturation with the large-model parameter ABI. Keep R0..R7
 * intact: SDCC's same-unit call analysis cannot infer inline-assembly GPR
 * clobbers. A, B and DPTR are the fixed call scratch; no stack is needed. */
static uint8_t add_sat(uint8_t x, uint8_t y) __naked {
    x; y;
    __asm
        mov b,dpl
        mov dptr,#_add_sat_PARM_2
        movx a,@dptr
        add a,b
        jnc 00940$
        mov a,#255
00940$:
        mov dpl,a
        ret
    __endasm;
}

static uint8_t sub_sat(uint8_t x, uint8_t y) __naked {
    x; y;
    __asm
        mov b,dpl
        mov dptr,#_sub_sat_PARM_2
        movx a,@dptr
        xch a,b
        clr c
        subb a,b
        jnc 00941$
        clr a
00941$:
        mov dpl,a
        ret
    __endasm;
}
#else
static uint8_t add_sat(uint8_t x, uint8_t y) {
    uint8_t sum = (uint8_t)(x + y);
    return sum < x ? 255 : sum;
}

static uint8_t sub_sat(uint8_t x, uint8_t y) {
    return x < y ? 0 : x - y;
}
#endif

static void mark_dirty(void) {
    dirty = true;
    changed_at = timer_read();
}

void eeconfig_update_rgb_matrix(void) {
    /* The trailing bytes are part of the stable QMK EEPROM ABI. */
    uint8_t *raw = (uint8_t *)&rgb_matrix_config;
    raw[6] = raw[7] = 0;
    ak820_eeprom_update_block_xdata(&rgb_matrix_config, EECONFIG_RGB_MATRIX, sizeof(rgb_matrix_config));
    dirty = false;
}

void eeconfig_update_rgb_matrix_default(void) {
    AK820_ZERO_OBJECT(rgb_matrix_config);
    rgb_matrix_config.enable = 1;
    rgb_matrix_config.mode = RGB_MATRIX_DEFAULT_MODE;
    rgb_matrix_config.hsv.h = 0;
    rgb_matrix_config.hsv.s = 255;
    rgb_matrix_config.hsv.v = RGB_MATRIX_DEFAULT_VAL;
    rgb_matrix_config.speed = RGB_MATRIX_DEFAULT_SPD;
    rgb_matrix_config.flags = LED_FLAG_ALL;
    eeconfig_update_rgb_matrix();
}

void rgb_matrix_reload_from_eeprom(void) {
    ak820_eeprom_read_block_xdata(&rgb_matrix_config, EECONFIG_RGB_MATRIX, sizeof(rgb_matrix_config));
    if (!rgb_matrix_config.mode || rgb_matrix_config.mode >= RGB_MATRIX_EFFECT_MAX || rgb_matrix_config.enable > 1) {
        eeconfig_update_rgb_matrix_default();
    }
    if (rgb_matrix_config.hsv.v > RGB_MATRIX_MAXIMUM_BRIGHTNESS) {
        rgb_matrix_config.hsv.v = RGB_MATRIX_MAXIMUM_BRIGHTNESS;
    }
    dirty = false;
    rendering = false;
    clear_reactive();
}

void rgb_matrix_init(void) {
    /* matrix_init has already started the shared board peripheral. */
    rgb_matrix_reload_from_eeprom();
    frame_at = timer_read() - RGB_MATRIX_LED_FLUSH_LIMIT;
}

void rgb_matrix_set_color(int index, uint8_t r, uint8_t g, uint8_t b) {
    if (index >= 0 && index < RGB_MATRIX_LED_COUNT) ak820_rgb_set_color((uint8_t)index, r, g, b);
}

void rgb_matrix_set_color_all(uint8_t r, uint8_t g, uint8_t b) {
    ak820_rgb_set_color_all(r, g, b);
}

#ifdef USE_CIE1931_CURVE
/* Interpolate once per breathing frame, before HSV conversion. Other effects
 * retain the existing compact curve. Runtime brightness is clamped to 160,
 * below the compact table's irregular final interval. No extra table or
 * per-LED state is needed. */
static uint8_t breathing_cie(uint8_t value) {
#ifdef AK820_FULL_CIE
    return pgm_read_byte(&CIE1931_CURVE[value]);
#else
    uint8_t index = value >> 3;
    uint8_t low = pgm_read_byte(&CIE1931_CURVE[index]);
    if (index == 31) return low;
    uint8_t delta = pgm_read_byte(&CIE1931_CURVE[index + 1]) - low;
    uint8_t fraction = value & 7;
    uint8_t product = (uint8_t)(delta * fraction);
    return low + (product >> 3);
#endif
}
#endif

void rgb_matrix_task(void) {
    uint8_t end;
    HSV hsv;
    RGB rgb;
    /* Mode changes clear all ages and start a fresh time base. */
    if (rgb_matrix_config.mode == RGB_MATRIX_SOLID_REACTIVE_SIMPLE) age_reactive();
    if (dirty && timer_elapsed(changed_at) >= 1000) eeconfig_update_rgb_matrix();
#ifndef VIALRGB_NO_DIRECT
    ak820_direct_tick();
    if (ak820_direct_state == AK820_DIRECT_QUEUED || ak820_direct_state == AK820_DIRECT_PUBLISH) return;
    if (ak820_direct_state == AK820_DIRECT_RENDER) {
        if (!direct_rendering) {
            led_index = 0;
            direct_rendering = true;
        }
        rendering = true;
    } else if (direct_rendering) {
        direct_rendering = rendering = false;
    }
#endif
    if (!rendering) {
        if (timer_elapsed(frame_at) < RGB_MATRIX_LED_FLUSH_LIMIT) return;
        frame_at = timer_read();
        phase += (uint16_t)rgb_matrix_config.speed + 32;
        frame_phase = phase >> 8;
        frame_mode = suspended || !rgb_matrix_config.enable ? RGB_MATRIX_NONE : rgb_matrix_config.mode;
        frame_hue = rgb_matrix_config.hsv.h;
        frame_sat = rgb_matrix_config.hsv.s;
        frame_val = rgb_matrix_config.hsv.v;
        frame_flags = rgb_matrix_config.flags;
        if (frame_mode == RGB_MATRIX_BREATHING) {
            frame_val = ((uint16_t)frame_val * ak820_breathing_wave(frame_phase - 64)) >> 8;
#ifdef USE_CIE1931_CURVE
            frame_val = breathing_cie(frame_val);
#endif
        }
        led_index = 0;
        rendering = true;
    }
    end = led_index + 8;
    if (end > RGB_MATRIX_LED_COUNT) end = RGB_MATRIX_LED_COUNT;
    while (led_index < end) {
#ifndef VIALRGB_NO_DIRECT
        if (direct_rendering) {
            /* In-place HSV->RGB conversion reuses the upload buffer. Legacy
             * fastset may change the active palette while this frozen frame
             * is prepared; it cannot change this source or the old DMA. */
            HSV VIALRGB_BUFFER *color = (HSV VIALRGB_BUFFER *)ak820_direct_stage + led_index;
#if defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
            hsv_to_rgb_into(color, true, &rgb);
#else
            hsv_to_rgb_into(*color, true, &rgb);
#endif
            color->h = rgb.r; color->s = rgb.g; color->v = rgb.b;
        } else
#endif
        if (!frame_mode || !(LED_FLAG_KEYLIGHT & frame_flags)) {
            ak820_rgb_set_color(led_index, 0, 0, 0);
        } else {
            /* The first LED in each eight-slot batch sets the color for
             * all solid, breathing and cycle-all slots in this call. */
            _Static_assert(RGB_MATRIX_SOLID_COLOR == 1 && RGB_MATRIX_BREATHING == 2 &&
                           RGB_MATRIX_CYCLE_ALL == 3, "uniform effect IDs");
            if (frame_mode <= RGB_MATRIX_CYCLE_ALL && (led_index & 7)) goto color_ready;
#if defined(VIALRGB_NO_DIRECT)
            if (1) {
#elif defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
            if (frame_mode != RGB_MATRIX_VIALRGB_DIRECT) {
#else
            if (frame_mode == RGB_MATRIX_VIALRGB_DIRECT) {
                hsv = g_direct_mode_colors[led_index];
            } else {
#endif
                hsv.h = frame_hue;
                hsv.s = frame_sat;
                hsv.v = frame_val;
                if (frame_mode == RGB_MATRIX_CYCLE_ALL) hsv.h += frame_phase;
                if (frame_mode == RGB_MATRIX_CYCLE_LEFT_RIGHT) {
#ifdef __SDCC_mcs51
                    /* Each x coordinate fits at an eight-bit CODE offset.
                     * Avoid the general 16-bit structure index multiply. */
                    _Static_assert(sizeof(led_point_t) == 2 && offsetof(led_point_t, x) == 0 &&
                                   RGB_MATRIX_LED_COUNT <= 128, "packed LED coordinates");
                    const uint8_t __code *xy = (const uint8_t __code *)&ak820_led_points;
                    hsv.h += xy[(uint8_t)(led_index << 1)] - frame_phase;
#else
                    hsv.h += ak820_led_points[led_index].x - frame_phase;
#endif
                }
                if (frame_mode == RGB_MATRIX_SOLID_REACTIVE_SIMPLE) {
                    /* Four speed bands select 2048/1024/512/256 ms. */
                    uint8_t shift = 7 - (rgb_matrix_config.speed >> 6);
                    uint8_t duration = 1 << shift;
                    uint8_t age = reactive_age[led_index];
                    hsv.v = age >= duration ? frame_val : ((uint16_t)frame_val * age) >> shift;
                }
            }
            /* Model-large locals and direct colors are XDATA. Typed input
             * avoids copying HSV through generic aggregate parameters. */
#ifdef USE_CIE1931_CURVE
#if !defined(VIALRGB_NO_DIRECT) && defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
            hsv_to_rgb_into(frame_mode == RGB_MATRIX_VIALRGB_DIRECT ? &g_direct_mode_colors[led_index] : &hsv, frame_mode != RGB_MATRIX_BREATHING, &rgb);
#elif defined(VIALRGB_NO_DIRECT) && defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
            hsv_to_rgb_into(&hsv, frame_mode != RGB_MATRIX_BREATHING, &rgb);
#else
            hsv_to_rgb_into(hsv, frame_mode != RGB_MATRIX_BREATHING, &rgb);
#endif
#else
#if !defined(VIALRGB_NO_DIRECT) && defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
            hsv_to_rgb_into(frame_mode == RGB_MATRIX_VIALRGB_DIRECT ? &g_direct_mode_colors[led_index] : &hsv, false, &rgb);
#elif defined(VIALRGB_NO_DIRECT) && defined(AK820_BOARD) && defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
            hsv_to_rgb_into(&hsv, false, &rgb);
#else
            hsv_to_rgb_into(hsv, false, &rgb);
#endif
#endif
color_ready:
            ak820_rgb_set_color(led_index, rgb.r, rgb.g, rgb.b);
        }
        ++led_index;
    }
    if (led_index == RGB_MATRIX_LED_COUNT) {
#ifndef VIALRGB_NO_DIRECT
        if (direct_rendering) {
            /* Publish only at a complete electrical scan boundary. The IRQ
             * owns staging until the last row has consumed it. */
            ak820_direct_state = !suspended && rgb_matrix_config.enable &&
                                 rgb_matrix_config.mode == RGB_MATRIX_VIALRGB_DIRECT &&
                                 (rgb_matrix_config.flags & LED_FLAG_KEYLIGHT)
                                     ? AK820_DIRECT_QUEUED : AK820_DIRECT_DONE;
            direct_rendering = false;
        }
#endif
        rendering = false;
    }
}

void process_rgb_matrix(uint8_t row, uint8_t col, bool pressed) {
    uint8_t i, slot;
    if (!pressed || suspended || !rgb_matrix_config.enable ||
        rgb_matrix_config.mode != RGB_MATRIX_SOLID_REACTIVE_SIMPLE || row >= MATRIX_ROWS || col >= MATRIX_COLS) return;
    age_reactive();
    slot = row * MATRIX_COLS + col;
    for (i = 0; i < RGB_MATRIX_LED_COUNT; ++i) {
        if (ak820_rgb_slots[i] == slot) {
            reactive_age[i] = 128 >> (rgb_matrix_config.speed >> 6);
            return;
        }
    }
}

void rgb_matrix_set_suspend_state(bool state) {
    suspended = state;
    rendering = false;
    clear_reactive();
#ifndef VIALRGB_NO_DIRECT
    if (state) ak820_direct_cancel();
    direct_rendering = false;
#endif
    if (state) {
        rgb_matrix_set_color_all(0, 0, 0);
    }
}

bool rgb_matrix_get_suspend_state(void) { return suspended; }
uint8_t rgb_matrix_is_enabled(void) { return rgb_matrix_config.enable; }
uint8_t rgb_matrix_get_mode(void) { return rgb_matrix_config.mode; }
HSV rgb_matrix_get_hsv(void) { return rgb_matrix_config.hsv; }
uint8_t rgb_matrix_get_hue(void) { return rgb_matrix_config.hsv.h; }
uint8_t rgb_matrix_get_sat(void) { return rgb_matrix_config.hsv.s; }
uint8_t rgb_matrix_get_val(void) { return rgb_matrix_config.hsv.v; }
uint8_t rgb_matrix_get_speed(void) { return rgb_matrix_config.speed; }
led_flags_t rgb_matrix_get_flags(void) { return rgb_matrix_config.flags; }

void rgb_matrix_toggle_noeeprom(void) { rgb_matrix_config.enable ^= 1; rendering = false; clear_reactive(); }
void rgb_matrix_enable_noeeprom(void) { if (!rgb_matrix_config.enable) clear_reactive(); rgb_matrix_config.enable = 1; rendering = false; }
void rgb_matrix_disable_noeeprom(void) { rgb_matrix_config.enable = 0; rendering = false; clear_reactive(); }
void rgb_matrix_mode_noeeprom(uint8_t mode) {
    if (!mode || mode >= RGB_MATRIX_EFFECT_MAX) return;
    if (mode != rgb_matrix_config.mode) clear_reactive();
    rgb_matrix_config.mode = mode;
    rendering = false;
}
void rgb_matrix_step_noeeprom(void) {
    rgb_matrix_mode_noeeprom(rgb_matrix_config.mode + 1 >= RGB_MATRIX_EFFECT_MAX ? 1 : rgb_matrix_config.mode + 1);
}
void rgb_matrix_step_reverse_noeeprom(void) {
    rgb_matrix_mode_noeeprom(rgb_matrix_config.mode <= 1 ? RGB_MATRIX_EFFECT_MAX - 1 : rgb_matrix_config.mode - 1);
}

#if defined(__SDCC_mcs51) && defined(__SDCC_MODEL_LARGE)
/* The caller bounds action to 2..9. SDCC passes it in DPL. Only A, B,
 * DPTR and arithmetic flags change. Use the same byte layout as the
 * portable path below, including a carry into the upper address byte. */
static void adjust_component(uint8_t action) __naked {
    action;
    __asm
        mov b,dpl
        mov a,dpl
        clr c
        rrc a
        add a,#_rgb_matrix_config
        mov dpl,a
        clr a
        addc a,#(_rgb_matrix_config >> 8)
        mov dph,a
        mov a,b
        anl a,#0xfe
        cjne a,#2,00944$
        movx a,@dptr
        jnb b.0,00943$
        add a,#0xf0
00943$:
        add a,#8
        sjmp 00949$
00944$:
        movx a,@dptr
        jb b.0,00948$
        add a,#16
        jnc 00945$
        mov a,#255
00945$:
        xch a,b
        cjne a,#6,00947$
        mov a,#RGB_MATRIX_MAXIMUM_BRIGHTNESS
        clr c
        subb a,b
        jnc 00947$
        mov a,#RGB_MATRIX_MAXIMUM_BRIGHTNESS
        sjmp 00949$
00947$:
        mov a,b
        sjmp 00949$
00948$:
        clr c
        subb a,#16
        jnc 00949$
        clr a
00949$:
        movx @dptr,a
        ret
    __endasm;
}
#else
static void adjust_component(uint8_t action) {
    uint8_t *component = (uint8_t *)&rgb_matrix_config + (action >> 1);
    uint8_t value = *component;
    if (action < 4) {
        value += action & 1 ? -8 : 8;
    } else if (action & 1) {
        value = sub_sat(value, 16);
    } else {
        value = add_sat(value, 16);
        if (action == 6 && value > RGB_MATRIX_MAXIMUM_BRIGHTNESS)
            value = RGB_MATRIX_MAXIMUM_BRIGHTNESS;
    }
    *component = value;
}
#endif

/* Paired keycodes select mode, hue, saturation, brightness and speed.
 * The low bit reverses the action. Match the public no-EEPROM operations
 * and schedule a single deferred save even at a limit. */
void ak820_rgb_adjust(uint8_t action) {
    _Static_assert(offsetof(rgb_config_t, hsv.h) == 1 && offsetof(rgb_config_t, hsv.s) == 2 &&
                   offsetof(rgb_config_t, hsv.v) == 3 && offsetof(rgb_config_t, speed) == 4,
                   "RGB adjustment order must match the configuration bytes");
    if (action < 2) {
        if (action) rgb_matrix_step_reverse_noeeprom();
        else rgb_matrix_step_noeeprom();
    } else if (action < 10) {
        adjust_component(action);
    } else {
        return;
    }
    mark_dirty();
}
void rgb_matrix_sethsv_noeeprom(uint16_t hue, uint8_t sat, uint8_t val) {
    rgb_matrix_config.hsv.h = hue;
    rgb_matrix_config.hsv.s = sat;
    rgb_matrix_config.hsv.v = val > RGB_MATRIX_MAXIMUM_BRIGHTNESS ? RGB_MATRIX_MAXIMUM_BRIGHTNESS : val;
}
void rgb_matrix_set_speed_noeeprom(uint8_t speed) { rgb_matrix_config.speed = speed; }
void rgb_matrix_set_flags_noeeprom(led_flags_t flags) { rgb_matrix_config.flags = flags; }

void rgb_matrix_increase_hue_noeeprom(void) { rgb_matrix_config.hsv.h += 8; }
void rgb_matrix_decrease_hue_noeeprom(void) { rgb_matrix_config.hsv.h -= 8; }
void rgb_matrix_increase_sat_noeeprom(void) { rgb_matrix_config.hsv.s = add_sat(rgb_matrix_config.hsv.s, 16); }
void rgb_matrix_decrease_sat_noeeprom(void) { rgb_matrix_config.hsv.s = sub_sat(rgb_matrix_config.hsv.s, 16); }
void rgb_matrix_increase_val_noeeprom(void) {
    uint8_t val = add_sat(rgb_matrix_config.hsv.v, 16);
    rgb_matrix_config.hsv.v = val > RGB_MATRIX_MAXIMUM_BRIGHTNESS ? RGB_MATRIX_MAXIMUM_BRIGHTNESS : val;
}
void rgb_matrix_decrease_val_noeeprom(void) { rgb_matrix_config.hsv.v = sub_sat(rgb_matrix_config.hsv.v, 16); }
void rgb_matrix_increase_speed_noeeprom(void) { rgb_matrix_config.speed = add_sat(rgb_matrix_config.speed, 16); }
void rgb_matrix_decrease_speed_noeeprom(void) { rgb_matrix_config.speed = sub_sat(rgb_matrix_config.speed, 16); }

#define PERSIST_WRAPPER(name) void name(void) { name##_noeeprom(); mark_dirty(); }
PERSIST_WRAPPER(rgb_matrix_toggle)
PERSIST_WRAPPER(rgb_matrix_enable)
PERSIST_WRAPPER(rgb_matrix_disable)
PERSIST_WRAPPER(rgb_matrix_step)
PERSIST_WRAPPER(rgb_matrix_step_reverse)
PERSIST_WRAPPER(rgb_matrix_increase_hue)
PERSIST_WRAPPER(rgb_matrix_decrease_hue)
PERSIST_WRAPPER(rgb_matrix_increase_sat)
PERSIST_WRAPPER(rgb_matrix_decrease_sat)
PERSIST_WRAPPER(rgb_matrix_increase_val)
PERSIST_WRAPPER(rgb_matrix_decrease_val)
PERSIST_WRAPPER(rgb_matrix_increase_speed)
PERSIST_WRAPPER(rgb_matrix_decrease_speed)
#undef PERSIST_WRAPPER

void rgb_matrix_mode(uint8_t mode) { rgb_matrix_mode_noeeprom(mode); mark_dirty(); }
void rgb_matrix_sethsv(uint16_t hue, uint8_t sat, uint8_t val) { rgb_matrix_sethsv_noeeprom(hue, sat, val); mark_dirty(); }
void rgb_matrix_set_speed(uint8_t speed) { rgb_matrix_set_speed_noeeprom(speed); mark_dirty(); }
void rgb_matrix_set_flags(led_flags_t flags) { rgb_matrix_set_flags_noeeprom(flags); mark_dirty(); }
