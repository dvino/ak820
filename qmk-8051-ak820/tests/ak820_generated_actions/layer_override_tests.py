#!/usr/bin/env python3
"""Layer-only override reconciliation on a linked main image in s51."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('layer_ko_linked', ROOT / 'tests/ak820_key_overrides/linked.py')
ko = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ko)
linked = ko.tapping.linked


def run(build, sim, output, enabled=True):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    fw = linked.Firmware(build, sim, output)
    if max(fw.code) >= 0xd700:
        raise ValueError('Image overlaps fixture ROM')
    results = []

    def refs(t, label, code, count):
        if 0xa5 <= code <= 0xc2:
            t.check_memory(label, '_usage_refs', code - 0xa5, [count])
        elif 0xcd <= code <= 0xdf:
            t.check_memory(label, '_mouse_refs', code - 0xcd, [count])
        else:
            t.check_memory(label, '_key_refs', code, [count])

    if enabled:
        for trigger, replacement in ((0xa8, 6), (6, 0xa8), (6, 0xd1)):
            for change in ('hold', 'mo'):
                for route in ('post', 'event'):
                    t = ko.Trace(fw, f'layer-{trigger:02x}-{replacement:02x}-{change}-{route}')
                    t.capture_extra()
                    row = ko.row(trigger, replacement, 2, 2, 0xa7)
                    row[4] = 1  # base only, not the helper's all-layers mask
                    t.commands += [linked.memory('rom', 0xde18, row)] + fw.call('_ak820_key_override_reload')
                    for pos, code in (((0, 0), trigger), ((0, 1), 0xe1), ((0, 2), 0x5221), ((0, 3), 0xd2)):
                        t.map(pos, code)
                    t.event((0, 1), 1, 90); t.event((0, 0), 1, 100)
                    t.output('active', 0, [replacement] if replacement < 0xa5 else [])
                    refs(t, 'active-trigger', trigger, 0)
                    refs(t, 'active-replacement', replacement, 1 if replacement >= 0xa5 else 0)
                    if change == 'hold': t.commands += fw.call('_layer_hold_on', 1)
                    else: t.event((0, 2), 1, 110)
                    t.check('layer-is-one', layer=2)
                    if route == 'event':
                        t.event((0, 3), 1, 111)
                        refs(t, 'event-trigger-before-post', trigger, 1 if trigger >= 0xa5 else 0)
                        refs(t, 'event-replacement-before-post', replacement, 0)
                        t.output('event-before-post', 2, [trigger] if trigger < 0xa5 else [])
                    t.commands += fw.call('_protocol_post_task')
                    t.output('layer-reconciled', 2, [trigger] if trigger < 0xa5 else [])
                    refs(t, 'layer-trigger', trigger, 1 if trigger >= 0xa5 else 0)
                    refs(t, 'layer-replacement', replacement, 0)
                    if route == 'event': t.event((0, 3), 0, 112)
                    if change == 'hold': t.commands += fw.call('_layer_hold_off', 1)
                    else: t.event((0, 2), 0, 113)
                    t.commands += fw.call('_protocol_post_task')
                    t.output('base-no-reactivation', 2, [trigger] if trigger < 0xa5 else [])
                    refs(t, 'base-replacement', replacement, 0)
                    t.event((0, 1), 0, 120); t.event((0, 1), 1, 121)
                    t.output('modifier-reactivates', 0, [replacement] if replacement < 0xa5 else [])
                    refs(t, 'reactivated-trigger', trigger, 0)
                    refs(t, 'reactivated-replacement', replacement, 1 if replacement >= 0xa5 else 0)
                    t.event((0, 0), 0, 130); t.event((0, 1), 0, 131)
                    t.output('clean')
                    refs(t, 'clean-trigger', trigger, 0); refs(t, 'clean-replacement', replacement, 0)
                    refs(t, 'clean-other-mouse', 0xd2, 0)
                    t.check_memory('source-cleared', '_ak820_override_source', 0, [255])
                    r = t.run()
                    expected = ([[4, 0xe2, 0], [4, 0, 0]] if trigger == 0xa8 else
                                [[4, 0xe2, 0], [4, 0, 0], [4, 0xe2, 0], [4, 0, 0]] if replacement == 0xa8 else [])
                    r['expected_extra_callback_trace'] = expected
                    r['pass_'] &= r['extra_callback_trace'] == expected
                    r['pass'] = r.pop('pass_')
                    results.append(r)
    else:
        t = ko.Trace(fw, 'control-keyboard')
        t.map((0, 0), 4); t.event((0, 0), 1, 100); t.event((0, 0), 0, 101); t.output('clean')
        r = t.run(); r['pass'] = r.pop('pass_'); results.append(r)
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Exact linked C52 simulator with ROM fixtures; no hardware, storage durability or IRQ timing',
               'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--enabled', action='store_true')
    a = p.parse_args()
    result = run(a.build, a.sim, a.output, a.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
