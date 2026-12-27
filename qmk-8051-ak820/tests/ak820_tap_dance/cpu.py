#!/usr/bin/env python3
"""Exercise SDCC Tap Dance fallback and nested dispatch on an 8051 simulator.

The offline fixture links production source with stub hooks; it is not a
keyboard firmware image and does not establish IRQ or hardware behavior.
"""
import argparse
import ast
from pathlib import Path
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sdcc', required=True, type=Path)
parser.add_argument('--simulator', required=True, type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
host_tree = ast.parse((root / 'tests/ak820_tap_dance/host.py').read_text())
fixture = next(ast.literal_eval(node.value) for node in host_tree.body
               if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'fixture' for t in node.targets))
fixture = fixture.replace('#define AK820_STATE_MEM\n', '#define AK820_STATE_MEM __xdata\n')
fixture = fixture.replace('vial_tap_dance_entry_t *e', 'vial_tap_dance_entry_t __xdata *e')
source = (root / 'keyboards/ajazz/ak820/ak820_tap_dance.c').read_text()
source = re.sub(r'^#include[^\n]*\n', '', source, flags=re.M)
combo = (root / 'keyboards/ajazz/ak820/ak820_combo.c').read_text()
source = re.search(r'^ak820_predicate_t ak820_output_valid\(uint16_t code\) __naked \{.*?^\}', combo, re.M | re.S).group() + '\n' + source
source = (root / 'keyboards/ajazz/ak820/ak820_predicate.h').read_text().replace('#pragma once', '') + source
cases = r'''
__xdata volatile uint8_t status;
int putchar(int value) { return value; } /* SDCC assert's unused output hook. */
void finished(void) __naked { __asm ret __endasm; }
static void reenter(void) {
    td_slots[1].source = 1; td_slots[1].state = TD_DOWN + 1;
    td_entry = fixture[1]; td_wait = &td_slots[1]; ++td_count; td_map_set(1, 1);
    td_finish(false);
}
static void setup(uint8_t state) {
    ak820_tap_dance_cancel();
    memset(refs, 0, sizeof refs); memset(downs, 0, sizeof downs);
    memset(fixture, 0, sizeof fixture);
    fixture[0].on_tap = 4; fixture[0].on_hold = 5;
    fixture[1].on_tap = 8; fixture[1].on_hold = 9;
    td_entry = fixture[0]; td_slots[0].source = 0; td_slots[0].state = state;
    td_wait = &td_slots[0]; td_count = 1;
}
void main(void) {
    /* Every single/double state, interruption and missing-field combination.
     * Distinct high and low bytes catch partial fallback copies. */
    for (uint8_t mask = 0; mask < 16; ++mask) {
        for (uint8_t down = 0; down < 2; ++down) {
            for (uint8_t n = 1; n <= 2; ++n) {
                for (uint8_t interrupt = 0; interrupt < 2; ++interrupt) {
                    setup(n + TD_DOWN * down);
                    for (uint8_t i = 0; i < 4; ++i)
                        td_store.values[i] = mask & (1u << i) ? 0x104 + 257 * i : 0;
                    uint16_t tap = td_entry.on_tap;
                    uint16_t hold = td_entry.on_hold ? td_entry.on_hold : tap;
                    uint16_t out = !interrupt && down ? hold : tap;
                    uint8_t edges = n * 2;
                    if (n == 2 && !interrupt) {
                        uint16_t alt = down ? td_entry.on_tap_hold : td_entry.on_double_tap;
                        if (alt) { out = alt; edges = 2; }
                    }
                    if (!td_resolve(interrupt) || td_wait || td_count != 1 ||
                        td_work->output != out || td_step != edges ||
                        td_work->state != (n | TD_DONE | TD_DOWN * down)) {
                        status = 10; finished(); for (;;) {}
                    }
                }
            }
        }
    }
    /* Missing double action: emit two tap pulses, requiring extra=true. */
    setup(2); td_finish(false);
    if (downs[4] != 2 || refs[4] != 0) { status = 1; finished(); for (;;) {} }
    /* Present double action: one separate pulse, requiring extra=false. */
    setup(2); td_entry.on_double_tap = 6; td_finish(false);
    if (downs[4] != 0 || downs[6] != 1 || refs[6] != 0) { status = 2; finished(); for (;;) {} }
    /* Nested finish must return through the guard. Outer
       work is already committed; nested pending work must survive. */
    setup(TD_DOWN + 1); reenter_on_down = true; td_finish(false);
    if (refs[5] != 1 || downs[9] != 0 || td_wait != &td_slots[1]) { status = 3; finished(); for (;;) {} }
    td_finish(false);
    if (refs[9] != 1) { status = 4; finished(); for (;;) {} }
    setup(TD_DOWN + 1); td_time = 65520; td_entry.custom_tapping_term = 200;
    ak820_tap_dance_task(184);
    if (refs[5]) { status = 5; finished(); for (;;) {} }
    ak820_tap_dance_task(185);
    if (!refs[5]) { status = 6; finished(); for (;;) {} }
    setup(2); td_finish(2);
    if (refs[4] || downs[4] != 3 || !td_wait) { status = 7; finished(); for (;;) {} }
    td_finish(3);
    if (refs[4] || downs[4] != 4) { status = 8; finished(); for (;;) {} }
    td_finish(false);
    if (td_wait || refs[4] || downs[4] != 4) { status = 9; finished(); for (;;) {} }
    status = 0xa5; finished(); for (;;) {}
}
'''
with tempfile.TemporaryDirectory(prefix='ak820-td-cpu-') as folder:
    directory = Path(folder)
    program = directory / 'fixture.c'
    image = directory / 'fixture.ihx'
    program.write_text(fixture + source + cases)
    subprocess.run([str(args.sdcc.resolve()), '--std-c11', '-mmcs51', '--model-large', '--opt-code-size',
                    str(program), '-o', str(image)], check=True)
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
    data = bytes.fromhex(' '.join(rows))
    if data != b'\xa5':
        raise RuntimeError('8051 Tap Dance fixture failed or did not finish: ' + result.stdout[-2000:] + result.stderr)
print('Tap Dance SDCC fallback, nested dispatch, timing and repeated taps passed')
