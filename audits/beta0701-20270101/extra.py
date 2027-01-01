#!/usr/bin/env python3
"""Exercise generated actions on the final C52 image with simulated HID and IAP."""
import argparse
import json
from pathlib import Path
import struct
import importlib.util
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'ak820-ralloc-20270101'))
from rgb_usb import config, emitted, sha, require

def verify(image):
    expected = json.loads((HERE/'relocations.json').read_text())['ihx']
    summary = json.loads((image/'runtime-safety/summary.json').read_text())
    identity = json.loads((image/'runtime-stack.json').read_text())['identity']
    require(__debug__ and summary['whole_program_stack_qualified'], 'Unqualified stack')
    require(expected == sha(image/'ajazz_ak820_vial.ihx') == identity['ihx_sha256'], 'Wrong image')
    for path, digest in identity['listing_sha256'].items():
        require(sha(image/path) == digest, 'Wrong listing')
    return {'ihx_sha256':expected}

TEST = ROOT / 'qmk-8051-ak820/tests/ak820_iap/run.py'
spec = importlib.util.spec_from_file_location('iap', TEST)
iap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iap)
HEADER, DATA, BASE = 0xef40, 0xef00, 0xd700
PROGRAM, ERASE = 0x9a, 0xa6


class Fixture(iap.Fixture):
    corrupt = None

    def _iap(self):
        require(len(self.operations) < 280, 'Unexpected transaction count')
        super()._iap()
        op = self.operations[-1]
        if op['opcode'] == PROGRAM:
            require(op['mode'] == 63 and op['dptr'] == 0x400, 'Unexpected block operation')
            if op['address'] == HEADER:
                block = self.read('xram', 0x400, 64)
                op['header'] = block[:9]
                require(not any(block[9:]), 'Uninitialized stage tail')
        if self.corrupt and len(self.operations) == self.corrupt[0]:
            address = HEADER + self.corrupt[1]
            value = self.read('rom', address, 1)[0] ^ self.corrupt[2]
            self.console.command(emitted.memory('rom', address, [value]))


def module(path):
    spec = importlib.util.spec_from_file_location(path.split('/')[0], ROOT / 'qmk-8051-ak820/tests' / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


combo = module('ak820_combo/emitted.py')
dance = module('ak820_tap_dance/linked.py')
overrides = module('ak820_key_overrides/linked.py')
packet = combo.tapping.packet

def result(t, hid=None, extra=None):
    row = t.run()
    passed = row.pop('pass_')
    for key, expected in [('hid_send_trace', hid), ('extra_callback_trace', extra)]:
        if expected is not None:
            row['expected_' + key] = expected
            passed &= row[key] == expected
    row['passed'] = passed
    return row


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


def autoshift(fw):
    for route in (*ROUTES, 'direct', 'right', 'left'):
        for code in (0x7c13, 0x7c14, 0x7c15):
            for initial in (0xa0, 0xa1):
                t = setup(fw, route, code, '-' + str(initial))
                t.commands += fw.write('_as_flags', [initial])
                activate(t, route, 1)
                activate(t, route, 0, 330)
                expected = {0x7c13: 0xa1, 0x7c14: 0xa0, 0x7c15: initial^1}[code]
                t.check_memory('once', '_as_flags', 0, [expected])
                yield result(t, [])


def layer_lock(fw):
    for route in ROUTES:
        t = setup(fw,route,0x7c7b)
        # Match the encoder map on the highest active layer too.
        t.commands += fw.write('_layer_state',[4])
        if route in ('cw','ccw'):
            t.commands.append(emitted.memory('rom', 0xdd48, [0x57,0]*2))
        activate(t,route,1)
        activate(t,route,0,330)
        t.check_memory('locked', '_ak820_locked', 0, [4])
        yield result(t, [])


def oneshot(image, sim, output):
    # Exercise physical events through the matrix and encoder maps. Each
    # shifted header is verified after the simulated flash controller runs.
    classic = module('ak820_classic_input/storage.py')
    for route in ROUTES:
        for code, enabled, fault in [(0x7c5a,False,False), (0x7c5b,True,False),
                                     (0x7c5c,True,False), (0x7c5c,False,False),
                                     (0x7c5b,True,True), (0x7c5a,True,False)]:
            label = f'os-{route}-{code:04x}-{int(enabled)}-{int(fault)}'
            f = Fixture(image, sim, output, label, ie=0x80)
            try:
                header = classic.HEADER.copy()
                if not enabled:
                    header[5] &= ~4
                f.console.command(emitted.memory('rom', BASE, header))
                f.call('_default_layer_set', 1)
                f.call('_ak820_oneshot_init')
                if route == 'combo':
                    classic.position(f,1,4)
                    classic.position(f,2,5)
                    f.console.command(emitted.memory('rom',0xdd58,combo.entry(out=code)))
                    f.call('_ak820_combo_reload')
                else:
                    classic.position(f,1,0x5700)
                    f.console.command(emitted.memory('rom',0xddc4,list(struct.pack('<5H', *([code]*4), 200))))
                    f.console.command(emitted.memory('rom',0xdd40,[0x57,0]*2))
                if fault:
                    f.fault_at=1
                if route == 'combo':
                    for r,down,ms in [(1,True,100),(2,True,105),(2,False,110),(1,False,115)]:
                        classic.event(f,r,down,ms)
                elif route == 'hold':
                    classic.event(f,1,True,100)
                    f.write('_action_exec_PARM_1',[0,0,49,1,0,0])
                    f.call('_action_exec')
                    classic.event(f,1,False,330)
                else:
                    for down in (1,0):
                        event = [0,253 if route=='cw' else 252,101-down,0,2 if route=='cw' else 3,down]
                        f.console.command(f.fw.clock(101-down) + [emitted.memory('xram',classic.EVENT,event)])
                        f.call('_ak820_physical_input', classic.EVENT)
                    # A released Tap Dance fires only after its term.
                    f.write('_action_exec_PARM_1',[0,0,49,1,0,0])
                    f.call('_action_exec')
                want = enabled if fault else (not enabled if code==0x7c5c else code==0x7c5a)
                saved = header.copy()
                saved[5] = (saved[5]&~4) | (4 if want else 0)
                count = 1 if fault else (0 if enabled == want else 8)
                assert f.healthy() != fault and len(f.operations)==count, (label,len(f.operations),count)
                assert f.read('rom',BASE,64)==saved and f.symbol('_os_disabled',1)==[int(not want)], label
                if not fault:
                    f.call('_eeprom_driver_init')
                    f.call('_ak820_oneshot_init')
                    assert f.symbol('_os_disabled',1)==[int(not want)], label
                yield dict(name=label,operations=count,enabled=want,passed=True)
            finally:
                f.close()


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
                t.commands += [emitted.memory('xram', fw.address('_dm_taps') + 508, [8, 0])]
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
                (4, 0xdd58, [0xa5, 0xcd, 0xc2, 0xdf, 0x7c7b]),
                (2, 0xddc4, [0x7c5a, 0x7c5b, 0x7c5c, 0x7c15, 200]),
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
                0x10a5, 0x10df, 0x01c3, 0x1fcc, 0x782e, 0x7c16, 0x7c52, 0x7c58, 0x7c74, 0x7c7c, 0x5700]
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


def run(image, output):
    identity = verify(image)
    assert __debug__
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    fw = emitted.Firmware(image, sim, output)
    tests = []
    for group in (wrapped, replacements, rgb, controls, autoshift, layer_lock, overlap):
        rows = list(group(fw))
        failed = [r for r in rows if not r['passed']]
        print(group.__name__, len(rows), len(failed), flush=True)
        for r in failed[:3]:
            print(r['name'], [c for c in r['checks'] if c['expected'] != c['actual']][:2],
                  r['hid_send_trace'][:6], r['extra_callback_trace'][:4])
        tests.extend(rows)
    tests.extend(oneshot(image, sim, output))
    writes = storage(image, sim, output)
    assert writes['image_sha256'] == identity['ihx_sha256']
    assert identity == verify(image)
    report = dict(identity=identity, simulator=sha(sim), hardware_validated=False,
                  runner=sha(Path(__file__)), tests=tests, storage=writes, passed=all(r['passed'] for r in tests))
    (output / 'extra.json').write_text(json.dumps(report, indent=2) + '\n')
    assert report['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('image', 'output'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

