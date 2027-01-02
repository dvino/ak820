#!/usr/bin/env python3
"""The keyboard copy length must survive a nested override release."""
from hashlib import sha256
from pathlib import Path
import argparse
import json

from override_tests import ko, tap


def run(build, sim, output, enabled):
    output.mkdir(parents=True, exist_ok=False)
    fw = tap.linked.Firmware(build, sim, output)
    tests = []
    (last,) = [name for name in fw.symbols if name.startswith('_send_keyboard_report_last_report_')]
    if not enabled or fw.symbol_sizes[last] != 32:
        raise ValueError('This test requires the complete main profile')
    for replacement in (0xa5, 0xa8, 0xc2, 0xcd, 0xd1, 0xdf):
        for nkro in (False, True):
            for restore in (False, True):
                t = ko.Trace(fw, f'copy-span-{replacement:02x}-{int(nkro)}-{int(restore)}')
                t.capture_extra()
                row = ko.row(4, replacement, required=2, suppressed=2, options=0xa7)
                t.commands += [tap.linked.memory('rom', 0xd700 + 0x718, row)]
                t.commands += fw.call('_ak820_key_override_reload')
                t.map((0, 0), 4)
                t.map((0, 1), 0xe1)
                t.commands += fw.write('_keymap_config', [128 if nkro else 0, 0])
                t.commands += fw.write('_keyboard_protocol', [1])
                t.event((0, 1), 1, 80)
                t.event((0, 0), 1, 100)
                t.output('active', 0, [], nkro)
                if nkro:
                    # An ordinary key high in the bitmap must reach the cached report.
                    t.map((0, 2), 0x70)
                    t.event((0, 2), 1, 115)
                    t.commands += [tap.linked.memory('xram', fw.address(last) + 16, [0])]
                else:
                    # Only the first eight bytes can change in 6KRO.
                    t.commands += [tap.linked.memory('xram', fw.address(last) + 8, [0x5a]*24),
                                   tap.linked.memory('xram', t.projected + 8, [0xa5]*24)]
                t.event((0, int(restore)), 0, 120)
                keys = ([4] if restore else []) + ([0x70] if nkro else [])
                t.output('released', 0 if restore else 2, keys, nkro)
                if nkro:
                    t.check_memory('copied-key', last, 16, [1])
                else:
                    t.check_memory('intact-tail', last, 8, [0x5a]*24)
                t.check_memory('unchanged-config', '_keymap_config', 0, [128 if nkro else 0, 0])
                t.event((0, int(not restore)), 0, 125)
                if nkro:
                    t.event((0, 2), 0, 130)
                t.output('empty', 0, [], nkro)
                r = t.run()
                r['pass'] = r.pop('pass_')
                tests.append(r)
    payload = {'pass': all(t['pass'] for t in tests), 'enabled': enabled,
               'image_sha256': sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': sha256(sim.read_bytes()).hexdigest(), 'tests': tests,
               'scope': 'C52 simulator with ROM fixtures and cache sentinels. No hardware.'}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'sim', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--enabled', action='store_true')
    args = parser.parse_args()
    result = run(args.build.resolve(), args.sim.resolve(), args.output.resolve(), args.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
