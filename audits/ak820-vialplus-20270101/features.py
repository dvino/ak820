#!/usr/bin/env python3
"""Exercise the added Vial actions through the linked C52 dispatcher and simulated IAP."""
import argparse
import importlib.util
import json
from pathlib import Path
import struct
from focus import ROOT, config, emitted, sha, verify, require
from journal import Fixture


def module(path):
    spec = importlib.util.spec_from_file_location(path.split('/')[0], ROOT / 'qmk-8051-ak820/tests' / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


combo = module('ak820_combo/emitted.py')
dance = module('ak820_tap_dance/linked.py')
dm = module('ak820_dynamic_macro/linked.py')
settings = module('ak820_settings/linked.py')
packet = combo.tapping.packet


def chord(t):
    for i, down, ms in [(0, 1, 100), (1, 1, 105), (1, 0, 110), (0, 0, 115)]:
        t.event((0, i), down, ms)


def gesture(t, i):
    t.press(100)
    if i != 1:
        t.release(110)
    if i >= 2:
        t.press(120)
        if i == 2:
            t.release(130)
    t.tick(340)
    if i & 1:
        t.release(350)


def result(t, hid=None, extra=None):
    row = t.run()
    passed = row.pop('pass_')
    for key, expected in [('hid_send_trace', hid), ('extra_callback_trace', extra)]:
        if expected is not None:
            row['expected_' + key] = expected
            passed &= row[key] == expected
    row['passed'] = passed
    return row


def gestures(fw):
    # Distinct output for each ID. Check both edges, not just the final empty report.
    stream = [v for i in range(16) for v in [1, 2, 8+i, 1, 3, 8+i, 0]]
    for i in range(16):
        t = combo.setup(fw, f'combo-M{i}', out=0x7700+i)
        t.load_macro(stream)
        chord(t)
        t.check('released', packet())
        yield result(t, [packet(0, 8+i), packet()])
        t = dance.Trace(fw, f'M{i}')
        t.entry(0, [0x7700 + 4*(i//4) + j for j in range(4)])
        t.load_macro(stream)
        gesture(t, i % 4)
        t.check('released', packet())
        yield result(t, [packet(0, 8+i), packet()])
    t = combo.setup(fw, 'combo-M0-nested-M1', out=0x7700)
    t.load_macro([1, 5, 1, 0x77, 1, 2, 7, 1, 3, 7, 0, 1, 2, 9, 1, 3, 9])
    chord(t)
    yield result(t, [packet(0, 7), packet()])
    t = dance.Trace(fw, 'busy-macro')
    t.entry(0, [0x7700, 5, 6, 7])
    t.load_macro([1, 2, 7, 1, 3, 7])
    t.commands += [emitted.memory('rom', 0xdef1, [1])] + fw.call('_ak820_macro_init')
    gesture(t, 0)
    yield result(t, [])
    for offset in range(3):
        for td in [False, True]:
            code = 0xa5 + offset
            name = f'system-{code}'
            t = dance.Trace(fw, name) if td else combo.setup(fw, 'combo-' + name, out=code)
            t.capture_extra()
            # Install both breakpoints before the first call, including Combo reload.
            extra = t.commands[-2:]
            del t.commands[-2:]
            start = next(i+1 for i, c in enumerate(t.commands) if c.startswith("commands 1 "))
            t.commands[start:start] = extra
            if td:
                t.entry(0, [4, code, 6, 7])
                gesture(t, 1)
            else:
                chord(t)
            yield result(t, [], [[3, 0x81+offset, 0], [3, 0, 0]])
    # Positive entries set the mask, negative entries clear it. Test
    # toggles twice, starting with the opposite state in the second run.
    masks = [1, -1, 1, -2, 2, 4, -4, 8, -8, -16, 16, 16, 32, -32, 64, -64, 64,
             0, 0, 0, 12, -12, 12, 256, -256, 512, -512, 768, -768, 768]
    for index, mask in enumerate(masks):
        if not mask:
            continue
        for td in [False, True]:
            name = f'magic-{index}-{"td" if td else "combo"}'
            key = 0x7000 + index
            t = dance.Trace(fw, name) if td else combo.setup(fw, name, out=key)
            if td:
                t.entry(0, [key, 5, 6, 7])
            start = abs(mask) if mask < 0 or (td and index in (2, 11, 16, 22, 29)) else 0
            want = abs(mask) ^ start
            t.commands += fw.write('_keymap_config', [start & 255, start >> 8])
            if td:
                gesture(t, 0)
            else:
                chord(t)
            t.check_memory('session-flags', '_keymap_config', 0, [want & 255, want >> 8])
            yield result(t)


def timings(fw):
    for tapping, limit, up, down, symbol, qsid in [
            (True, 10000, 0x7c71, 0x7c72, '_live_tapping', 7),
            (False, 1000, 0x7c11, 0x7c10, '_live_auto', 4)]:
        for initial in (0, 2, 180, limit-2, limit):
            for key in [up, down]:
                want = min(limit, initial+5) if key == up else max(0, initial-5)
                args = dict(tapping_term=initial) if tapping else dict(autoshift=initial, autoshift_flags=33)
                t = settings.setup(fw, f'live-{key:04x}-{initial}', **args)
                t.map((0, 1), key)
                t.event((0, 1), 1, 100)
                t.event((0, 1), 0, 110)
                t.check_memory('changed-once', symbol, 0, [want & 255, want >> 8])
                settings.api(t, 'get', qsid, label='still-saved')
                if initial == 180:
                    t.map((0, 0), 0x2104 if tapping else 4)
                    t.event((0, 0), 1, 65500)
                    t.tick((65500 + want - 1) & 65535)
                    t.check('before', packet())
                    t.tick((65500 + want) & 65535)
                    t.check('held', packet(1) if tapping else packet(2, 4))
                    t.event((0, 0), 0, (65500 + want + 1) & 65535)
                    t.check('released', packet())
                t.commands += fw.call('_ak820_settings_init')
                t.check_memory('reload', symbol, 0, [initial & 255, initial >> 8])
                yield result(t)


def recordings(fw):
    # Both directions, partial last byte, held keys spanning bitmap bytes
    # and writes right up to (and one beyond) the shared frontier.
    for slot in [0, 1]:
        t = dm.Trace(fw, f'common-buffer-{slot}')
        t.ctl(0x7c53 + slot)
        t.press((0, 0))
        for _ in range(12):
            t.tap((0, 1))
        t.ctl(0x7c55)
        t.release((0, 0))
        t.check_memory('slot', '_dm_taps', 0 if not slot else 152, [5, 0] * 12)
        t.ctl(0x7c54 - slot)
        for k in range(77):
            t.tap((0, k % 2))
        t.ctl(0x7c55)
        t.memory('both', '_dm_lengths', [12, 76] if not slot else [76, 12])
        t.check_memory('preserved', '_dm_taps', 0 if not slot else 152, [5, 0] * 12)
        t.ctl(0x7c57 - slot)
        for i in range(76):
            t.step()
            t.check('down' + str(i), packet(0, 4+i%2))
            t.step()
            t.check('up' + str(i), packet())
        t.step()
        t.memory('done', '_dm_play', [0])
        yield result(t)
        t = dm.Trace(fw, f'full-slot-{slot}')
        t.ctl(0x7c53 + slot)
        for _ in range(89):
            t.tap((0, 0))
        t.ctl(0x7c55)
        t.ctl(0x7c54 - slot)
        t.tap((0, 1))
        t.ctl(0x7c55)
        t.memory('full', '_dm_lengths', [88, 0] if not slot else [0, 88])
        yield result(t)
    for code in (0x7f, 0x80, 0xa4, 0xa5):
        t = dm.Trace(fw, f'extended-{code}')
        t.map((0, 0), code)
        t.ctl(0x7c54)
        t.tap((0, 0))
        t.ctl(0x7c55)
        t.memory('lengths', '_dm_lengths', [0, int(code < 0xa5)])
        t.ctl(0x7c57)
        t.step()
        if code < 0xa5:
            t.check('played', packet(0, code))
            t.step()
            t.check('released', packet())
        yield result(t)



overrides = module('ak820_key_overrides/linked.py')


def modifiers(fw):
    for nkro in [False, True]:
        for bit in range(8):
            t = overrides.setup(fw, f'plain-mod-{bit}-{int(nkro)}', replacement=224+bit, options=0xa7)
            if nkro:
                t.commands += fw.write('_keymap_config', [128, 0]) + fw.write('_keyboard_protocol', [1])
            t.event((0, 1), 1, 100)
            t.event((0, 0), 1, 110)
            t.map((1, 0), 224+bit)
            t.event((1, 0), 1, 120)
            t.event((0, 0), 0, 130)
            t.event((0, 1), 0, 140)
            t.event((1, 0), 0, 150)
            # host_keyboard_send adds the NKRO header only on a changed
            # report. Check transmitted frames even when Shift replaces itself.
            mods = [2, 0] if bit == 1 else [2, 1 << bit, 2 | (1 << bit), 1 << bit, 0]
            frames = [[6, m]+[0]*30 if nkro else [m]+[0]*31 for m in mods]
            row = result(t, frames)
            yield row
    t = overrides.setup(fw, 'mod-gui-lock', replacement=227)
    t.map((1, 0), 0x700a)
    t.event((1, 0), 1, 90)
    t.event((1, 0), 0, 91)
    t.event((0, 1), 1, 100)
    t.event((0, 0), 1, 110)
    t.output('filtered', 0, [])
    t.event((0, 0), 0, 130)
    t.output('normal', 2, [])
    yield result(t)



def multi_modifiers(fw):
    for prefix in [*range(1, 16), *range(17, 32)]:
        mask = (prefix & 15) << (4 if prefix & 16 else 0)
        code = prefix << 8
        t = combo.setup(fw, f'combo-mods-{prefix}', out=code)
        chord(t)
        yield result(t, [packet(mask), packet()])
        t = dance.Trace(fw, f'mods-{prefix}')
        t.entry(0, [4, code, 6, 7])
        gesture(t, 1)
        yield result(t, [packet(mask), packet()])
        t = overrides.setup(fw, f'ko-mods-{prefix}', replacement=code, required=0, suppressed=0)
        t.event((0, 0), 1, 100)
        t.output('held', mask, [])
        t.event((0, 0), 0, 110)
        t.output('released', 0, [])
        yield result(t, [[mask]+[0]*31, [0]*32])
    for key in [0x7c5d, 0x7c5e, 0x7c5f]:
        for td in [False, True]:
            name = f'control-{key:04x}'
            t = dance.Trace(fw, name) if td else combo.setup(fw, 'combo-' + name, out=key)
            t.commands += [emitted.memory('rom', 0xde18, overrides.row(trigger=7, replacement=0xe0, required=0))]
            t.commands += fw.call('_ak820_key_override_reload')
            if key == 0x7c5e:
                t.map((0, 6), 0x7c5f)
                t.event((0, 6), 1, 50)
                t.event((0, 6), 0, 60)
            if td:
                t.entry(0, [key, 5, 6, 7])
                gesture(t, 0)
            else:
                chord(t)
            t.map((0, 4), 7)
            t.event((0, 4), 1, 400)
            t.event((0, 4), 0, 410)
            yield result(t, [packet(1) if key == 0x7c5e else packet(0, 7), packet()])


def printing(fw):
    for key, times in [(0x7c70, (0, 1, 101, 9999, 10000)), (0x7c12, (0, 7, 99, 175, 1000))]:
        for term in times:
            t = dm.Trace(fw, f'print-{key:04x}-{term}')
            args = dict(tapping_term=term) if key == 0x7c70 else dict(autoshift=term)
            t.commands += [emitted.memory('rom', 0xde80, settings.record(**args))] + fw.call('_ak820_settings_init')
            t.ctl(key)
            expected = []
            for n in str(term):
                digit = 29 + int(n) if n != '0' else 39
                t.step()
                expected.extend([packet(0, digit), packet()])
            t.step()
            t.memory('idle', '_dm_play', [0])
            yield result(t, expected)
    t = dm.Trace(fw, 'print-cancel')
    t.ctl(0x7c70)
    t.step()
    t.check('digit-already-retired', packet())
    t.commands += fw.call('_clear_keyboard')
    t.step()
    t.memory('cancelled', '_dm_play', [0])
    t.check('release', packet())
    yield result(t)
    t = dm.Trace(fw, 'print-no-overwrite')
    t.ctl(0x7c53)
    t.tap((0, 0))
    t.ctl(0x7c12)
    t.ctl(0x7c56)
    t.ctl(0x7c70)
    t.step()
    t.step()
    t.step()
    t.memory('saved', '_dm_lengths', [1, 0])
    t.memory('idle', '_dm_play', [0])
    yield result(t, [packet(0, 4), packet()] * 2)

    for key in [0xe0, 0xe1, 0x1f, 4, 0x0104]:
        t = dm.Trace(fw, f'printing-held-{key:04x}')
        t.map((0, 3), key)
        t.press((0, 3))
        t.ctl(0x7c70)
        t.memory('declined', '_dm_play', [0])
        t.step()
        t.release((0, 3))
        t.step()
        t.check('clean', packet())
        yield result(t)
    for delay in (1, 10, 11):
        for key, report in [(0xe0, packet(1)), (0xe1, packet(2)), (0x1f, packet(0, 31))]:
            t = dm.Trace(fw, f'printing-interrupt-{delay}-{key:04x}')
            t.ctl(0x7c70)
            t.step()
            t.map((0, 3), key)
            t.time += delay
            t.event((0, 3), 1, t.time)
            t.memory('aborted', '_dm_play', [0])
            t.release((0, 3))
            t.step()
            yield result(t, [packet(0, 31), packet(), report, packet()])
    t = dm.Trace(fw, 'printing-then-incomplete-taps')
    t.ctl(0x7c70)
    for _ in range(7):
        t.step()
    t.ctl(0x7c54)
    t.press((0, 0))
    for _ in range(41):
        t.tap((0, 1))
    t.ctl(0x7c55)
    t.release((0, 0))
    t.memory('no-stale-bits', '_dm_lengths', [0, 41])
    t.check_memory('reverse-compaction', '_dm_taps', 94, [5, 0]*41)
    yield result(t)


def persistence(image, sim, output):
    f = Fixture(image, sim, output, 'live-settings', ie=0x80)
    checks = []
    try:
        # Model physical DT_UP and AS_DOWN through the complete dispatcher.
        for key in [0x7c71, 0x7c10]:
            f.console.command(emitted.memory('rom', 0xd740, [0x7c, key & 255]))
            for press in [1, 0]:
                f.write('_action_exec_PARM_1', [0, 0, 101-press, 0, 1, press])
                f.call('_action_exec')
        def check(name, tapping, auto):
            actual = [int.from_bytes(bytes(f.symbol('_live_' + key, 2)), 'little') for key in ['tapping', 'auto']]
            assert actual == [tapping, auto], (name, actual)
            checks.append([name] + actual)
        check('keyboard', 205, 170)
        assert not f.operations
        for selector, value, tapping, auto in [(7, 200, 205, 170), (4, 175, 205, 170), (2, 55, 205, 170),
                                               (7, 220, 220, 170), (4, 180, 220, 180)]:
            reply = f.packet([0xfe, 11, selector, 0, value, 0])
            assert reply[0] == 0 and f.healthy() and f.ack()
            check(f'set-{selector}-{value}', tapping, auto)
        assert len(f.operations) == 24
        f.call('_ak820_settings_init')
        check('reloaded', 220, 180)
        assert f.packet([0xfe, 12])[0] == 0 and f.healthy() and f.ack()
        check('classic-reset', 200, 175)
    except BaseException:
        f.close()
        raise
    return f.finish(dict(checks=checks))


def storage(image, sim, output, failure):
    f = Fixture(image, sim, output, 'storage-' + str(int(failure)), ie=0x80)
    checks = []
    try:
        # Simulated USB raw task and page driver. Read the committed bytes
        # as well as GET so a stale cache cannot pass as a durable write.
        for op, address, values in [(4, 0xdd58, [4, 5, 0, 0, 0x770f]),
                                    (2, 0xddc4, [0x7700, 0x700b, 0xa6, 0x770e, 200]),
                                    (6, 0xde18, [4, 0xe7, 63, 1, 0x8700]),
                                    (6, 0xde18, [4, 0x1f00, 63, 1, 0x8700])]:
            data = list(struct.pack('<5H', *values))
            before = len(f.operations)
            if failure:
                f.fault_at = 1
                reply = f.packet([0xfe, 13, op, 0] + data)
                assert reply[0] == 255 and not f.ack() and not f.healthy() and len(f.operations) == 1
                checks.append(dict(op=op, reply=reply, failed=True))
                break
            reply = f.packet([0xfe, 13, op, 0] + data)
            assert reply[0] == 0 and f.ack() and f.healthy() and len(f.operations) == before + 8
            f.call('_eeprom_driver_init')
            assert f.read('rom', address, 10) == data
            fetched = f.packet([0xfe, 13, op-1, 0])
            assert fetched[:11] == [0] + data and f.ack()
            for code in (0x7710, 0x7011, 0x7013, 0x5700):
                invalid = values.copy()
                invalid[{2: 0, 4: 4, 6: 1}[op]] = code
                rejected = f.packet([0xfe, 13, op, 0] + list(struct.pack('<5H', *invalid)))
                assert rejected[0] == 255 and f.ack() and len(f.operations) == before + 8
            assert f.read('rom', address, 10) == data
            checks.append(dict(op=op, reply=reply, fetched=fetched, address=address, rejected=4))
    except BaseException:
        f.close()
        raise
    return f.finish(dict(checks=checks))


def transport_checks(fw):
    # No HID send breakpoints here. Hold the endpoint busy across task calls.
    transport = module('ak820_transport_retry/run.py')
    for ep in (1, 2):
        t = dm.Trace(fw, f'print-usb-ep{ep}')
        t.ctl(0x7c70)
        start = [c for c in t.commands if not c.startswith(('break ', 'commands 1 '))]
        start += fw.write('_keymap_config', [128, 0]) + fw.write('_keyboard_protocol', [ep - 1])
        def task(ms):
            return fw.clock(ms) + fw.call('_ak820_dynamic_macro_task', ms)
        busy = [emitted.memory('xram', 0x2200 + ep, [0x10])]
        drain = transport.ready(ep) + transport.post(fw)
        digit = [6, 0, 0, 0, 0, 128] + [0]*26 if ep == 2 else packet(0, 31)
        up = [6] + [0]*31 if ep == 2 else packet()
        fifo = 0x1000 + 64 * ep
        last = '_last_nkro_report' if ep == 2 else '_last_keyboard_report'
        checkpoint = len(t.commands)
        t.map((0, 3), 0xe0)
        t.event((0, 3), 1, 171)
        press = t.commands[checkpoint:]
        ctrl = [6, 1] + [0]*30 if ep == 2 else packet(1)
        yield transport.case(fw, f'print-ctrl-{ep}', start, [
            ('first-digit', fifo, digit, transport.ready(ep) + task(170)),
            ('release-pending', '_pending_reports', [ep], []),
            ('no-shortcut', last, ctrl, press),
            ('interrupted', '_dm_play', [0], []),
            ('ctrl-alone', fifo, ctrl, drain),
        ])
        yield transport.case(fw, f'print-fifo-{ep}', start, [
            ('busy-no-digit', '_dm_index', [0], busy + task(150)),
            ('busy-no-queue', '_pending_reports', [0], []),
            ('down-accepted', fifo, digit, transport.ready(ep) + task(170)),
            ('release-pending', '_pending_reports', [ep], []),
            ('already-released', last, up, []),
            ('no-stale-owner', '_dm_down', [0], []),
            ('no-overtake', '_dm_index', [1], task(190)),
            ('still-first', fifo, digit, []),
            ('release-sent', fifo, up, drain),
            ('pending-clear', '_pending_reports', [0], []),
            ('next-digit', '_dm_index', [2], transport.ready(ep) + task(210)),
        ])


def run(generator, image, output):
    identity = verify(generator, image)[1]
    require(__debug__, 'Assertions required')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    fw = emitted.Firmware(image, sim, output)
    rows = []
    for group in [gestures, timings, recordings, modifiers, printing, multi_modifiers]:
        for row in group(fw):
            rows.append(row)
            if not row['passed']:
                print(row['name'], [c for c in row.get('outgoing_checks', []) if not c['pass_']][:2], [c for c in row['checks'] if c['expected'] != c['actual']][:2],
                      row['hid_send_trace'][:4], row['extra_callback_trace'][:4], flush=True)
        print(group.__name__, len(rows), flush=True)
    transport = list(transport_checks(fw))
    for item in transport:
        if not item['pass']:
            print(item['name'], [c for c in item['observations'] if not c['pass']][:3])
    writes = [storage(image, sim, output, bad) for bad in (False, True)]
    writes.append(persistence(image, sim, output))
    assert identity == verify(generator, image)[1] and all(w['image_sha256'] == identity['ihx_sha256'] for w in writes)
    report = dict(identity=identity, simulator=sha(sim), hardware_validated=False,
                  runner=sha(Path(__file__)), tests=rows, storage=writes, transport=transport,
                  passed=all(r['passed'] for r in rows) and all(t['pass'] for t in transport))
    (output / 'features.json').write_text(json.dumps(report, indent=2) + '\n')
    assert report['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'image', 'output'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
