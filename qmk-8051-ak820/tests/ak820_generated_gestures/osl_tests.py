#!/usr/bin/env python3
"""Linked C52 generated OSL/TO model tests. No device or firmware writes."""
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


def run(build, sim, output, enabled):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    results = []
    a, b, target, physical = (0, 0), (0, 1), (0, 2), (0, 3)

    def fixture(name, combo=None, dance=None, disabled=False):
        t = tap.Trace(fw, name)
        t.commands += fw.write('_os_disabled', [int(disabled)])
        t.map(a, 4); t.map(b, 5); t.map(target, 7); t.map(physical, 0x5281)
        for layer in range(1, 6):
            t.map(target, 7 + layer, layer)
        if combo is not None:
            data = [4, 0, 5, 0, 0, 0, 0, 0, combo & 255, combo >> 8]
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, data)]
            t.commands += fw.call('_ak820_combo_reload')
        if dance is not None:
            t.map(a, 0x5700)
            data = b''.join(x.to_bytes(2, 'little') for x in (*dance, 200))
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4, data)]
        return t

    def event(t, pos, down, ms):
        t.commands += fw.clock(ms)
        t.event(pos, down, ms & 65535)

    def tick(t, ms):
        t.commands += fw.clock(ms)
        t.tick(ms & 65535)

    def observe_use(t, layer, start):
        event(t, target, 1, start)
        t.check('resolved-target', tap.packet(0, 7 + layer if layer else 7))
        event(t, target, 0, start + 1)
        t.check('consumed', tap.packet(), 0)

    def finish(t):
        r = t.run(); r['pass'] = r.pop('pass_'); results.append(r)

    # Physical control proves that ROM lookup and one-shot consumption work.
    t = fixture('physical-control')
    event(t, physical, 1, 50); event(t, physical, 0, 51)
    t.check('pending', layer=2); observe_use(t, 1, 60); finish(t)

    if enabled:
        t = fixture('combo-basic-control', combo=6)
        event(t, a, 1, 100); event(t, b, 1, 101)
        t.check('combo-output', tap.packet(0, 6))
        event(t, a, 0, 110); event(t, b, 0, 111)
        t.check('combo-release', tap.packet()); finish(t)
        t = fixture('dance-basic-control', dance=(6, 6, 6, 6))
        event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 310)
        t.check('dance-release', tap.packet())
        r = t.run(); r['pass'] = r.pop('pass_') and r['hid_send_trace'] == [tap.packet(0, 6), tap.packet()]
        results.append(r)
        t = fixture('physical-disabled-control', disabled=True)
        event(t, physical, 1, 100); t.check('momentary-held', layer=2)
        event(t, physical, 0, 101); t.check('momentary-released', layer=0); finish(t)
        for layer in range(6):
            mask = 1 << layer
            code = 0x5280 + layer
            for reverse in (False, True):
                for held_use in (False, True):
                    t = fixture(f'combo-l{layer}-reverse{int(reverse)}-held{int(held_use)}', combo=code)
                    event(t, a, 1, 100); event(t, b, 1, 101)
                    t.check('combo-held', layer=mask)
                    first, last = (b, a) if reverse else (a, b)
                    if held_use:
                        event(t, target, 1, 110)
                        t.check('held-use', tap.packet(0, 7 + layer if layer else 7), mask)
                        event(t, target, 0, 111)
                    event(t, first, 0, 120); t.check('first-release', layer=mask)
                    event(t, last, 0, 121)
                    t.check('last-release', layer=0 if held_use else mask)
                    if not held_use: observe_use(t, layer, 130)
                    finish(t)
            # TD single tap, hold, selected double, and absent-double fallback.
            for kind in ('single', 'hold', 'double', 'fallback'):
                actions = (code, code, code if kind != 'fallback' else 0, code)
                t = fixture(f'dance-l{layer}-{kind}', dance=actions)
                event(t, a, 1, 100)
                if kind != 'hold': event(t, a, 0, 101)
                if kind in ('double', 'fallback'):
                    event(t, a, 1, 110); event(t, a, 0, 111)
                tick(t, 320)
                t.check('dance-selected', layer=mask)
                if kind == 'hold':
                    event(t, target, 1, 330); t.check('hold-use', tap.packet(0, 7 + layer if layer else 7), mask)
                    event(t, target, 0, 331); event(t, a, 0, 332)
                    t.check('hold-retired', tap.packet(), 0)
                else:
                    observe_use(t, layer, 330)
                finish(t)
            for row in (252, 253):
                t = fixture(f'encoder-{row}-l{layer}', dance=(code, code, code, code))
                t.commands += [tap.linked.memory('rom', 0xdd40, [0x57, 0, 0x57, 0])]
                event(t, (row, 0), 1, 100); event(t, (row, 0), 0, 101); tick(t, 310)
                t.check('encoder-dance', layer=mask); observe_use(t, layer, 320); finish(t)
        for kind in ('combo', 'dance'):
            t = fixture('disabled-' + kind, combo=0x5281 if kind == 'combo' else None,
                        dance=(0x5281,)*4 if kind == 'dance' else None, disabled=True)
            event(t, a, 1, 100)
            if kind == 'combo':
                event(t, b, 1, 101); t.check('momentary-held', layer=2)
                event(t, a, 0, 110); event(t, b, 0, 111)
            else:
                tick(t, 301); t.check('momentary-held', layer=2); event(t, a, 0, 310)
            t.check('disabled-released', layer=0); finish(t)
        # Generated TO clears either physical or generated pending OSL.
        for source in ('physical', 'combo'):
            t = fixture('generated-to-clears-' + source, combo=0x5281 if source == 'combo' else None,
                        dance=(0x5202,)*4)
            if source == 'physical':
                event(t, physical, 1, 50); event(t, physical, 0, 51)
            else:
                # Dance uses a; put combo inputs on different positions.
                t.map(a, 0x5700); t.map((1, 0), 4); t.map((1, 1), 5)
                event(t, (1, 0), 1, 50); event(t, (1, 1), 1, 51)
                event(t, (1, 0), 0, 52); event(t, (1, 1), 0, 53)
            t.check('pending-before-to', layer=2)
            event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 310)
            t.check('to-selected', layer=4)
            event(t, target, 1, 320); t.check('to-target', tap.packet(0, 9), 4)
            event(t, target, 0, 321); t.check('to-persistent', tap.packet(), 4); finish(t)
        t = fixture('physical-to-clears-generated', combo=0x5281)
        t.map(physical, 0x5202)
        event(t, a, 1, 50); event(t, b, 1, 51); event(t, a, 0, 52); event(t, b, 0, 53)
        t.check('pending-before-to', layer=2)
        event(t, physical, 1, 100); event(t, physical, 0, 101); t.check('to-selected', layer=4)
        event(t, target, 1, 110); t.check('to-target', tap.packet(0, 9), 4)
        event(t, target, 0, 111); t.check('to-persistent', tap.packet(), 4); finish(t)

    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 action dispatcher and ROM fixtures; no device, transport, durable storage or IRQ timing',
               'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--sim', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--enabled', action='store_true')
    args = parser.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
