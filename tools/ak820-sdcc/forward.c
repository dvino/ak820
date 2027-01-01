/* Exercise MCS51 code generation independently of the AK820 optimizer. */
typedef unsigned char u8;
typedef signed char i8;
typedef unsigned int u16;
typedef unsigned short int word;

volatile __xdata __at (0x7000) u8 result[2];
volatile __xdata u8 varying;
__xdata __at (0x7100) u8 fixed;
__xdata u8 byte;

u16 copy16(u16 w) { return w ^ 0x8034u; }
int sign8(i8 b) { return (int)b; }

/* SDCC 4.6.0 emits a second word load for this short-int loop. */
u8 check16(word bits) {
    u8 c;
    for (c = 0; bits; c++)
        bits &= bits - 1;
    return c;
}

u8 check8(u8 v) { byte = v; return byte ? 22 : 13; }
u8 twice(u8 b) { varying = b; return varying; }
u8 absolute(u8 b) { fixed = b; return fixed; }
void change(__xdata u8 *p) { *p ^= 66; }
u8 address(u8 b) { change(&b); return b; }
u8 assembly(u8 x) {
    u8 v = x + 23;
    __asm nop __endasm;
    return v;
}
u8 branch(u8 x) {
    u8 v = x + 1;
    if (varying & 1) return v;
    return x;
}

void done(void) {
    result[1] = 0xa5;
    for (;;) {}
}

void main(void) {
    u8 b = 0;
    result[0] = 0;
    do {
        u16 w = ((u16)b << 8) | (u8)~b;
        if (copy16(w) != (w ^ 0x8034u)) result[0] |= 1;
        if (sign8((i8)b) != (b < 128 ? (int)b : (int)b - 256)) result[0] |= 2;
        if (check8(b) != (b ? 22 : 13)) result[0] |= 4;
        if (twice(b) != b || absolute(b) != b) result[0] |= 8;
        if (address(b) != (b ^ 66)) result[0] |= 16;
        if (assembly(b) != (u8)(b + 23)) result[0] |= 32;
        if (branch(b) != (u8)(b + (b & 1))) result[0] |= 64;
    } while (++b);
    if (check16(0) || check16(1) != 1 || check16(0x8000) != 1 ||
        check16(0xff00) != 8 || check16(0xffff) != 16)
        result[0] |= 128;
    result[1] = 0x5a;
    done();
}
