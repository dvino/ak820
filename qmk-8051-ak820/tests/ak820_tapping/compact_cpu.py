#!/usr/bin/env python3
"""Exercise extracted production source decoder and VIA layout byte on SDCC 8051.

This is an isolated ABI fixture, not a linked keyboard or IRQ/hardware test.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sdcc', type=Path, required=True)
parser.add_argument('--simulator', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
tapping = (root / 'keyboards/ajazz/ak820/ak820_tapping.c').read_text()
start = tapping.rindex('#ifdef __SDCC_mcs51', 0, tapping.index('_Static_assert(MATRIX_ROWS == 16 && MATRIX_COLS == 8 && NUM_ENCODERS == 1, "source geometry")'))
end = tapping.index('\n#endif', tapping.index('uint8_t ak820_tapping_source(keypos_t key)', start)) + len('\n#endif')
decoder = tapping[start:end]
via = (root / 'quantum/via.c').read_text()
start = via.index('                    _Static_assert(VIA_EEPROM_LAYOUT_OPTIONS_SIZE == 1', via.index('case id_set_keyboard_value:'))
end = via.index('\n#else', start)
assembly = via[start:end]
program = r'''
#include <stdint.h>
#include <stddef.h>
#define VIA_EEPROM_LAYOUT_OPTIONS_SIZE 1
#define MATRIX_ROWS 16
#define MATRIX_COLS 8
#define NUM_ENCODERS 1
#define KEYLOC_ENCODER_CW 253
#define KEYLOC_ENCODER_CCW 252
#define NONE 255
#define AK820_STATE_MEM __xdata
#define AK820_COMPACT_ONESHOT
/* keypos_t field order matches keyboard.h */
typedef struct { uint8_t col; uint8_t row; } keypos_t;
''' + decoder + r'''
__xdata volatile uint8_t status;
__xdata uint8_t command_data[5];
__xdata uint32_t observed;
static void via_set_layout_options(uint32_t value) { observed = value; }
static void decode_packet(void) {
''' + assembly + r'''
}
void finished(void) __naked { __asm ret __endasm; }
void main(void) {
    __xdata keypos_t key;
    uint8_t i;
    uint16_t pos = 0;
    do {
        uint8_t expected = 255;
        key.row = pos >> 8; key.col = (uint8_t)pos;
        if (key.row < 16 && key.col < 8) expected = key.row * 8 + key.col;
        else if (key.col == 0 && key.row == 253) expected = 128;
        else if (key.col == 0 && key.row == 252) expected = 129;
        if (ak820_source_id(pos) != expected || ak820_tapping_source_ptr(&key) != expected ||
            ak820_tapping_source(key) != expected) {
            status = 1; finished(); for (;;) {}
        }
    } while (++pos);
    command_data[1]=0x12; command_data[2]=0x34; command_data[3]=0x56; command_data[4]=0x78;
    decode_packet();
    if (observed != 0x78UL) { status=2; finished(); for (;;) {} }
    command_data[1]=0xa5; command_data[2]=0x5a; command_data[3]=0xff; command_data[4]=0x78;
    decode_packet();
    if (observed != 0x78UL) { status=3; finished(); for (;;) {} }
    for (i=0; i<32; ++i) {
        uint32_t value = (uint32_t)1 << i;
        command_data[1]=value >> 24; command_data[2]=value >> 16;
        command_data[3]=value >> 8; command_data[4]=value;
        decode_packet();
        if (observed != (uint8_t)value) { status=4; finished(); for (;;) {} }
    }
    status=0xa5; finished(); for (;;) {}
}
'''
with tempfile.TemporaryDirectory(prefix='ak820-compact-cpu-') as folder:
    directory = Path(folder)
    source = directory / 'fixture.c'
    image = directory / 'fixture.ihx'
    source.write_text(program)
    subprocess.run([str(args.sdcc.resolve()), '--std-c11', '-mmcs51', '--model-large',
                    '--opt-code-size', str(source), '-o', str(image)], check=True)
    mapping = image.with_suffix('.map').read_text()
    def address(name):
        match = re.search(r'^\s*(?:C:|D:)?\s*([0-9A-Fa-f]+)\s+_' + name + r'\s', mapping, re.M)
        if not match:
            raise ValueError('missing simulator symbol: ' + name)
        return int(match.group(1), 16)
    commands = f'break 0x{address("finished"):x}\nrun\ndump xram 0x{address("status"):x} 0x{address("status"):x}\nquit\n'
    result = subprocess.run([str(args.simulator.resolve()), '-t', '8051', '-c', '-', str(image)],
                            input=commands, text=True, capture_output=True, timeout=120, check=True)
    rows = re.findall(r'^0x[0-9a-fA-F]+\s+((?:[0-9a-fA-F]{2}\s+)+)', result.stdout, re.M)
    if bytes.fromhex(' '.join(rows)) != b'\xa5':
        raise RuntimeError('8051 compact ABI fixture failed: ' + result.stdout[-2000:] + result.stderr)
print('Compact source pointer/by-value and one-byte VIA layout field: 8051 fixture passed')
