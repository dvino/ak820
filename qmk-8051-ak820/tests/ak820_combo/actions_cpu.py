#!/usr/bin/env python3
"""Compare the Combo and Tap Dance validators with portable C on C52."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdcc', type=Path, required=True)
    parser.add_argument('--simulator', type=Path, required=True)
    args = parser.parse_args()
    source = (ROOT / 'keyboards/ajazz/ak820/ak820_combo.c').read_text()
    start = source.index('ak820_predicate_t ak820_output_valid(')
    stop = source.index('\n#endif\n\nvoid ak820_combo_cancel', start)
    assembly, portable = source[start:stop].split('\n#else\n')
    portable = portable.replace('ak820_output_valid', 'reference_output').replace(
        'ak820_combo_valid', 'reference_combo')
    fixture = r'''
#include <stdint.h>
#include <stdbool.h>
typedef __bit ak820_predicate_t;
typedef __bit ak820_combo_result_t;
typedef struct { uint16_t input[4], output; } vial_combo_entry_t;
#define AK820_STATE_MEM __xdata
#define COMBO_INPUT_BYTE(k) (((k) >= 4 && (k) <= 194) || ((k) >= 205 && (k) <= 223))
''' + assembly + portable + r'''
static vial_combo_entry_t row;
__xdata volatile uint8_t result[4];
void finished(void) __naked { __asm ret __endasm; }
void main(void) {
    for (uint8_t i = 0; i < 4; ++i) row.input[i] = 4 + i;
    for (uint8_t column = 0; column < 5; ++column) {
        uint16_t code = 0;
        result[0] = column;
        do {
            if (column == 4) row.output = code;
            else row.input[column] = code;
            bool wanted = reference_combo(&row);
            if (ak820_combo_valid(&row) != wanted) {
                result[1] = code; result[2] = code >> 8; result[3] = wanted;
                goto end;
            }
        } while (++code);
        if (column < 4) row.input[column] = 4 + column;
    }
    result[0] = 0xa5;
end:
    finished();
    for (;;) {}
}
'''
    with tempfile.TemporaryDirectory(prefix='ak820-actions-cpu-') as tmp:
        path = Path(tmp)
        (path / 'test.c').write_text(fixture)
        subprocess.run([str(args.sdcc.resolve()), '-mmcs51', '--model-large', '--opt-code-size',
                        'test.c', '-o', 'test.ihx'], cwd=path, check=True)
        mapping = (path / 'test.map').read_text()
        def address(name):
            hits = re.findall(r'^\s*(?:C:|D:)?\s*([0-9A-Fa-f]+)\s+_' + name + r'\s', mapping, re.M)
            if len(hits) != 1:
                raise ValueError(f'Cannot bind {name} to the test image')
            return int(hits[0], 16)
        result = address('result')
        commands = f'run 0 {address("finished"):#x}\ndump xram {result:#x} {result+3:#x} 16\nquit\n'
        run = subprocess.run([str(args.simulator.resolve()), '-t', 'C52', '-b', '-c', '-', 'test.ihx'],
                             cwd=path, input=commands, capture_output=True, text=True, timeout=180, check=True)
        if ('Stack overflow' in run.stdout or
                not re.search(r'^0x0*' + f'{result:x}' + r'\s+a5 00 00 00 ', run.stdout, re.M)):
            raise ValueError('Validation mismatch (column, low byte, high byte, expected)\n' + run.stdout[-1200:])
    print('PASS 5 × 65,536 C52 cases across all four input positions and the shared output')


if __name__ == '__main__':
    main()
