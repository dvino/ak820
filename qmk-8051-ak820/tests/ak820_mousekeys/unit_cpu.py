#!/usr/bin/env python3
"""Exercise the production Mouse Keys unit routine on a simulated 8051."""
import argparse
import itertools
from pathlib import Path
import random
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sdcc', type=Path, required=True)
parser.add_argument('--simulator', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
source = (root / 'keyboards/ajazz/ak820/ak820_mousekey.c').read_text()
start = source.index('static uint8_t unit(uint16_t delta')
end = source.index('\n#else', start)
unit = source[start:end]

def oracle(d, m, r, t, a):
    if a & 1:
        v = d * m // 4
    elif a & 2:
        v = d * m // 2
    elif a & 4 or (r and r >= t):
        v = d * m
    elif not r:
        v = d
    else:
        v = d * m * r // t
    return max(1, min(127, v))

edge = (0, 1, 2, 126, 127, 128, 999, 1000)
cases = random.Random(0x8051).sample(list(itertools.product(edge, repeat=4)), 1024)
cases += [(d, m, r, t) for d, m in [(131, 1000), (132, 993), (128, 1000), (127, 1000), (256, 512), (257, 510)] for r, t in [(1, 1000), (999, 1000), (0, 0), (1, 1)]]
rng = random.Random(0x7351a824)
cases += [tuple(rng.randrange(1001) for _ in range(4)) for _ in range(1000)]
# Store each expected result in CODE to avoid duplicating the arithmetic on the MCU.
rows = ',\n'.join('{' + ','.join(map(str, v)) + ',{' + ','.join(str(oracle(*v, a)) for a in range(8)) + '}}' for v in cases)
program = '''#include <stdint.h>
static uint8_t acceleration;
/* Establish SDCC's bank-zero aliases before the extracted naked function. */
void bank_zero(void) { acceleration = 0; }
''' + unit + '''
typedef struct { uint16_t d,m,r,t; uint8_t expected[8]; } test_case;
static const __code test_case cases[] = {
''' + rows + '''
};
__xdata volatile uint8_t status, got, wanted, badmask;
__xdata volatile uint16_t index_at_failure;
void finished(void) __naked { __asm ret __endasm; }
void main(void) {
    uint16_t i;
    uint8_t a, value;
    for (i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        for (a = 0; a < 8; ++a) {
            acceleration = a;
            value = unit(cases[i].d, cases[i].m, cases[i].r, cases[i].t);
            if (value != cases[i].expected[a] || value < 1 || value > 127) {
                index_at_failure = i; badmask = a; got = value; wanted = cases[i].expected[a];
                status = 0xee; finished(); for (;;) {}
            }
        }
    }
    acceleration = 0;
    status = 0xef;
    __asm
        mov dptr,#_unit_PARM_2
        mov a,#1
        movx @dptr,a
        inc dptr
        clr a
        movx @dptr,a
        mov dptr,#_unit_PARM_3
        mov a,#1
        movx @dptr,a
        inc dptr
        clr a
        movx @dptr,a
        mov dptr,#_unit_PARM_4
        mov a,#1
        movx @dptr,a
        inc dptr
        clr a
        movx @dptr,a
        mov r0,#0x31
        mov r1,#0x38
        mov r2,#0x3f
        mov r3,#0x46
        mov r4,#0x4d
        mov r5,#0x54
        mov r6,#0x5b
        mov r7,#0x62
        mov dptr,#1
        lcall _unit
        cjne r0,#0x31,00090$
        cjne r1,#0x38,00090$
        cjne r2,#0x3f,00090$
        cjne r3,#0x46,00090$
        cjne r4,#0x4d,00090$
        cjne r5,#0x54,00090$
        cjne r6,#0x5b,00090$
        cjne r7,#0x62,00090$
        mov dptr,#_status
        mov a,#0xa5
        movx @dptr,a
    00090$:
    __endasm;
    finished(); for (;;) {}
}
'''
with tempfile.TemporaryDirectory(prefix='ak820-mouse-unit-cpu-') as folder:
    directory = Path(folder)
    fixture = directory / 'fixture.c'
    image = directory / 'fixture.ihx'
    fixture.write_text(program)
    subprocess.run([str(args.sdcc.resolve()), '-mmcs51', '--model-large', '--opt-code-size', str(fixture), '-o', str(image)], check=True)
    mapping = image.with_suffix('.map').read_text()
    def address(name):
        match = re.search(r'^\s*(?:C:|D:)?\s*([0-9A-Fa-f]+)\s+_' + name + r'\s', mapping, re.M)
        if not match:
            raise RuntimeError('missing simulator symbol: ' + name)
        return int(match.group(1), 16)
    names = ('status', 'got', 'wanted', 'badmask', 'index_at_failure')
    commands = f'break 0x{address("finished"):x}\nrun\n' + ''.join(f'dump xram 0x{address(n):x} 0x{address(n)+(1 if n == "index_at_failure" else 0):x}\n' for n in names) + 'quit\n'
    result = subprocess.run([str(args.simulator.resolve()), '-t', '8051', '-c', '-', str(image)], input=commands, text=True, capture_output=True, timeout=120, check=True)
    rows = re.findall(r'^0x[0-9a-fA-F]+\s+((?:[0-9a-fA-F]{2}\s+)+)', result.stdout, re.M)
    data = bytes.fromhex(' '.join(rows))
    if len(data) != 6 or data[0] != 0xa5:
        raise RuntimeError('8051 unit failed or did not finish: ' + repr(data) + '\n' + result.stdout[-3000:] + result.stderr)
print(f'Mouse Keys unit: {len(cases) * 8} simulated 8051 cases passed')
