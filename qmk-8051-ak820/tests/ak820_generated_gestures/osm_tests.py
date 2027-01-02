#!/usr/bin/env python3
"""Offline linked C52 generated one-shot modifier tests; no device writes."""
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
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    results = []
    a, b, target, physical, other = (0, 0), (0, 1), (0, 2), (0, 3), (0, 4)

    def fixture(name, combo=None, dance=None, disabled=False, physical_code=0x52a2):
        t = tap.Trace(fw, name)
        t.commands += fw.write('_os_disabled', [int(disabled)])
        t.commands += [tap.linked.memory('xram', fw.address('_current') + 18, [0xf4, 1])]
        for pos, code in ((a, 4), (b, 5), (target, 7), (physical, physical_code), (other, 8)):
            t.map(pos, code)
        t.map(target, 9, 1)
        if combo is not None:
            row = [4, 0, 5, 0, 0, 0, 0, 0, combo & 255, combo >> 8]
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, row)]
            t.commands += fw.call('_ak820_combo_reload')
        if dance is not None:
            t.map(a, 0x5700)
            row = b''.join(x.to_bytes(2, 'little') for x in (*dance, 20))
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4, row)]
        return t

    def event(t, pos, down, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.event(pos, down, ms & 65535)

    def tick(t, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.tick(ms & 65535)
        t.commands += fw.call('_ak820_oneshot_tick')

    def owners(t, label, mask):
        for bit in range(8):
            t.check_memory(label + '-owner-' + str(bit), '_owned_mod_refs', bit, [int(bool(mask & (1 << bit)))])

    def use(t, mask, ms, key=7, layer=None):
        event(t, target, 1, ms); t.check('consumer-down', tap.packet(mask, key), layer)
        owners(t, 'consumer', mask)
        event(t, target, 0, ms + 1); t.check('consumer-up', tap.packet(), layer)
        owners(t, 'retired', 0)
        event(t, target, 1, ms + 2); t.check('second-down', tap.packet(0, key), layer)
        event(t, target, 0, ms + 3); t.check('second-up', tap.packet(), layer)

    def combo_down(t, ms):
        event(t, a, 1, ms); event(t, b, 1, ms + 1)

    def combo_up(t, ms):
        event(t, a, 0, ms); event(t, b, 0, ms + 1)

    def finish(t):
        r = t.run(); r['pass'] = r.pop('pass_'); results.append(r)

    # The physical control also verifies report/owner inspection and timeout clock.
    t = fixture('physical-control')
    event(t, physical, 1, 100); t.check('held', tap.packet(2)); owners(t, 'held', 2)
    event(t, physical, 0, 101); t.check('queued', tap.packet(2)); use(t, 2, 110); finish(t)
    t = fixture('physical-timeout')
    event(t, physical, 1, 100); event(t, physical, 0, 101)
    tick(t, 600); t.check('before-timeout', tap.packet(2)); tick(t, 601)
    t.check('timeout', tap.packet()); owners(t, 'timeout', 0); finish(t)

    if enabled:
        t = fixture('combo-basic-control', combo=6)
        combo_down(t, 100); t.check('down', tap.packet(0, 6)); combo_up(t, 110)
        t.check('up', tap.packet()); finish(t)
        t = fixture('dance-basic-control', dance=(6,)*4)
        event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 121)
        t.check('up', tap.packet()); r = t.run(); r['pass'] = r.pop('pass_') and r['hid_send_trace'] == [tap.packet(0, 6), tap.packet()]; results.append(r)
        for side in (0, 1):
            for low in range(1, 16):
                code = 0x52a0 + (side << 4) + low
                mask = low << (4 * side)
                t = fixture(f'combo-{code:04x}', combo=code)
                combo_down(t, 100); t.check('held', tap.packet(mask)); owners(t, 'held', mask)
                combo_up(t, 110); t.check('queued', tap.packet(mask)); owners(t, 'queued', mask)
                use(t, mask, 120); finish(t)
                t = fixture(f'dance-{code:04x}', dance=(code,)*4)
                event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 121)
                t.check('queued', tap.packet(mask)); owners(t, 'queued', mask)
                use(t, mask, 130); finish(t)
        for code in (0x52a0, 0x52b0):
            for engine in ('combo', 'dance'):
                t = fixture(f'{engine}-invalid-{code:04x}', combo=code if engine == 'combo' else None,
                            dance=(code,)*4 if engine == 'dance' else None)
                if engine == 'combo': combo_down(t, 100); combo_up(t, 110)
                else: event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 121)
                t.check('invalid-empty', tap.packet()); owners(t, 'invalid', 0)
                use(t, 0, 130); finish(t)
        for engine in ('combo', 'dance'):
            for kind in ('held-use', 'disabled', 'busy'):
                code = 0x52a1 if kind == 'busy' else 0x52a2
                t = fixture(f'{engine}-{kind}', combo=code if engine == 'combo' else None,
                            dance=(code,)*4 if engine == 'dance' else None, disabled=kind == 'disabled')
                if kind == 'busy':
                    event(t, physical, 1, 50); event(t, physical, 0, 51)
                    event(t, target, 1, 60); t.check('consumer-already-down', tap.packet(2, 7))
                if engine == 'combo': combo_down(t, 100)
                else: event(t, a, 1, 100); tick(t, 121)
                if kind == 'disabled': t.check('disabled-held', tap.packet(2)); owners(t, 'disabled-held', 2)
                if kind == 'busy': t.check('busy-momentary', tap.packet(3, 7))
                if kind == 'held-use':
                    t.check('held', tap.packet(2)); event(t, target, 1, 130); t.check('held-consumer', tap.packet(2, 7)); event(t, target, 0, 131)
                if engine == 'combo': combo_up(t, 140)
                else: event(t, a, 0, 140)
                if kind == 'busy':
                    t.check('existing-consumer', tap.packet(2, 7)); event(t, target, 0, 150)
                t.check('not-queued', tap.packet()); owners(t, 'not-queued', 0)
                use(t, 0, 160); finish(t)
        for engine in ('combo', 'dance'):
            t = fixture(engine + '-timeout', combo=0x52a2 if engine == 'combo' else None,
                        dance=(0x52a2,)*4 if engine == 'dance' else None)
            if engine == 'combo': combo_down(t, 100); combo_up(t, 110); deadline = 611
            else: event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 121); deadline = 621
            t.check('queued', tap.packet(2)); tick(t, deadline - 1); t.check('before-timeout', tap.packet(2))
            tick(t, deadline); t.check('timeout', tap.packet()); owners(t, 'timeout', 0); finish(t)
        for kind in ('double', 'fallback'):
            code = 0x52b3
            t = fixture('dance-' + kind, dance=(code, code, code if kind == 'double' else 0, code))
            event(t, a, 1, 100); event(t, a, 0, 101); event(t, a, 1, 110); event(t, a, 0, 111); tick(t, 131)
            t.check('queued', tap.packet(0x30)); use(t, 0x30, 140); finish(t)
        for row in (252, 253):
            t = fixture(f'encoder-{row}', dance=(0x52b3,)*4)
            t.commands += [tap.linked.memory('rom', 0xdd40, [0x57, 0, 0x57, 0])]
            event(t, (row, 0), 1, 100); event(t, (row, 0), 0, 101); tick(t, 121)
            t.check('queued', tap.packet(0x30)); use(t, 0x30, 130); finish(t)
        # A second independent TD slot queues another modifier, then both retire.
        t = fixture('dance-distinct-slots', dance=(0x52a1,)*4)
        t.map(b, 0x5701)
        td = b''.join(x.to_bytes(2, 'little') for x in (0x52b2,)*4 + (20,))
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4 + 10, td)]
        event(t, a, 1, 100); event(t, a, 0, 101); tick(t, 121)
        event(t, b, 1, 130); event(t, b, 0, 131); tick(t, 151)
        t.check('combined', tap.packet(0x21)); owners(t, 'combined', 0x21); use(t, 0x21, 160); finish(t)
        # Generated OSM and physical OSL do not consume one another.
        t = fixture('generated-osm-preserves-osl', combo=0x52a2, physical_code=0x5281)
        event(t, physical, 1, 50); event(t, physical, 0, 51); t.check('layer-queued', layer=2)
        # Combo inputs must remain mapped on layer 1.
        t.map(a, 4, 1); t.map(b, 5, 1)
        combo_down(t, 100); combo_up(t, 110); t.check('both-queued', tap.packet(2), 2)
        event(t, target, 1, 120); t.check('both-consumed-down', tap.packet(2, 9), 0)
        event(t, target, 0, 121); t.check('both-consumed-up', tap.packet(), 0); owners(t, 'both-retired', 0); finish(t)
        t = fixture('generated-osl-preserves-osm', combo=0x5281)
        event(t, physical, 1, 50); event(t, physical, 0, 51); t.check('modifier-queued', tap.packet(2))
        combo_down(t, 100); combo_up(t, 110); t.check('both-queued', tap.packet(2), 2)
        event(t, target, 1, 120); t.check('both-consumed-down', tap.packet(2, 9), 0)
        event(t, target, 0, 121); t.check('both-consumed-up', tap.packet(), 0); owners(t, 'both-retired', 0); finish(t)
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 dispatcher and ROM fixtures; no device, transport, durable storage or IRQ timing', 'tests': results}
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
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases', 'failed:', ', '.join(r['name'] for r in result['tests'] if not r['pass']))
    raise SystemExit(0 if result['pass'] else 1)
