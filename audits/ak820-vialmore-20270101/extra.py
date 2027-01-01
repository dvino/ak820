#!/usr/bin/env python3
"""Exercise generated actions on the final C52 image with simulated HID and IAP."""
import argparse
import json
from pathlib import Path
import struct
from features import (ROOT, Fixture, config, emitted, sha, verify, combo,
                      dance, overrides, packet, result)

PREFIXES = [*range(1, 16), *range(17, 32)]
ROUTES = ('combo', 'hold', 'cw', 'ccw')
CONSUMER = [0xe2, 0xe9, 0xea, 0xb5, 0xb6, 0xb7, 0xcd, 0x183, 0xcc, 0x18a, 0x192,
            0x194, 0x221, 0x223, 0x224, 0x225, 0x226, 0x227, 0x22a, 0xb3, 0xb4, 0x6f,
            0x70, 0x19f, 0x1cb, 0x29f, 0x2a0]


def mods(prefix):
    return (prefix & 15) << (4 if prefix & 16 else 0)


def setup(fw, route, code, label=''):
    name = f'{route}-{code:04x}{label}'
    if route == 'combo':
        return combo.setup(fw, name, out=code)
    if route in ('right', 'left'):
        t = combo.tapping.Trace(fw, name)
        t.commands.append(emitted.memory('rom', 0xdd40, [code >> 8, code & 255]*2))
        return t
    if route == 'direct':
        t = combo.tapping.Trace(fw, name)
        t.map((0, 0), code)
        return t
    t = dance.Trace(fw, name)
    t.entry(0, [code]*4)
    if route in ('cw', 'ccw'):
        t.commands.append(emitted.memory('rom', 0xdd40, [0x57, 0, 0x57, 0]))
    return t


def capture(t):
    t.capture_extra()
    cmds = t.commands[-2:]
    del t.commands[-2:]
    start = next(i+1 for i, c in enumerate(t.commands) if c.startswith('commands 1 '))
    t.commands[start:start] = cmds


def activate(t, route, down, ms=100):
    if route == 'combo':
        for i in ([0, 1] if down else [1, 0]):
            t.event((0, i), down, ms)
            ms += 5
    elif route == 'hold':
        t.event((0, 0), down, ms)
        if down:
            t.tick(ms + 205)
    elif route in ('right', 'left'):
        t.event((253 if route == 'right' else 252, 0), down, ms)
    elif route == 'direct':
        t.event((0, 0), down, ms)
    else:
        pos = (253 if route == 'cw' else 252, 0)
        if down:
            t.short(ms, pos)
            t.tick(ms + 205)


def wrapped(fw):
    for route in ROUTES:
        for i, usage in enumerate([0x81, 0x82, 0x83] + CONSUMER):
            prefix = PREFIXES[i]
            code = (prefix << 8) | (0xa5 + i)
            t = setup(fw, route, code)
            capture(t)
            activate(t, route, 1)
            activate(t, route, 0, 330)
            t.check('released', packet())
            rid = 3 if i < 3 else 4
            yield result(t, [packet(mods(prefix)), packet()], [[rid, usage & 255, usage >> 8], [rid, 0, 0]])
    for route in ROUTES[:2]:
        for low in range(0xcd, 0xe0):
            prefix = PREFIXES[(low + int(route == 'hold')*15) % 30]
            t = setup(fw, route, prefix << 8 | low)
            if low <= 0xd0:
                symbol, shift = '_directions', low-0xcd
            elif low <= 0xd8:
                symbol, shift = '_buttons', low-0xd1
            elif low <= 0xdc:
                symbol, shift = '_directions', low-0xd9+4
            else:
                symbol, shift = '_acceleration', low-0xdd
            activate(t, route, 1)
            t.check_memory('active', symbol, 0, [1 << shift])
            activate(t, route, 0, 330)
            t.check_memory('up', symbol, 0, [0])
            yield result(t, [packet(mods(prefix)), packet()])


def replacements(fw):
    for prefix in PREFIXES:
        for bit in range(8):
            code = prefix << 8 | (224 + bit)
            mask = mods(prefix) | (1 << bit)
            t = overrides.setup(fw, f'ko-{code:04x}', replacement=code, required=0, suppressed=0)
            t.event((0, 0), 1, 100)
            t.output('held', mask, [])
            t.event((0, 0), 0, 150)
            t.output('released', 0, [])
            yield result(t, [[mask]+[0]*31, [0]*32])


def rgb(fw):
    for route in ROUTES:
        for action in range(14):
            for shift in range(2 if 1 <= action <= 10 else 1):
                t = setup(fw, route, 0x7820+action, f'-{shift}')
                initial = [13, 96, 96, 80, 96, 255, 0, 0]
                expected = initial.copy()
                t.commands += fw.write('_rgb_matrix_config', initial)
                if shift:
                    t.map((0, 4), 0xe1)
                    t.event((0, 4), 1, 70)
                if not action:
                    expected[0] = 12
                elif action <= 10:
                    pair = (action-1)//2
                    expected[pair] += [4, 8, 16, 16, 16][pair] * (1 if action % 2 != shift else -1)
                else:
                    expected[0] = [5, 9, 17][action-11]
                activate(t, route, 1)
                if route in ROUTES[:2]:
                    t.check_memory('before', '_rgb_matrix_config', 0, initial)
                activate(t, route, 0, 330)
                if shift:
                    t.event((0, 4), 0, 350)
                t.check_memory('after', '_rgb_matrix_config', 0, expected)
                yield result(t, [packet(2), packet()] if shift else [])


def controls(fw):
    for route in (*ROUTES, 'direct', 'right', 'left'):
        for code, symbol, expected in [(0x7c71, '_live_tapping', 205), (0x7c72, '_live_tapping', 195),
                                       (0x7c11, '_live_auto', 180), (0x7c10, '_live_auto', 170),
                                       (0x7c53, '_dm_record', 1), (0x7c54, '_dm_record', 2),
                                       (0x7c55, '_dm_record', 0), (0x7c56, '_dm_play', 1), (0x7c57, '_dm_play', 2),
                                       (0x7c70, '_live_tapping', 200), (0x7c12, '_live_auto', 175)]:
            t = setup(fw, route, code)
            if code == 0x7c55:
                t.commands += fw.write('_dm_record', [1])
            if code in (0x7c56, 0x7c57):
                t.commands += fw.write('_dm_lengths', [1, 1]) + fw.write('_dm_taps', [7, 0])
                t.commands += [emitted.memory('xram', fw.address('_dm_taps') + 174, [8, 0])]
            activate(t, route, 1)
            activate(t, route, 0, 330)
            t.check_memory('once', symbol, 0, [expected] + ([0] if symbol.startswith('_live') else []))
            frames = []
            if code in (0x7c70, 0x7c12, 0x7c56, 0x7c57):
                for ms in range(400, 500, 20):
                    t.commands += fw.clock(ms)
                    t.tick(ms)
                t.check_memory('idle', '_dm_play', 0, [0])
                if code in (0x7c70, 0x7c12):
                    for ch in str(expected):
                        frames.extend([packet(0, 29 + int(ch) if ch != '0' else 39), packet()])
                else:
                    frames = [packet(0, 7+code-0x7c56), packet()]
            yield result(t, frames)
        for key in (0x7c79, 0x7c7a):
            t = setup(fw, route, key)
            t.map((0, 5), 80)
            t.event((0, 5), 1, 70)
            t.event((0, 5), 0, 80)
            activate(t, route, 1)
            activate(t, route, 0, 330)
            t.check('released', packet())
            yield result(t, [packet(0, 80), packet(), packet(0, 80 if key == 0x7c79 else 79), packet()])


def overlap(fw):
    for route in ROUTES[:2]:
        for first in (True, False):
            for low in (0xd1, 0xcd, 0xd9, 0xdd, 0xa6, 0xa9):
                t = setup(fw, route, 0x100 | low, f'-physical-{int(first)}')
                t.map((0, 3), low)
                t.map((0, 4), 0xe0)
                capture(t)
                t.event((0, 4), 1, 51)
                if first:
                    t.event((0, 3), 1, 60)
                activate(t, route, 1)
                if not first:
                    t.event((0, 3), 1, 315)
                if first:
                    t.event((0, 3), 0, 320)
                else:
                    activate(t, route, 0, 330)
                if low >= 0xcd:
                    symbol = {0xd1: '_buttons', 0xcd: '_directions', 0xd9: '_directions', 0xdd: '_acceleration'}[low]
                    t.check_memory('other-owner', symbol, 0, [16 if low == 0xd9 else 1])
                t.check('control', packet(1))
                if first:
                    activate(t, route, 0, 350)
                else:
                    t.event((0, 3), 0, 350)
                t.event((0, 4), 0, 370)
                if low >= 0xcd:
                    t.check_memory('last-owner', symbol, 0, [0])
                t.check('up', packet())
                extra = {0xa6: [[3, 0x82, 0], [3, 0, 0]], 0xa9: [[4, 0xe9, 0], [4, 0, 0]]}
                yield result(t, [packet(1), packet()], extra.get(low, []))
        t = setup(fw, route, 0x7c79, '-other-repeat')
        t.map((0, 3), 80)
        t.map((0, 4), 0x7c7a)
        t.event((0, 3), 1, 50)
        t.event((0, 3), 0, 60)
        activate(t, route, 1)
        t.event((0, 4), 1, 310)
        t.event((0, 4), 0, 320)
        t.check('first-owner', packet(0, 80))
        activate(t, route, 0, 330)
        t.check('all-up', packet())
        yield result(t, [packet(0, 80), packet()]*2)


def storage(image, sim, output):
    f = Fixture(image, sim, output, 'actions-storage', ie=0x80)
    checks = []
    try:
        # Keep each row aligned. Check committed flash, replies after
        # initialization and absence of programming on rejected edits.
        for op, address, values in [
                (4, 0xdd58, [4, 5, 0, 0, 0x01a6]),
                (4, 0xdd58, [4, 5, 0, 0, 0x7c53]),
                (2, 0xddc4, [0x782d, 0x7c10, 0x7c79, 0x1fdf, 200]),
                (2, 0xddc4, [0x7c7a, 0x7c70, 0x7c56, 0x11a9, 200]),
                (6, 0xde18, [4, 0x01e6, 63, 1, 0x8700])]:
            data = list(struct.pack('<5H', *values))
            before = len(f.operations)
            reply = f.packet([0xfe, 13, op, 0] + data)
            assert reply[0] == 0 and f.ack() and f.healthy() and len(f.operations) == before + 8
            f.call('_eeprom_driver_init')
            assert f.read('rom', address, 10) == data
            fetched = f.packet([0xfe, 13, op-1, 0])
            assert fetched[:11] == [0] + data and f.ack()
            bad = [0x10e0, 0x20e0, 0x01a5, 0x01e8, 0x7820] if op == 6 else [
                0x10a5, 0x10df, 0x01c3, 0x1fcc, 0x782e, 0x7c13, 0x7c52, 0x7c58, 0x7c74, 0x7c7b, 0x5700]
            edits = []
            for code in bad:
                row = values.copy()
                row[{2: 0, 4: 4, 6: 1}[op]] = code
                edits.append(row)
            if op in (4, 6):
                edits.append([0x01e6] + values[1:])
            if op == 4:
                edits.append([4, 4] + values[2:])
            for row in edits:
                rejected = f.packet([0xfe, 13, op, 0] + list(struct.pack('<5H', *row)))
                assert rejected[0] == 255 and f.ack() and f.healthy() and len(f.operations) == before + 8
            assert f.read('rom', address, 10) == data
            checks.append(dict(op=op, reply=reply, fetched=fetched, address=address, rejected=edits))
    except BaseException:
        f.close()
        raise
    return f.finish(dict(checks=checks))


def run(generator, image, output):
    identity = verify(generator, image)[1]
    assert __debug__
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    fw = emitted.Firmware(image, sim, output)
    tests = []
    for group in (wrapped, replacements, rgb, controls, overlap):
        rows = list(group(fw))
        failed = [r for r in rows if not r['passed']]
        print(group.__name__, len(rows), len(failed), flush=True)
        for r in failed[:3]:
            print(r['name'], [c for c in r['checks'] if c['expected'] != c['actual']][:2],
                  r['hid_send_trace'][:6], r['extra_callback_trace'][:4])
        tests.extend(rows)
    writes = storage(image, sim, output)
    assert writes['image_sha256'] == identity['ihx_sha256']
    assert identity == verify(generator, image)[1]
    report = dict(identity=identity, simulator=sha(sim), hardware_validated=False,
                  runner=sha(Path(__file__)), tests=tests, storage=writes, passed=all(r['passed'] for r in tests))
    (output / 'extra.json').write_text(json.dumps(report, indent=2) + '\n')
    assert report['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'image', 'output'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

