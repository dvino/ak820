/* Exercise first-argument allocation across distinct live ranges. */
typedef unsigned char u8;
typedef unsigned int u16;
volatile __xdata __at (0x7000) u8 result[2];
volatile __xdata u16 input[5];
volatile __xdata u8 mode;

u16 combine(u16 value, u16 mask) { return value ^ mask; }
u16 promote(signed char value) { return (int)value; }
u16 transform(u16 value) { return value ^ 0x8034u; }
u8 observable(volatile u8 value) { return value + value; }
u8 guarded(u8 value) {
    __asm nop __endasm;
    return value + 1;
}
void change(__xdata u8 *ptr) { *ptr ^= 0x5a; }
u8 escaped(u8 value) { change(&value); return value; }

u16 pressure(u16 value) {
    u16 a = input[0], b = input[1], c = input[2], d = input[3], e = input[4];
    return (value ^ a) + b + c + d + e;
}

u16 branch(u16 value) {
    u16 x = value ^ 0x41b3u;
    if (mode) return x + 1;
    return x - 1;
}

u16 cross_call(u16 value) {
    u16 other = transform(input[1]);
    return value + other;
}

/* Shape of the Direct status calculation, including a clobbering call. */
u8 suspended(void) { return mode & 128; }
u8 flags(void) {
    return ((mode & 3) ? 1 : 0) | ((mode >> 2) == 5 ? 2 : 0) | (suspended() ? 4 : 0);
}

void done(void) {
    result[1] = 0xa5;
    for (;;) {}
}

void main(void) {
    u8 n = 0;
    input[0] = 0xff00;
    input[1] = 0x8001;
    input[2] = 0x0123;
    input[3] = 0x4567;
    input[4] = 0x89ab;
    result[0] = 0;
    do {
        u16 value = ((u16)n << 8) | (u8)~n;
        mode = n & 1;
        if (combine(value, 0x5115u) != (value ^ 0x5115u)) result[0] |= 1;
        if (promote((signed char)n) != (n < 128 ? (u16)n : 0xff00u + n)) result[0] |= 2;
        if (observable(n) != (u8)(n + n)) result[0] |= 4;
        if (guarded(n) != (u8)(n + 1)) result[0] |= 8;
        if (escaped(n) != (n ^ 0x5a)) result[0] |= 16;
        if (pressure(value) != (u16)((value ^ 0xff00u) + 0x5036u)) result[0] |= 32;
        if (branch(value) != (u16)((value ^ 0x41b3u) + ((n & 1) ? 1 : -1))) result[0] |= 64;
        if (cross_call(value) != (u16)(value + 0x35u)) result[0] |= 128;
        mode = n;
        if (flags() != (u8)((n % 4 != 0) + 2 * (n >= 20 && n <= 23) + 4 * (n >= 128))) {
            result[1] = 0xff;
            done();
        }
    } while (++n);
    result[1] = 0x5a;
    done();
}
