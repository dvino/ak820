#!/usr/bin/env python3
"""Exercise the v4 Alt Repeat packet API and actions in the linked image offline."""
import argparse
import hashlib
import importlib.util
import json
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

classic = load('classic', ROOT / 'tests/ak820_classic_input/run.py')
settings = load('settings', ROOT / 'tests/ak820_settings/linked.py')
linked = classic.linked
packet = classic.packet
BASE = 0xdec0
A, B, C = classic.A, classic.B, classic.C

def row(a=0, b=0, allowed=0, options=0):
    return list(struct.pack('<HHBB', a, b, allowed, options))

def fixture(t, rows):
    page = [0] * 64
    for i, value in enumerate(rows):
        page[i * 6:i * 6 + 6] = value
    t.commands += [linked.memory('rom', BASE, page)]
    return page

def api(t, op, index, data=None, status=0, result=None, label='api'):
    fw = t.fw
    request = [0xfe, 0x0d, op, index] + [0xa5] * 28
    if data is not None:
        request[4:10] = data
    t.commands += fw.write('_raw_buffer', request)
    t.commands += fw.write('_raw_hid_receive_PARM_2', [32])
    t.commands += fw.call('_raw_hid_receive', fw.address('_raw_buffer'))
    reply = request[:]
    reply[0] = status & 255
    if op == 7:
        reply[1:7] = result if result is not None else [0] * 6
    settings.observe(t, label, fw.address('_raw_buffer'), reply)

def cases(fw):
    tests = []
    t = classic.Physical(fw, 'packets-and-clean-set')
    values = [row(4+i, 12+i, 0, 8) for i in range(8)]
    page = fixture(t, values)
    for i, value in enumerate(values):
        api(t, 7, i, result=value, label=f'get-{i}')
        api(t, 8, i, value, label=f'set-{i}')
        api(t, 7, i, result=value, label=f'get-after-set-{i}')
    api(t, 7, 8, status=-1, label='get-index-8')
    api(t, 8, 255, values[0], status=-1, label='set-index-255')
    for i, invalid in enumerate((row(4,5,0,0x88), row(2,5,0,8), row(4,0x5c00,0,8))):
        api(t, 8, 0, invalid, status=-1, label=f'invalid-row-{i}')
    settings.observe(t, 'unchanged-page', BASE, page, 'rom')
    tests.append(t.run())

    # A new CPU instance reads the same persisted ROM bytes. This models a
    # restart, not a successful physical flash program.
    t = classic.Physical(fw, 'restart-from-persisted-rom-fixture')
    fixture(t, values)
    for i, value in enumerate(values):
        api(t, 7, i, result=value, label=f'restart-get-{i}')
    t.map(A, 4); t.map(B, 0x7c7a)
    classic.tap(t, A, 100); t.event(B, True, 130)
    t.check('restart-action', packet(0, 12))
    t.event(B, False, 140); t.check('restart-release', packet())
    tests.append(t.run())

    t = classic.Physical(fw, 'changed-set-fails-closed')
    page = fixture(t, [row(4,5,0,8)])
    api(t, 8, 0, row(4,6,0,8), status=-1, label='changed-set')
    settings.observe(t, 'fault', fw.address('_storage_failed'), [1], fw.symbol_space('_storage_failed'))
    settings.observe(t, 'unchanged-rom', BASE, page, 'rom')
    api(t, 7, 0, status=-1, label='get-after-fault')
    t.map(A, 4); t.map(B, 0x7c7a)
    classic.tap(t, A, 100); t.event(B, True, 130)
    t.check('fault-suppresses-alt', packet())
    t.event(B, False, 140); t.check('fault-release', packet())
    tests.append(t.run())

    # Each input case begins with a fresh simulated boot and ROM fixture.
    scenarios = [
        ('builtin-j', [], 13, 0, packet(0,14)),
        ('builtin-first-b', [], 5, 0, packet(0,26)),
        ('builtin-ctrl-b', [], 5, 0xe0, packet(1,9)),
        ('builtin-right-shift-left', [], 80, 0xe5, packet(32,79)),
        ('forward', [row(4,5,0,8)], 4, 0, packet(0,5)),
        ('reverse', [row(4,5,0,10)], 5, 0, packet(0,4)),
        ('default', [row(4,6,0,9)], 7, 0, packet(0,6)),
        ('blank-source-default', [row(0,6,0,9)], 7, 0, packet(0,6)),
        ('empty-suppresses-j-to-k', [row(13,0,0,8)], 13, 0, packet()),
        ('disabled', [row(4,5,0,0)], 4, 0, packet()),
        ('malformed', [row(4,5,0,0x88)], 4, 0, packet()),
        ('best-fit', [row(4,5,1,8), row(0x104,6,0,8)], 4, 0xe0, packet(1,6)),
        ('right-mod', [row(0x1104,0x1205,0,8)], 4, 0xe4, packet(0x30,5)),
        ('ignore-hand', [row(0x104,5,0,12)], 4, 0xe4, packet(0x10,5)),
    ]
    for name, rows, source, mod, expected in scenarios:
        t = classic.Physical(fw, 'action-' + name)
        fixture(t, rows)
        t.map(A, source); t.map(B, 0x7c7a)
        if mod:
            t.map(C, mod); t.event(C, True, 80)
        classic.tap(t, A, 100)
        t.event(B, True, 130); t.check('alt-down', expected)
        t.event(B, False, 140)
        if mod: t.event(C, False, 150)
        t.check('released', packet())
        tests.append(t.run())
    return tests

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-dir', required=True, type=Path)
    p.add_argument('--s51', required=True, type=Path)
    p.add_argument('--output-dir', required=True, type=Path)
    args = p.parse_args()
    layout = json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())
    classic.VALID = {tuple(key['matrix']) for key in layout['layouts']['LAYOUT']['layout']}
    fw = linked.Firmware(args.build_dir.resolve(), args.s51.resolve(), args.output_dir.resolve())
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('image overlaps simulator fixture')
    tests = cases(fw)
    for test in tests:
        test['pass'] = test.pop('pass_')
    report = {'level': 'exact linked SDCC 8051 packet and physical input simulation',
              'hardware_validated': False, 'image_sha256': digest(fw.image),
              'linked_map_sha256': digest(fw.build / 'ajazz_ak820_vial.map'),
              'runner_sha256': digest(Path(__file__)), 'simulator_sha256': digest(args.s51),
              'tests': tests, 'pass': all(t['pass'] for t in tests),
              'limits': 'ROM and cache fixtures simulate state across restart; clean SET does not exercise flash programming. Changed SET models a flash fault. No USB, durable storage, physical input or timing evidence.'}
    (fw.output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'pass': report['pass'], 'tests': len(tests), 'failed': [t['name'] for t in tests if not t['pass']]}, indent=2))
    return 0 if report['pass'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
