#!/usr/bin/env python3
"""Offline C52 overlapping Combo and Tap Dance expiry during macro dispatch."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from backlight_tests import physical_model as pm, tap

ROOT = Path(__file__).resolve().parents[2]


def validate_private_symbols(fw, build):
    """Require the loader's private symbols to match their relocated definitions."""
    symbols = (('ak820_combo', '_held', 'iram'),
               ('ak820_combo', '_prefix', 'xram'),
               ('ak820_tap_dance', '_td_count', 'iram'),
               ('ak820_tap_dance', '_td_wait', 'xram'))
    for module, name, space in symbols:
        listing = (build / 'dce' / (module + '.rst')).read_text()
        matches = re.findall(r'^\s*([0-9A-F]{6})\s+\d+\s+' + re.escape(name) + r':\s*$', listing, re.M)
        if len(matches) != 1:
            raise ValueError(f'Expected one relocated definition of {name} in {module}.rst')
        address = int(matches[0], 16)
        if (fw.symbols.get(name) != address or fw.symbol_spaces.get(name) != space
                or fw.symbol_sizes.get(name, 0) < (2 if name == '_td_wait' else 1)
                or address < 0 or address + (2 if name == '_td_wait' else 1) > (256 if space == 'iram' else 65536)):
            raise ValueError(f'Invalid relocated symbol {name} in {module}.rst')


def run(build, sim, output, enabled=True):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError('Choose an empty output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    validate_private_symbols(fw, build)
    results = []
    if enabled:
        a, b, c, dance, ordinary = sorted(pm.VALID)[:5]
        empty = tap.packet()
        for order in ('dance-first', 'combo-first', 'combo-dance-key'):
            t = pm.Physical(fw, order)
            for pos, key in ((a, 4), (b, 5), (c, 6), (dance, 0x5700), (ordinary, 7)):
                t.map(pos, key)
            rows = bytearray(80)
            rows[:20] = bytes((4, 0, 5, 0, 0, 0, 0, 0, 0, 0x77,
                               4, 0, 5, 0, 6, 0, 0, 0, 9, 0))
            t.commands += [tap.linked.memory('rom', 0xdd58, rows)] + fw.call('_ak820_combo_reload')
            term = 39 if order == 'dance-first' else 37
            dance_key = 10 if order == 'combo-dance-key' else 0x7700
            fixture = b''.join(x.to_bytes(2, 'little') for x in (dance_key,) * 4 + (term,))
            t.commands.append(tap.linked.memory('rom', 0xddc4, fixture))
            t.load_macro([1, 5, 4, 0x78, 1, 1, 29])
            t.commands += fw.write('_rgb_matrix_config', [5, 73, 125, 80, 96, 255, 0, 0])

            def event(pos, down, ms):
                t.commands.extend(fw.write('_timer_count', list(ms.to_bytes(4, 'little'))))
                t.event(pos, down, ms)

            def tick(ms):
                t.commands.extend(fw.write('_timer_count', list(ms.to_bytes(4, 'little'))))
                t.tick(ms)

            def rgb(label, value):
                t.check_memory(label, '_rgb_matrix_config', 3, [value])

            if order == 'dance-first':
                event(dance, 1, 65520); event(dance, 0, 65520); rgb('dance-pending', 80)
                event(a, 1, 65520); rgb('dance-interrupted-by-a', 96)
                t.check_memory('a-event', '_action_exec_PARM_1', 0, [a[1], a[0], 0xf0, 0xff, 1, 1])
                event(b, 1, 65521); rgb('combo-pending', 96); t.check('combo-pending', empty)
                tick(23); rgb('before-expiry', 96)
                event(ordinary, 1, 24); rgb('combo-expired', 112); t.check('ordinary-down', tap.packet(0, 7))
            else:
                event(a, 1, 65520); event(b, 1, 65521); rgb('combo-pending', 80)
                event(dance, 1, 65522); rgb('combo-interrupted-by-dance', 80)
                t.check_memory('held-overlap', '_held', 0, [2])
                t.check_memory('prefix-overlap', '_prefix', 0, [2])
                t.check_memory('dance-count-overlap', '_td_count', 0, [1])
                t.check_memory('dance-wait-overlap', '_td_wait', 0, [0xc4, 0x07])
                t.check_memory('dance-event', '_action_exec_PARM_1', 0, [dance[1], dance[0], 0xf2, 0xff, 1, 1])
                event(dance, 0, 65523); tick(23); rgb('dance-before-expiry', 80)
                event(ordinary, 1, 24); rgb('dance-expired', 96); t.check('ordinary-down', tap.packet(0, 7))
                t.check_memory('dance-finished', '_td_count', 0, [0])
            t.check_memory('ordinary-event', '_action_exec_PARM_1', 0, [ordinary[1], ordinary[0], 24, 0, 1, 1])
            event(ordinary, 0, 25); event(a, 0, 26); event(b, 0, 27); t.check('released', empty)
            result = t.run()
            expected = ([tap.packet(0, 10), empty] if order == 'combo-dance-key' else [])
            expected += [tap.packet(0, 29), empty] * (2 if order == 'dance-first' else 1)
            expected += [tap.packet(0, 7), empty]
            result['expected_hid_send_trace'] = expected
            result['pass'] = bool(result.pop('pass_') and result['hid_send_trace'] == expected)
            results.append(result)
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Offline linked C52 with injected events and ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence',
               'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'sim', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--enabled', action='store_true')
    args = parser.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print(json.dumps({'pass': result['pass'], 'cases': len(result['tests']),
                      'failed': [r['name'] for r in result['tests'] if not r['pass']]}))
    raise SystemExit(not result['pass'])
