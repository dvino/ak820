#!/usr/bin/env python3
"""Offline linked C52 generated tri-layer ownership regression."""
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
    a, b, d0, d1, physical, repeat = [(0, i) for i in range(6)]

    def fixture(name, combo=0x7c77, dances=(0x7c77, 0x7c78), physical_code=0x7c77):
        t = tap.Trace(fw, name)
        for pos, code in ((a, 4), (b, 5), (d0, 0x5700), (d1, 0x5701),
                          (physical, physical_code), (repeat, 0x7c79)):
            t.map(pos, code)
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x658,
                       [4, 0, 5, 0, 0, 0, 0, 0, combo & 255, combo >> 8])]
        t.commands += fw.call('_ak820_combo_reload')
        for slot, code in enumerate(dances):
            data = b''.join(x.to_bytes(2, 'little') for x in (code, code, code, code, 20))
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4 + 10 * slot, data)]
        return t

    def event(t, pos, down, ms):
        t.commands += fw.clock(ms)
        t.event(pos, down, ms & 0xffff)

    def tick(t, ms):
        t.commands += fw.clock(ms)
        t.tick(ms & 0xffff)

    def down(t, owner, ms):
        if owner == 'combo':
            event(t, a, 1, ms); event(t, b, 1, ms + 1)
        elif owner == 'physical': event(t, physical, 1, ms)
        else:
            event(t, d0 if owner == 'td0' else d1, 1, ms); tick(t, ms + 21)

    def up(t, owner, ms):
        if owner == 'combo':
            event(t, a, 0, ms); event(t, b, 0, ms + 1)
        elif owner == 'physical': event(t, physical, 0, ms)
        else: event(t, d0 if owner == 'td0' else d1, 0, ms)

    def finish(t):
        result = t.run(); result['pass'] = result.pop('pass_'); results.append(result)

    t = fixture('physical-control')
    down(t, 'physical', 100); t.check('held', layer=2)
    up(t, 'physical', 110); t.check('released', layer=0); finish(t)
    t = fixture('combo-basic-control', combo=6)
    down(t, 'combo', 100); t.check('held', tap.packet(0, 6))
    up(t, 'combo', 110); t.check('released', tap.packet()); finish(t)
    t = fixture('dance-basic-control', dances=(6, 6))
    down(t, 'td0', 100); t.check('held', tap.packet(0, 6))
    up(t, 'td0', 130); t.check('released', tap.packet()); finish(t)

    if enabled:
        for role, code, layer, symbol in (('lower', 0x7c77, 1, '_tri_layer_lower_layer'),
                                          ('upper', 0x7c78, 2, '_tri_layer_upper_layer')):
            mask = 1 << layer
            for owner in ('combo', 'td0'):
                for frozen in (False, True):
                    t = fixture(f'{owner}-{role}-frozen{int(frozen)}', combo=code, dances=(code, code))
                    down(t, owner, 100); t.check('held', layer=mask)
                    if frozen:
                        t.commands += fw.write(symbol, [4])
                        t.check('setting-changed-owner-stays', layer=mask)
                    up(t, owner, 140); t.check('released-original-target', layer=0)
                    down(t, owner, 180); t.check('next-press-current-target', layer=16 if frozen else mask)
                    up(t, owner, 220); t.check('next-release', layer=0); finish(t)
            # Three independent owners of the same role; release each in both orders.
            for first in ('physical', 'combo', 'td0'):
                t = fixture(f'overlap-{role}-first-{first}', combo=code, dances=(code, code), physical_code=code)
                for owner, ms in (('physical', 100), ('combo', 110), ('td0', 130)):
                    down(t, owner, ms)
                t.check('all-held', layer=mask)
                order = [first] + [o for o in ('physical', 'combo', 'td0') if o != first]
                for i, owner in enumerate(order):
                    up(t, owner, 170 + i * 10)
                    t.check('release-' + owner, layer=0 if i == 2 else mask)
                finish(t)
            for owner in ('combo', 'td0'):
                t = fixture(f'cancel-{owner}-{role}', combo=code, dances=(code, code))
                down(t, owner, 100); t.check('held', layer=mask)
                t.commands += fw.call('_clear_keyboard'); t.check('cleared', layer=0)
                up(t, owner, 140); t.check('stale-release', layer=0)
                down(t, owner, 180); t.check('fresh-held', layer=mask)
                up(t, owner, 220); t.check('fresh-release', layer=0); finish(t)
        for lower_owner, upper_owner in (('combo', 'td1'), ('td0', 'physical')):
            t = fixture(f'adjust-{lower_owner}-{upper_owner}', physical_code=0x7c78)
            down(t, lower_owner, 100); t.check('lower', layer=2)
            down(t, upper_owner, 140); t.check('adjust', layer=14)
            up(t, lower_owner, 180); t.check('upper-remains', layer=4)
            up(t, upper_owner, 210); t.check('released', layer=0); finish(t)
        for row in (252, 253):
            for role, code in (('lower', 0x7c77), ('upper', 0x7c78)):
                t = fixture(f'encoder-{row}-{role}', dances=(code, code))
                t.commands += [tap.linked.memory('rom', 0xdd40, [0x57, 0, 0x57, 0])]
                event(t, (row, 0), 1, 100); tick(t, 125)
                t.check('encoder-hold-dispatched', layer=2 if role == 'lower' else 4)
                event(t, (row, 0), 0, 130); t.check('encoder-hold-retires', layer=0)
                event(t, (row, 0), 1, 150); event(t, (row, 0), 0, 151); tick(t, 175)
                t.check('repeated-pulse-retires', layer=0); finish(t)
        # Repeat must not replay a tri-layer role as a sticky held layer.
        for owner in ('combo', 'td0'):
            t = fixture('repeat-after-' + owner)
            down(t, owner, 100); t.check('generated-held', layer=2)
            up(t, owner, 140); t.check('generated-released', layer=0)
            event(t, repeat, 1, 160); t.check('repeat-down', layer=0)
            event(t, repeat, 0, 161); t.check('repeat-up', layer=0); finish(t)
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 action dispatcher and ROM fixtures; no device, transport, durable storage or IRQ timing',
               'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--enabled', action='store_true')
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
