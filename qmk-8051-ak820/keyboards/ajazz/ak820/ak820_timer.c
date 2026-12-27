// SPDX-License-Identifier: GPL-2.0-or-later
#include "timer.h"
#include "ch555.h"
#pragma nooverlay

volatile uint32_t timer_count;

static void timer_reload(void) {
    // Match the OEM clock divider. 32 MHz / 12 / 1000 -> 1 ms nominal.
    const uint16_t reload = (uint16_t)(0u - (F_CPU / 12u / 1000u));
    TL0 = (uint8_t)reload;
    TH0 = (uint8_t)(reload >> 8);
}

void timer_init(void) {
    EA = 0;
    timer_count = 0;
    T2MOD &= (uint8_t)~bT0_CLK;
    TMOD = (TMOD & 0xF0) | 0x01;
    timer_reload();
    TF0 = 0;
    ET0 = 1;
    TR0 = 1;
    EA = 1;
}

// The immutable OEM wrapper at 0x18A4 saves all registers and executes RETI.
// This callback MUST end in RET, not an SDCC __interrupt epilogue.
void ak820_timer_irq(void) {
    timer_reload();
    ++timer_count;
}

void timer_clear(void) { __critical { timer_count = 0; } }
/* SDCC returns a 32-bit value in A:B:DPH:DPL. Both readers preserve R0..R7.
 * JBC saves and disables EA atomically. The intervening instructions leave
 * carry alone. Restore EA once all four bytes have been captured. */
uint32_t timer_read32(void) __naked {
    __asm
        mov dptr,#_timer_count
        setb c
        jbc _EA,00001$
        clr c
    00001$:
        movx a,@dptr
        push acc
        inc dptr
        movx a,@dptr
        push acc
        inc dptr
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov _EA,c
        pop dph
        pop dpl
        ret
    __endasm;
}
uint16_t timer_read(void) { return (uint16_t)timer_read32(); }

/* Both widths use the low word of the same unsigned subtraction. R4..R7
 * are caller-saved for elapsed(), preserved by timer_read32(). */
uint32_t timer_elapsed32(uint32_t last) __naked {
    last;
    __asm
        mov r4,dpl
        mov r5,dph
        mov r6,b
        mov r7,a
        lcall _timer_read32
        clr c
        xch a,dpl
        subb a,r4
        xch a,dpl
        xch a,dph
        subb a,r5
        xch a,dph
        xch a,b
        subb a,r6
        xch a,b
        subb a,r7
        ret
    __endasm;
}
uint16_t timer_elapsed(uint16_t last) __naked {
    last;
    __asm
        clr a
        mov b,a
        ljmp _timer_elapsed32
    __endasm;
}
