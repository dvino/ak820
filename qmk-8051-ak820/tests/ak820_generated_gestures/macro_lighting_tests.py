#!/usr/bin/env python3
"""Check Vial's native TAP/DOWN/UP interpreter on the actual lighting handlers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from backlight_tests import changed, physical_model, tap


def encode(op, key):
    # A zero byte terminates a macro. FFxx encodes the value xx00.
    assert 0x7800 <= key <= 0x78ff
    return [1, op, key & 255, 0x78] if key & 255 else [1, op, 0x78, 0xff]


def run(build, sim, output, enabled):
    output.mkdir(parents=True, exist_ok=False)
    fw = tap.linked.Firmware(build, sim, output)
    tests = []
    for key in (*range(0x7800, 0x7807), *range(0x7820, 0x782e), 0x7807, 0x781f):
        for ops in ((5,), (6,), (7,), (6, 7)):
            for mode in (2, 4):
                name = 'macro-%04x-%s-%d' % (key, ''.join(map(str, ops)), mode)
                t = physical_model.Physical(fw, name)
                cfg = [(0 if key == 0x7800 else 1) | (mode << 2), 73, 125, 80, 96, 255, 0, 0]
                t.commands += fw.write('_rgb_matrix_config', cfg)
                t.check_memory('before', '_rgb_matrix_config', 0, cfg)
                t.macro([b for op in ops for b in encode(op, key)])
                active = 5 in ops or (6 if key < 0x7820 else 7) in ops
                out = changed(cfg, key) if active and (key >= 0x7820 or enabled) else cfg
                t.check_memory('after', '_rgb_matrix_config', 0, out)
                t.check('report', tap.packet())
                case = t.run()
                case['pass'] = case.pop('pass_') and case['hid_send_trace'] == []
                tests.append(case)
    report = dict(enabled=bool(enabled), image_sha256=sha256(fw.image.read_bytes()).hexdigest(),
                  map_sha256=sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
                  s51_sha256=sha256(sim.read_bytes()).hexdigest(), physical_device_commands=0,
                  hardware_validated=False, tests=tests)
    failed = [row['name'] for row in tests if not row['pass']]
    report['pass'] = not failed
    (output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'pass': report['pass'], 'cases': len(tests), 'failed': failed}))
    return not failed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'sim', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--enabled', action='store_true')
    a = parser.parse_args()
    raise SystemExit(0 if run(a.build.resolve(), a.sim.resolve(), a.output.resolve(), a.enabled) else 1)
