#!/usr/bin/env python3
"""Offline linked C52 generated one-shot lock and 32-bit timeout cases."""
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
    build, sim, output = map(lambda p: Path(p).resolve(), (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    results = []
    a, b, d0, d1, target, physical = (0, 0), (0, 1), (0, 2), (0, 3), (0, 4), (0, 5)

    def fixture(name, layer, toggle=2, term=200, quick=150, timeout=500):
        t = tap.Trace(fw, name)
        t.commands += fw.write('_os_disabled', [0])
        # Set the live QSID 5/7/25 and 6 values independently of NVM.
        t.commands += [tap.linked.memory('xram', fw.address('_current') + off, list(value.to_bytes(size, 'little'))) for off, value, size in ((18, timeout, 2), (22, toggle, 1), (25, quick, 2))]
        t.commands += fw.write('_live_tapping', list(term.to_bytes(2, 'little')))
        for pos, code in ((a, 4), (b, 5), (d0, 0x5700), (d1, 0x5701), (target, 7), (physical, 0x5280 + layer)):
            t.map(pos, code)
        for lev in range(1, 6):
            t.map(target, 7 + lev, lev)
        code = 0x5280 + layer
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, [4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8])]
        t.commands += fw.call('_ak820_combo_reload')
        # Each slot has a 20 ms dance term; all selections yield OSL.
        td = b''.join(x.to_bytes(2, 'little') for x in (code, code, code, code, 20))
        for index in range(2):
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4 + 10 * index, td)]
        return t

    def event(t, pos, down, ms):
        ms &= 0xffffffff
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.event(pos, down, ms & 0xffff)

    def tick(t, ms):
        ms &= 0xffffffff
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.tick(ms & 0xffff)
        t.commands += fw.call('_ak820_oneshot_tick')

    def combo(t, start, duration=4):
        event(t, a, 1, start); event(t, b, 1, start + 1)
        event(t, a, 0, start + duration - 1); event(t, b, 0, start + duration)

    def dance(t, start, slot=0):
        pos = (d0, d1)[slot]
        event(t, pos, 1, start); event(t, pos, 0, start + 1); tick(t, start + 21)

    def use(t, layer, ms, label, remains):
        event(t, target, 1, ms)
        t.check(label + '-down', tap.packet(0, 7 + layer if layer else 7), (1 << layer) if remains else 0)
        event(t, target, 0, ms + 1)
        t.check(label + '-up', tap.packet(), (1 << layer) if remains else 0)

    def finish(t):
        r = t.run(); r['pass'] = r.pop('pass_'); results.append(r)

    # Physical timeout control qualifies the clock and fixture independently.
    t = fixture('physical-timeout-control', 1)
    event(t, physical, 1, 100); event(t, physical, 0, 101)
    tick(t, 600); t.check('before-deadline', layer=2)
    tick(t, 601); t.check('at-deadline', layer=0); finish(t)

    # A queued layer is retired on target press, after keycode resolution.
    t = fixture('physical-queued-control', 1)
    event(t, physical, 1, 100); event(t, physical, 0, 101)
    use(t, 1, 120, 'physical-queued', False); finish(t)
    if enabled:
        for layer in range(6):
            mask = 1 << layer
            for engine in ('combo', 'dance'):
                fire = (lambda t, n, slot=0: combo(t, n)) if engine == 'combo' else dance
                t = fixture(f'{engine}-l{layer}-lock-unlock', layer)
                fire(t, 100, 0); fire(t, 150, 0)
                t.check('two-taps-pending-or-locked', layer=mask)
                tick(t, 1200); t.check('lock-survives-timeout', layer=mask)
                use(t, layer, 1210, 'locked-first-use', True)
                use(t, layer, 1220, 'locked-second-use', True)
                fire(t, 1230, 0); t.check('same-engine-unlocks', layer=0)
                finish(t)
                # Deadline arithmetic spans 16- and 32-bit wrap; elapsed is
                # measured from generated output release, not event.time alone.
                for start in (65520, 0xfffffff0):
                    t = fixture(f'{engine}-l{layer}-timeout-wrap-{start:08x}', layer)
                    fire(t, start, 0)
                    released = start + (4 if engine == 'combo' else 21)
                    tick(t, released + 499); t.check('before-deadline', layer=mask)
                    tick(t, released + 500); t.check('at-deadline', layer=0)
                    finish(t)
                t = fixture(f'{engine}-l{layer}-long-elapsed-32bit', layer)
                fire(t, 100, 0); t.check('pending', layer=mask)
                tick(t, 100 + 65536 + 100); t.check('expired-after-full-16bit-wrap', layer=0); finish(t)
                # A consuming input ends the pending series; the second output
                # remains pending and therefore expires instead of locking.
                t = fixture(f'{engine}-l{layer}-consumption-breaks-series', layer)
                fire(t, 100, 0); use(t, layer, 130, 'consume', False)
                fire(t, 150, 0); t.check('second-pending', layer=mask); tick(t, 700); t.check('second-expires', layer=0); finish(t)
                # Exact boundary on either limit must not count as a second tap.
                # The generated release is at 104. The next press follows at 104+gap.
                if engine == 'combo':
                    for term, quick, gap in ((100, 200, 100), (200, 100, 100), (100, 200, 99), (200, 100, 99)):
                        t = fixture(f'combo-l{layer}-gap-{term}-{quick}-{gap}', layer, term=term, quick=quick)
                        fire(t, 100); t.check('first-pending', layer=mask); fire(t, 103 + gap)
                        t.check('second-pending', layer=mask); tick(t, 800); t.check('boundary-result', layer=mask if gap == 99 else 0); finish(t)
            # Identical outputs in different Combo rows have separate histories.
            # Cover all eight row IDs, including the lowest-priority slot.
            if layer == 1:
                for first in range(8):
                    for same in (True, False):
                        t = fixture(f'combo-l{layer}-row-{first}-same-{int(same)}', layer)
                        slot = bytes([4,0,5,0,0,0,0,0,0x81,0x52])
                        other = bytes([6,0,20,0,0,0,0,0,0x81,0x52])
                        table = bytearray(80)
                        table[first*10:first*10+10] = slot
                        index = (first+1) % 8
                        table[index*10:index*10+10] = other
                        t.commands += [tap.linked.memory('rom', 0xdd58, table)] + fw.call('_ak820_combo_reload')
                        t.map((1,1),6); t.map((1,2),20)
                        combo(t, 100); t.check('first-pending',layer=mask)
                        if same:
                            combo(t,150)
                        else:
                            for offset, (pos,down) in enumerate((((1,1),1),((1,2),1),((1,1),0),((1,2),0))):
                                event(t,pos,down,150+offset)
                        t.check('second-pending',layer=mask)
                        tick(t,800); t.check('same-row-only',layer=mask if same else 0); finish(t)
            # Keep mixed-slot tests separate from consecutive taps of one slot.
            t = fixture(f'different-dance-slots-l{layer}', layer)
            dance(t, 100, 0); t.check('first', layer=mask)
            dance(t, 150, 1); t.check('second', layer=mask)
            tick(t, 800); t.check('separate-history', layer=0); finish(t)
            for duration in (99, 100, 101, 65537):
                t = fixture(f'combo-l{layer}-duration-{duration}', layer, term=100)
                combo(t, 100); combo(t, 120, duration+1)
                t.check('pending-or-locked', layer=mask)
                tick(t, 700+duration); t.check('duration', layer=mask if duration<100 else 0); finish(t)
            for toggle, count in ((0, 3), (1, 3), (3, 2), (3, 3), (5, 4), (5, 5)):
                t = fixture(f'combo-l{layer}-limit-{toggle}-{count}', layer, toggle=toggle)
                for i in range(count):
                    combo(t, 100 + i*30)
                    t.check(f'selected-{i}',layer=mask)
                tick(t, 850); t.check('toggle-count',layer=mask if toggle==count else 0); finish(t)
            for quick in (0, 150):
                t = fixture(f'dance-l{layer}-quick-{quick}', layer, quick=quick)
                dance(t, 100); dance(t, 150)
                tick(t, 820); t.check('quick-tap-enabled',layer=mask if quick else 0); finish(t)
            # Different engines never combine their lock histories.
            t = fixture(f'mixed-l{layer}-does-not-lock', layer)
            combo(t, 100); t.check('first-pending', layer=mask); dance(t, 150, 0); t.check('replacement-pending', layer=mask); tick(t, 800); t.check('expires', layer=0); finish(t)
            t = fixture(f'physical-l{layer}-replaces-generated', layer)
            combo(t, 100); t.check('generated-pending', layer=mask); event(t, physical, 1, 150); event(t, physical, 0, 151)
            tick(t, 651); t.check('expires', layer=0); finish(t)
            t = fixture(f'clear-l{layer}-breaks-series', layer)
            combo(t, 100); t.check('pending-before-clear', layer=mask); t.commands += fw.call('_clear_keyboard')
            combo(t, 150); t.check('fresh-pending', layer=mask); tick(t, 700); t.check('expires', layer=0); finish(t)
            # A generated held source used before release is not a tap in a lock series.
            t = fixture(f'combo-l{layer}-held-use-breaks', layer)
            combo(t, 100)
            event(t, a, 1, 150); event(t, b, 1, 151)
            use(t, layer, 155, 'held-use', True)
            event(t, a, 0, 160); event(t, b, 0, 161)
            t.check('held-source-retired', layer=0); finish(t)
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 action dispatcher and ROM fixtures; no device, transport, durable storage or IRQ timing', 'tests': results}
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
