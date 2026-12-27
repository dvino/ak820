#!/usr/bin/env python3
"""Exhaustively check production source IDs and cache-slot isolation on host."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
src = (root / 'keyboards/ajazz/ak820/ak820_tapping.c').read_text()
start = src.index('uint8_t ak820_source_id(uint16_t position) {')
end = src.index('\n#    define source_of', start)
body = src[start:end]
program = '''#include <stdint.h>
#include <assert.h>
#define MATRIX_ROWS 16
#define MATRIX_COLS 8
#define NUM_ENCODERS 1
#define KEYLOC_ENCODER_CW 0xFD
#define KEYLOC_ENCODER_CCW 0xFC
#define NONE 255
''' + body + '''
int main(void) {
    uint16_t cache[130] = {0};
    unsigned seen[130] = {0};
    for (unsigned p = 0; p < 65536; ++p) {
        unsigned row = p >> 8, col = p & 255;
        unsigned expected = 255;
        if (row < 16 && col < 8) expected = row * 8 + col;
        else if (col == 0 && row == 0xfd) expected = 128;
        else if (col == 0 && row == 0xfc) expected = 129;
        unsigned actual = ak820_source_id(p);
        assert(actual == expected);
        if (actual != 255) { ++seen[actual]; cache[actual] = p + 1; }
    }
    for (unsigned i = 0; i < 130; ++i) assert(seen[i] == 1 && cache[i]);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as td:
    source = Path(td) / 'source.c'
    executable = Path(td) / 'test'
    source.write_text(program)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined', str(source), '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
print('PASS: all 65536 positions, 128 matrix slots and both encoder directions')
