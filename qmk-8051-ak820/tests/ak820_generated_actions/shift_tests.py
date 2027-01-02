#!/usr/bin/env python3
"""Exact linked Combo/Auto Shift C52 traces; no hardware or flash operations."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('tap_emitted', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tap)


def run(build: Path, sim: Path, output: Path, enabled=True):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    fw = tap.linked.Firmware(Path(build).resolve(), Path(sim).resolve(), output, auto_shift=True)
    if max(fw.code) >= 0xd700:
        raise ValueError('Linked code overlaps simulator fixture ROM')
    a, b, d = (1, 3), (6, 4), (1, 2)
    empty, plain, shifted = tap.packet(), tap.packet(0, 6), tap.packet(2, 6)
    results = []

    def fixture(name):
        t = tap.Trace(fw, name)
        t.commands += fw.write('_as_flags', [33])
        t.map(a, 4); t.map(b, 5); t.map(d, 7)
        # Fixture data in emulator ROM, never a storage command or device write.
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, [4, 0, 5, 0, 0, 0, 0, 0, 6, 0])]
        t.commands += fw.call('_ak820_combo_reload')
        return t

    def event(t, pos, down, time):
        t.commands += fw.clock(time & 0xffffffff)
        t.event(pos, down, time & 0xffff)

    def tick(t, time):
        t.commands += fw.clock(time & 0xffffffff)
        t.tick(time & 0xffff)

    def done(t, expected):
        result = t.run()
        result['expected_hid_send_trace'] = expected
        result['pass'] = result.pop('pass_') and result['hid_send_trace'] == expected
        results.append(result)

    # Both physical sources own the output until the last release. Exercise
    # short and held releases both with and without a timer scan, including wrap.
    for first in (a, b):
        for held in (False, True):
            for scan in (False, True):
                t = fixture('combo-%s-%s-%s' % (first == b, held, scan))
                start = 65500
                event(t, a, 1, start); event(t, b, 1, start + 1)
                t.check('admitted', empty if enabled else plain)
                end = start + (175 if held else 174)
                if scan: tick(t, end)
                t.check('before_release', (shifted if held and scan else empty) if enabled else plain)
                event(t, first, 0, end)
                t.check('first_release', (shifted if held and scan else empty) if enabled else plain)
                event(t, b if first == a else a, 0, end)
                t.check('last_release', empty)
                t.check_memory('as_idle', '_as_state', 0, [0])
                tick(t, end + 200); t.check('no_revival', empty)
                expected = ([shifted, tap.packet(2), empty] if held else [plain, empty]) if enabled else [plain, empty]
                done(t, expected)

    # An unrelated key interrupts a pending output before or at its deadline.
    if enabled:
        for late in (False, True):
            t = fixture('interrupt-' + str(late))
            event(t, a, 1, 100); event(t, b, 1, 101)
            event(t, d, 1, 100 + (175 if late else 174))
            t.check('interrupt', tap.packet(2, 6, 7) if late else empty)
            event(t, b, 0, 280); event(t, a, 0, 281); event(t, d, 0, 282)
            t.check('released', empty); t.check_memory('as_idle', '_as_state', 0, [0])
            tick(t, 500); t.check('no_revival', empty)
            expected = ([shifted, tap.packet(2, 6, 7), tap.packet(2, 0, 7), tap.packet(0, 0, 7), empty] if late else
                        [plain, empty, tap.packet(0, 7), empty])
            done(t, expected)
        for held in (False, True):
            t = fixture('clear-' + str(held))
            event(t, a, 1, 100); event(t, b, 1, 101)
            if held: tick(t, 276)
            t.commands += fw.call('_clear_keyboard')
            t.check('cleared', empty)
            event(t, b, 0, 300); event(t, a, 0, 301); tick(t, 500)
            t.check('no_revival', empty); t.check_memory('as_idle', '_as_state', 0, [0])
            # A fresh physical combo must still acquire and release ownership.
            event(t, a, 1, 600); event(t, b, 1, 601); event(t, b, 0, 610); event(t, a, 0, 611)
            t.check('fresh_release', empty); t.check_memory('fresh_idle', '_as_state', 0, [0])
            done(t, ([shifted, empty] if held else []) + [plain, empty])
    payload = {'pass': all(r['pass'] for r in results), 'enabled': enabled,
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((Path(build) / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(Path(sim).read_bytes()).hexdigest(),
               'scope': 'Generic C52, linked dispatcher and reports, simulator ROM fixture; no device, transport or interrupt timing',
               'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--enabled', action='store_true')
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
