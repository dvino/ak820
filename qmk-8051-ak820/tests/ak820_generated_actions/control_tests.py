#!/usr/bin/env python3
"""Linked C52 Combo AS-control ownership checks, simulator only."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('tap_emitted_control', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tap)


def run(build, sim, output, enabled=True):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    fw = tap.linked.Firmware(build, sim, output, auto_shift=True)
    if max(fw.code) >= 0xd700:
        raise ValueError('Linked code overlaps simulator fixture ROM')
    a, b, d = (1, 3), (6, 4), (1, 2)
    empty, shifted = tap.packet(), tap.packet(2, 7)
    results = []
    for name, code, initial, after in [('on', 0x7c13, 96, 97), ('off', 0x7c14, 97, 96), ('toggle', 0x7c15, 96, 97)]:
        for first in (a, b):
            for physical_first in (False, True):
                t = tap.Trace(fw, f'{name}-source-{first == b}-physical-first-{physical_first}')
                t.commands += fw.write('_as_flags', [initial])
                t.map(a, 4); t.map(b, 5); t.map(d, 7)
                t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, [4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8])]
                t.commands += fw.call('_ak820_combo_reload')
                def event(pos, down, time):
                    t.commands.extend(fw.clock(time)); t.event(pos, down, time)
                def tick(time):
                    t.commands.extend(fw.clock(time)); t.tick(time)
                def mem(label, symbol, expected, offset=0):
                    t.check_memory(label, symbol, offset, [expected])
                event(a, 1, 100); event(b, 1, 101)
                mem('control_press', '_as_flags', after)
                mem('control_no_owner', '_as_state', 0)
                # OFF is checked above; enable it using the fixture configuration so
                # the same held-control scenario can exercise a timed physical key.
                if name == 'off': t.commands += fw.write('_as_flags', [97])
                event(d, 1, 110); mem('physical_pending', '_as_state', 1)
                tick(285); t.check('timeout_report', empty)
                mem('timeout_state', '_as_state', 0)
                mem('timeout_wait_release', '_as_last', 0x87)
                mem('timeout_source_blocked', '_ak820_source_state', 2, d[0] * 8 + d[1])
                if physical_first:
                    event(d, 0, 286)
                    mem('physical_released_source', '_ak820_source_state', 0, d[0] * 8 + d[1])
                    mem('physical_released_wait', '_as_last', 7)
                event(first, 0, 287)
                mem('first_combo_flags', '_as_flags', 97)
                event(b if first == a else a, 0, 288)
                mem('last_combo_flags', '_as_flags', 97)
                if not physical_first:
                    mem('held_physical_source', '_ak820_source_state', 2, d[0] * 8 + d[1])
                    mem('held_physical_wait', '_as_last', 0x87)
                    event(d, 0, 289)
                    mem('physical_released_source', '_ak820_source_state', 0, d[0] * 8 + d[1])
                    mem('physical_released_wait', '_as_last', 7)
                tick(500); t.check('final_report', empty)
                mem('final_state', '_as_state', 0); mem('final_last', '_as_last', 0)
                for label, pos in [('a', a), ('b', b), ('d', d)]:
                    mem('final_source_' + label, '_ak820_source_state', 0, pos[0] * 8 + pos[1])
                result = t.run()
                expected = [shifted, tap.packet(2), empty]
                result['expected_hid_send_trace'] = expected
                result['pass'] = result.pop('pass_') and result['hid_send_trace'] == expected
                results.append(result)
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    payload = {'pass': all(r['pass'] for r in results), 'enabled': enabled,
               'image_sha256': sha(fw.image), 'map_sha256': sha(build / 'ajazz_ak820_vial.map'),
               's51_sha256': sha(sim), 'scope': 'linked C52 simulator, synthetic ROM fixtures; no device or interrupt timing', 'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True); p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True); p.add_argument('--enabled', action='store_true')
    args = p.parse_args(); result = run(args.build, args.sim, args.output, args.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
