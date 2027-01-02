#!/usr/bin/env python3
"""Exact linked C52 mouse/override tests; simulator fixtures only."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('mouse_ko_linked', ROOT / 'tests/ak820_key_overrides/linked.py')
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

    def finish(t):
        # A keyboard event ensures the inherited outgoing pointer check is meaningful.
        t.map((4, 0), 4)
        t.event((4, 0), 1, 2000)
        t.event((4, 0), 0, 2001)
        r = t.run()
        r['pass'] = r.pop('pass_')
        results.append(r)

    def refs(t, label, code, count):
        t.check_memory(label, '_mouse_refs', code - 0xcd, [count])

    def state(t, label, code, held):
        if code < 0xd1:
            symbol, mask = '_directions', 1 << (code - 0xcd)
        elif code < 0xd9:
            symbol, mask = '_buttons', 1 << (code - 0xd1)
        elif code < 0xdd:
            symbol, mask = '_directions', 16 << (code - 0xd9)
        else:
            symbol, mask = '_acceleration', 1 << (code - 0xdd)
        t.check_memory(label, symbol, 0, [mask if held else 0])

    def fixture(name, trigger, replacement, options=0xa7):
        t = ko.Trace(fw, name)
        t.commands += [linked.memory('rom', 0xde18, ko.row(trigger, replacement, 2, 2, options))]
        t.commands += fw.call('_ak820_key_override_reload')
        t.map((0, 0), trigger)
        t.map((0, 1), 0xe1)
        t.map((0, 2), replacement)
        return t

    # Validate each endpoint independently through the linked storage getter.
    t = ko.Trace(fw, 'domain')
    for code in list(range(0xa5, 0xc3)) + list(range(0xcd, 0xe0)):
        for endpoint in ('trigger', 'replacement'):
            data = ko.row(code if endpoint == 'trigger' else 4,
                          code if endpoint == 'replacement' else 5)
            t.commands += [linked.memory('rom', 0xde18, data), linked.memory('xram', 0x2400, [0xa5] * 10)]
            t.commands += fw.write('_dynamic_keymap_get_key_override_PARM_2', [0, 0x24, 0])
            t.commands += fw.call('_dynamic_keymap_get_key_override', 0)
            ko.memory_check(t, f'{endpoint}-{code:02x}', 0x2400, data if enabled else [0] * 10)
    finish(t)

    # Independent physical owners, all directions, buttons, wheels and speeds.
    for code in range(0xcd, 0xe0):
        t = ko.Trace(fw, f'physical-{code:02x}')
        t.map((0, 0), code); t.map((0, 1), code)
        t.event((0, 0), 1, 100); refs(t, 'first', code, 1); state(t, 'first-state', code, True)
        if 0xd1 <= code <= 0xd8:
            offset = 40 if fw.compiled_feature('nkro') else 8
            t.check_memory('button-report', '_input_snapshot', offset, [2, 1 << (code - 0xd1), 0, 0, 0, 0])
        t.event((0, 1), 1, 110); refs(t, 'both', code, 2)
        t.event((0, 0), 0, 120); refs(t, 'remaining', code, 1); state(t, 'remaining-state', code, True)
        t.event((0, 1), 0, 130); refs(t, 'released', code, 0); state(t, 'released-state', code, False)
        finish(t)

    if enabled:
        # An override owns a real mouse reference, just like a physical key.
        for code in range(0xcd, 0xe0):
            for first in ('physical', 'override'):
                for release in ('physical', 'override'):
                    t = fixture(f'overlap-{code:02x}-{first}-{release}', 6, code)
                    t.event((0, 1), 1, 90)
                    if first == 'physical': t.event((0, 2), 1, 95)
                    t.event((0, 0), 1, 100)
                    if first == 'override': t.event((0, 2), 1, 105)
                    refs(t, 'both', code, 2); state(t, 'both-state', code, True)
                    pos = (0, 2) if release == 'physical' else (0, 0)
                    other = (0, 0) if release == 'physical' else (0, 2)
                    t.event(pos, 0, 110); refs(t, 'one', code, 1); state(t, 'one-state', code, True)
                    t.event(other, 0, 120); refs(t, 'none', code, 0); state(t, 'none-state', code, False)
                    t.event((0, 1), 0, 130); finish(t)
            # Mouse trigger goes away while replacement is active, then returns.
            t = fixture(f'trigger-modifier-{code:02x}', code, 6)
            t.event((0, 0), 1, 100); refs(t, 'trigger', code, 1)
            t.event((0, 1), 1, 110); refs(t, 'suppressed', code, 0); t.output('replacement', 0, [6])
            t.event((0, 1), 0, 120); refs(t, 'restored', code, 1); t.output('restored-keyboard', 0, [])
            t.event((0, 0), 0, 130); refs(t, 'clean', code, 0); finish(t)
        # Cross-category triggers, including media and mouse-to-mouse.
        for trigger, replacement in ((0xa5, 0xd1), (0xa8, 0xd9),
                                     (0xd1, 0xa5), (0xd9, 0xa8),
                                     (0xcd, 0xd0)):
            t = fixture(f'cross-{trigger:02x}-{replacement:02x}', trigger, replacement)
            t.event((0, 0), 1, 100)
            if trigger >= 0xcd: refs(t, 'trigger-held', trigger, 1)
            t.event((0, 1), 1, 110)
            if trigger >= 0xcd: refs(t, 'trigger-suppressed', trigger, 0)
            if replacement >= 0xcd: refs(t, 'replacement-active', replacement, 1)
            t.event((0, 1), 0, 120)
            if trigger >= 0xcd: refs(t, 'trigger-restored', trigger, 1)
            if replacement >= 0xcd: refs(t, 'replacement-released', replacement, 0)
            t.event((0, 0), 0, 130)
            if trigger >= 0xcd: refs(t, 'trigger-clean', trigger, 0)
            finish(t)

        # Option bit 4 hides a trigger after the active override is removed.
        t = fixture('hidden-trigger', 0xd1, 6, options=0xb7)
        t.event((0, 0), 1, 100); refs(t, 'trigger', 0xd1, 1)
        t.event((0, 1), 1, 110); refs(t, 'suppressed', 0xd1, 0)
        t.event((0, 1), 0, 120); refs(t, 'hidden', 0xd1, 0)
        t.event((0, 0), 0, 130); refs(t, 'released', 0xd1, 0); finish(t)

        # Restrict the fixture to base layer; sync on layer transition.
        t = ko.Trace(fw, 'layer-change')
        data = ko.row(0xd1, 6, 2, 2, 0xa7); data[4] = 1
        t.commands += [linked.memory('rom', 0xde18, data)] + fw.call('_ak820_key_override_reload')
        t.map((0, 0), 0xd1); t.map((0, 1), 0xe1)
        t.event((0, 1), 1, 90); t.event((0, 0), 1, 100)
        refs(t, 'active', 0xd1, 0); t.output('replacement', 0, [6])
        t.commands += fw.call('_layer_hold_on', 1) + fw.call('_send_keyboard_report')
        refs(t, 'layer-restores', 0xd1, 1)
        t.commands += fw.call('_layer_hold_off', 1) + fw.call('_send_keyboard_report')
        refs(t, 'base-still-trigger', 0xd1, 1)
        t.event((0, 1), 0, 115); t.event((0, 1), 1, 116)
        refs(t, 'modifier-edge-reactivates', 0xd1, 0)
        t.event((0, 0), 0, 120); t.event((0, 1), 0, 130)
        refs(t, 'clean', 0xd1, 0); finish(t)

        # Opposed directions remain separately owned while their effective
        # movement cancels; releasing either restores the other direction.
        t = fixture('opposed-directions', 6, 0xd0)
        t.map((0, 3), 0xcf)
        t.event((0, 1), 1, 90); t.event((0, 0), 1, 100); t.event((0, 3), 1, 110)
        refs(t, 'right', 0xd0, 1); refs(t, 'left', 0xcf, 1)
        t.check_memory('opposed-bits', '_directions', 0, [12])
        t.event((0, 3), 0, 120); state(t, 'right-remains', 0xd0, True)
        t.event((0, 0), 0, 130); refs(t, 'right-clean', 0xd0, 0)
        t.event((0, 1), 0, 140); finish(t)
        # Fault and clear should remove the generated owner while preserving a
        # separate physical owner on fault; clear removes all owners.
        for operation in ('fault', 'clear'):
            t = fixture(operation, 6, 0xd1)
            t.event((0, 1), 1, 90); t.event((0, 0), 1, 100); t.event((0, 2), 1, 110)
            refs(t, 'both', 0xd1, 2)
            t.commands += fw.call('_ak820_key_override_storage_fault' if operation == 'fault' else '_clear_keyboard')
            if operation == 'fault': t.commands += fw.call('_send_keyboard_report')
            refs(t, 'after', 0xd1, 1 if operation == 'fault' else 0)
            t.event((0, 0), 0, 120); t.event((0, 2), 0, 130); t.event((0, 1), 0, 140)
            refs(t, 'clean', 0xd1, 0); finish(t)

    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 simulator with ROM fixtures; no device, durable storage or IRQ timing',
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
