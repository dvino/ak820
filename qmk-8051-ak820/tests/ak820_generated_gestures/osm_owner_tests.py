#!/usr/bin/env python3
"""Linked C52 generated OSM ownership and series tests; offline only."""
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
    a, b, d0, d1, physical, target = [(0, i) for i in range(6)]
    consumer = (1, 0)

    def fixture(name, code=0x52a1, other=0x52a2, term=200, quick=150, toggle=2, disabled=0, capture_extra=False):
        t = tap.Trace(fw, name)
        if capture_extra: t.capture_extra()
        t.commands += fw.write('_os_disabled', [disabled])
        for off, value, size in ((18, 500, 2), (22, toggle, 1), (25, quick, 2)):
            t.commands += [tap.linked.memory('xram', fw.address('_current') + off, list(value.to_bytes(size, 'little')))]
        t.commands += fw.write('_live_tapping', list(term.to_bytes(2, 'little')))
        for pos, key in ((a, 4), (b, 5), (d0, 0x5700), (d1, 0x5701), (physical, code), (target, 7), (consumer, 0xa9)):
            t.map(pos, key)
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, [4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8])]
        t.commands += fw.call('_ak820_combo_reload')
        for slot, key in enumerate((code, other)):
            td = b''.join(x.to_bytes(2, 'little') for x in (key, key, key, key, 20))
            t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4 + 10 * slot, td)]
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

    def down(t, owner, ms):
        if owner == 'combo':
            event(t, a, 1, ms); event(t, b, 1, ms + 1)
        elif owner == 'physical': event(t, physical, 1, ms)
        else:
            event(t, d0 if owner == 'td0' else d1, 1, ms); tick(t, ms + 21)

    def up(t, owner, ms):
        if owner == 'combo':
            event(t, a, 0, ms); event(t, b, 0, ms + 1)
        else: event(t, {'physical': physical, 'td0': d0, 'td1': d1}[owner], 0, ms)

    def fire(t, owner, ms):
        if owner == 'combo': down(t, owner, ms); up(t, owner, ms + 3)
        else: event(t, d0 if owner == 'td0' else d1, 1, ms); event(t, d0 if owner == 'td0' else d1, 0, ms + 1); tick(t, ms + 21)

    def use(t, mask, ms, label, after=0):
        event(t, target, 1, ms); t.check(label + '-down', tap.packet(mask, 7))
        event(t, target, 0, ms + 1); t.check(label + '-up', tap.packet(after))

    def finish(t):
        r = t.run(); r['pass'] = r.pop('pass_'); results.append(r)

    # Physical-only clock and report control, independent of generated outputs.
    t = fixture('physical-control', other=0x52a1)
    down(t, 'physical', 100); t.check('held', tap.packet(1)); up(t, 'physical', 101)
    t.check('queued', tap.packet(1)); use(t, 1, 120, 'consume'); finish(t)
    t = fixture('physical-timeout', other=0x52a1)
    down(t, 'physical', 100); up(t, 'physical', 101)
    tick(t, 600); t.check('before', tap.packet(1)); tick(t, 601); t.check('deadline', tap.packet()); finish(t)

    if enabled:
        for code in list(range(0x52a1, 0x52b0)) + list(range(0x52b1, 0x52c0)):
            mask = (code & 15) << (4 if code & 0x10 else 0)
            for owner in ('combo', 'td0'):
                t = fixture(f'{owner}-{code:04x}-lock-unlock', code=code)
                fire(t, owner, 100); fire(t, owner, 150)
                tick(t, 1000); t.check('lock-survives-timeout', tap.packet(mask))
                use(t, mask, 1010, 'first', mask); use(t, mask, 1020, 'second', mask)
                fire(t, owner, 1030); t.check('unlocked', tap.packet()); finish(t)
        for owner in ('combo', 'td0'):
            for start in (65520, 0xfffffff0):
                t = fixture(f'{owner}-wrap-{start:08x}')
                fire(t, owner, start); released = start + (4 if owner == 'combo' else 21)
                tick(t, released + 499); t.check('before', tap.packet(1))
                tick(t, released + 500); t.check('deadline', tap.packet()); finish(t)
            t = fixture(f'{owner}-long-elapsed')
            fire(t, owner, 100); tick(t, 65636); t.check('expired', tap.packet()); finish(t)
            t = fixture(f'{owner}-interrupted')
            fire(t, owner, 100); use(t, 1, 130, 'consume'); fire(t, owner, 150)
            tick(t, 800); t.check('second-expired', tap.packet()); finish(t)
            t = fixture(f'{owner}-clear-series')
            fire(t, owner, 100); t.commands += fw.call('_clear_keyboard')
            fire(t, owner, 150); tick(t, 800); t.check('expired', tap.packet()); finish(t)
            t = fixture(f'{owner}-held-use')
            down(t, owner, 100); use(t, 1, 130, 'held', 1)
            up(t, owner, 140); t.check('retired', tap.packet()); finish(t)
            t = fixture(f'{owner}-disabled', disabled=1)
            down(t, owner, 100); t.check('held', tap.packet(1)); up(t, owner, 130)
            t.check('momentary', tap.packet()); finish(t)
            t = fixture(f'{owner}-consumer-held', capture_extra=True)
            # Make the media key consume an actual queued Shift. Merely
            # holding an unrelated key does not set ak820_oneshot_target.
            t.map(physical, 0x52a2)
            event(t, physical, 1, 60); event(t, physical, 0, 61)
            event(t, consumer, 1, 90)
            t.check('consumed-shift', tap.packet(2))
            t.check_memory('target', '_ak820_oneshot_target', 0, [8])
            fire(t, owner, 100)
            t.check('not-queued', tap.packet(2)); t.check_memory('consumer-still-held', '_usage_refs', 4, [1])
            event(t, consumer, 0, 140); use(t, 0, 150, 'after-consumer'); finish(t)
            r = results[-1]; r['generated_modifier_seen'] = any(p[0] & 1 for p in r['hid_send_trace']); r['pass'] &= r['generated_modifier_seen']
        for term, quick, gap in ((100, 200, 99), (100, 200, 100), (200, 100, 99), (200, 100, 100)):
            t = fixture(f'combo-gap-{term}-{quick}-{gap}', term=term, quick=quick)
            fire(t, 'combo', 100); fire(t, 'combo', 103 + gap)
            tick(t, 800); t.check('boundary', tap.packet(1 if gap == 99 else 0)); finish(t)
        for duration in (99, 100, 101, 65537):
            t = fixture(f'combo-duration-{duration}', term=100)
            fire(t, 'combo', 100); down(t, 'combo', 120); up(t, 'combo', 120 + duration)
            tick(t, 800 + duration); t.check('duration', tap.packet(1 if duration < 100 else 0)); finish(t)
        for second in ('td1', 'combo', 'physical'):
            first = 'combo' if second != 'combo' else 'td0'
            t = fixture(f'no-shared-history-{first}-{second}', other=0x52a1)
            fire(t, first, 100); t.check('first-pending', tap.packet(1))
            if second == 'physical': down(t, second, 150); up(t, second, 151)
            else: fire(t, second, 150)
            t.check('second-pending', tap.packet(1)); tick(t, 800); t.check('expires', tap.packet()); finish(t)
        for same in (False, True):
            for stale in ('physical', 'combo', 'td0'):
                t = fixture(f'overlap-{stale}-same{int(same)}', other=0x52a1 if same else 0x52a2)
                down(t, stale, 100); down(t, 'td1', 130)
                t.check('combined', tap.packet(1 if same else 3))
                use(t, 1 if same else 3, 160, 'held', 1 if same else 3)
                up(t, stale, 170); t.check('remaining', tap.packet(1 if same else 2))
                up(t, 'td1', 180); t.check('retired', tap.packet()); finish(t)
        for owner in ('combo', 'td0'):
          for cancellation in ('clear', 'vial'):
            t = fixture(cancellation + '-stale-' + owner)
            down(t, owner, 100); t.commands += fw.call('_clear_keyboard') if cancellation == 'clear' else tap.vial(fw, 6)
            t.check('cleared', tap.packet())
            if cancellation == 'vial':
                t.commands += tap.vial(fw, 8)
            down(t, 'td1', 140)
            up(t, owner, 170); t.check('fresh-survives', tap.packet(2))
            use(t, 2, 180, 'fresh', 2); up(t, 'td1', 190)
            t.check('retired', tap.packet()); finish(t)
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
