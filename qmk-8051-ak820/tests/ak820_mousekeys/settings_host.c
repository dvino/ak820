/* SPDX-License-Identifier: GPL-2.0-or-later */
#define AK820_MOUSEKEY_HOST_TEST
#define AK820_QMK_SETTINGS
#include <stdint.h>
#define KC_MS_ACCEL0 0xdd
#define KC_MS_ACCEL2 0xdf
uint16_t ak820_settings_mouse(uint8_t index);
#include "../../keyboards/ajazz/ak820/ak820_mousekey.c"
#include <assert.h>
#include <stdio.h>
static uint16_t values[9] = {10,20,8,10,30,10,80,8,40};
static uint16_t now;
static bool ready = true;
static unsigned sent;
static report_mouse_t last;
uint16_t timer_read(void) { return now; }
uint16_t ak820_settings_mouse(uint8_t i) { assert(i < 9); return values[i]; }
bool ak820_usb_try_send(uint8_t ep, const uint8_t *p, uint8_t n) {
    assert(ep == 2 && n == sizeof(last));
    if (!ready) return false;
    last = *(const report_mouse_t *)p; ++sent; return true;
}
static void tick(uint16_t t) { now = t; mousekey_task(); }
static uint8_t oracle(uint16_t d, uint16_t m, uint16_t r, uint16_t t, uint8_t a) {
    uint32_t v;
    if (a & 1) v = (uint32_t)d * m / 4;
    else if (a & 2) v = (uint32_t)d * m / 2;
    else if ((a & 4) || (r && r >= t)) v = (uint32_t)d * m;
    else if (!r) v = d;
    else v = (uint32_t)d * m * r / t;
    return v > 127 ? 127 : v ? (uint8_t)v : 1;
}
static void check_units(void) {
    static const uint16_t edge[] = {0, 1, 2, 3, 4, 126, 127, 128, 999, 1000};
    uint32_t seed = 0x7351a824;
    for (unsigned i = 0; i < 200000; ++i) {
        uint16_t v[4];
        for (unsigned j = 0; j < 4; ++j) {
            seed = seed * 1664525u + 1013904223u;
            v[j] = i < 10000 ? edge[(i / (j == 0 ? 1 : j == 1 ? 10 : j == 2 ? 100 : 1000)) % 10] : (uint16_t)(seed % 1001);
        }
        for (acceleration = 0; acceleration < 8; ++acceleration)
            assert(unit(v[0], v[1], v[2], v[3]) == oracle(v[0], v[1], v[2], v[3], acceleration));
    }
    acceleration = 0;
}
int main(void) {
    check_units();
    mousekey_on(0xd0); mousekey_send(); assert(last.x == 8 && sent == 1);
    tick(10); assert(sent == 1); tick(11); assert(sent == 2 && last.x == 2);
    tick(31); assert(sent == 2); tick(32); assert(sent == 3 && last.x == 5);
    mousekey_on(0xdd); tick(53); assert(last.x == 20);
    mousekey_on(0xde); tick(74); assert(last.x == 20);
    mousekey_off(0xdd); tick(95); assert(last.x == 40);
    mousekey_off(0xde); mousekey_on(0xdf); tick(116); assert(last.x == 80);
    mousekey_off(0xdf); mousekey_off(0xd0);
    now = 65530; mousekey_on(0xd9); mousekey_send(); assert(last.v == 1);
    tick(5); assert(last.v == 1 && wheel_repeat == 1);
    values[2]=1000; values[3]=1000; values[4]=1000;
    assert(unit(1000,1000,999,1000) == 127);
    assert(unit(1000,1000,1,1000) == 127);
    assert(unit(0,0,0,0) == 1);
    assert(unit(0,0,1,0) == 1);
    values[5]=10000; values[6]=10000; values[7]=1000; values[8]=1000;
    mousekey_clear(); mousekey_send(); now=100; mousekey_on(0xd9); mousekey_send();
    unsigned before=sent; tick(10100); assert(sent==before); tick(10101); assert(sent==before+1);
    mousekey_on(0xd1); mousekey_send(); assert(last.buttons==1); ready=false;
    mousekey_off(0xd1); mousekey_send(); ready=true; tick(10102); assert(last.buttons==0);
    puts("PASS: settings Mouse Keys timing, acceleration, limits, wrap, retry");
}
