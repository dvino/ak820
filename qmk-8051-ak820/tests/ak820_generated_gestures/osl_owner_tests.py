#!/usr/bin/env python3
"""Offline linked C52 OSL owner, cancellation and MO interleavings."""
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
    a, b, d0, d1, physical, mo = [(0, i) for i in range(6)]
    target, to = (1, 0), (1, 1)

    def fixture(name, old_layer=1, new_layer=2):
        t = tap.Trace(fw, name)
        t.commands += fw.write('_os_disabled', [0])
        # Avoid lock and expiry affecting ownership checks.
        t.commands += [tap.linked.memory('xram', fw.address('_current') + off,
                       list(value.to_bytes(size, 'little'))) for off, value, size
                       in ((18, 5000, 2), (22, 0, 1), (25, 150, 2))]
        for pos, code in ((a, 4), (b, 5), (d0, 0x5700), (d1, 0x5701),
                          (physical, 0x5280 + old_layer), (mo, 0x5223),
                          (target, 7), (to, 0x5702)):
            t.map(pos, code)
        for layer in range(1, 6):
            t.map(target, 7 + layer, layer)
        code = 0x5280 + old_layer
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x658,
                       [4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8])]
        t.commands += fw.call('_ak820_combo_reload')
        for slot, code in enumerate((0x5280 + old_layer, 0x5280 + new_layer, 0x5204)):
            data = b''.join(x.to_bytes(2, 'little') for x in (code, code, code, code, 20))
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4 + 10 * slot, data)]
        return t

    def event(t, pos, down, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.event(pos, down, ms & 0xffff)

    def tick(t, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.tick(ms & 0xffff)
        t.commands += fw.call('_ak820_oneshot_tick')

    def down(t, owner, ms):
        if owner == 'physical': event(t, physical, 1, ms)
        elif owner == 'combo':
            event(t, a, 1, ms); event(t, b, 1, ms + 1)
        else:
            event(t, (d0 if owner == 'td0' else d1), 1, ms); tick(t, ms + 21)

    def up(t, owner, ms):
        if owner == 'physical': event(t, physical, 0, ms)
        elif owner == 'combo':
            event(t, a, 0, ms); event(t, b, 0, ms + 1)
        else: event(t, (d0 if owner == 'td0' else d1), 0, ms)

    def use(t, layer, mask, ms, label):
        event(t, target, 1, ms)
        t.check(label + '-down', tap.packet(0, 7 + layer), mask)
        event(t, target, 0, ms + 1)
        t.check(label + '-up', tap.packet(), mask)

    def finish(t):
        result = t.run()
        result['pass'] = result.pop('pass_')
        results.append(result)

    # Independent baseline, including MO press and release on a transparent map.
    t = fixture('physical-and-mo-control')
    down(t, 'physical', 100); t.check('physical-held', layer=2)
    event(t, mo, 1, 110); t.check('mo-adds-layer', layer=10)
    event(t, mo, 0, 111); t.check('mo-released', layer=2)
    up(t, 'physical', 120); t.check('physical-pending', layer=2)
    event(t, target, 1, 130); t.check('target-down', tap.packet(0, 8))
    event(t, target, 0, 131); t.check('consumed', tap.packet(), 0); finish(t)

    if enabled:
        # Three simultaneously held owners; stale releases in both orders. The
        # last TD slot has a distinct layer or deliberately repeats layer 1.
        for same in (False, True):
            for reverse in (False, True):
                new = 1 if same else 2
                t = fixture(f'three-owners-same{int(same)}-reverse{int(reverse)}', new_layer=new)
                down(t, 'physical', 100); down(t, 'combo', 110); down(t, 'td1', 130)
                t.check('last-owner-only', layer=1 << new)
                for i, owner in enumerate(('combo', 'physical') if reverse else ('physical', 'combo')):
                    up(t, owner, 160 + i * 5); t.check('stale-' + owner, layer=1 << new)
                use(t, new, 1 << new, 180, 'new-owner-held-use')
                up(t, 'td1', 190); t.check('new-owner-retired', layer=0); finish(t)
        # Both TD slots held, plus stale release after either physical or combo
        # replacement. The replacement uses both same and distinct layers.
        for same in (False, True):
            new = 1 if same else 2
            for stale in ('td0', 'physical', 'combo'):
                t = fixture(f'{stale}-replaced-by-td1-same{int(same)}', new_layer=new)
                down(t, stale, 100); down(t, 'td1', 130)
                t.check('replacement', layer=1 << new)
                up(t, stale, 160); t.check('stale-release', layer=1 << new)
                use(t, new, 1 << new, 180, 'held-use')
                up(t, 'td1', 190); t.check('retired', layer=0); finish(t)
        # MO shares the selected layer: releasing either owner must preserve
        # the independent reference, then the final release removes it.
        for owner in ('physical', 'combo', 'td0'):
            for mo_first in (False, True):
                t = fixture(f'mo-reference-{owner}-first{int(mo_first)}', old_layer=3)
                event(t, mo, 1, 90); down(t, owner, 100)
                use(t, 3, 8, 140, 'both-held')
                if mo_first:
                    event(t, mo, 0, 150); t.check('mo-release-preserves-osl', layer=8)
                    up(t, owner, 160); t.check('last-release', layer=0)
                else:
                    up(t, owner, 150); t.check('osl-release-preserves-mo', layer=8)
                    event(t, mo, 0, 160); t.check('last-release', layer=0)
                finish(t)
        # TO is emitted by TD slot 2 while the old source is still down. A
        # fresh selection follows TO; its owner must survive the old release.
        for owner in ('physical', 'combo', 'td0'):
            t = fixture('generated-to-retap-stale-' + owner, new_layer=2)
            down(t, owner, 100)
            event(t, to, 1, 130); event(t, to, 0, 131); tick(t, 151)
            t.check('to-cancels-old', layer=16)
            down(t, 'td1', 170); t.check('fresh-selection', layer=20)
            up(t, owner, 200); t.check('stale-release-preserves-fresh', layer=20)
            use(t, 4, 20, 220, 'held-use')
            up(t, 'td1', 230); t.check('only-to-remains', layer=16); finish(t)
        # A same-layer press from a different owner unlocks an existing lock.
        t = fixture('physical-lock-unlocked-by-generated', old_layer=1, new_layer=1)
        t.commands += [tap.linked.memory('xram', fw.address('_current') + 22, [2])]
        down(t, 'physical', 100); up(t, 'physical', 101)
        down(t, 'physical', 150); up(t, 'physical', 151)
        tick(t, 6000); t.check('locked-survives-timeout', layer=2)
        down(t, 'td1', 6010); t.check('generated-press-unlocks', layer=0)
        up(t, 'td1', 6040); t.check('release-stays-unlocked', layer=0); finish(t)
        # Clear cancels a held selection. A repeat with a distinct physical
        # owner is unaffected by release from the cancelled owner.
        for owner in ('combo', 'td0'):
            t = fixture('clear-repeat-stale-' + owner, new_layer=2)
            down(t, owner, 100); t.commands += fw.call('_clear_keyboard')
            t.check('cleared', layer=0)
            down(t, 'td1', 140); t.check('repeat-selected', layer=4)
            up(t, owner, 170); t.check('cancelled-release', layer=4)
            use(t, 2, 4, 190, 'repeat-use')
            up(t, 'td1', 200); t.check('repeat-retired', layer=0); finish(t)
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
