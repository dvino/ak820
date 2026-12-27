#!/usr/bin/env python3
"""Check the AK820 physical position cache in an existing linked image, offline."""
import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BOARD = ROOT / 'keyboards/ajazz/ak820'
spec = importlib.util.spec_from_file_location('classic', HERE / 'run.py')
classic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(classic)
linked = classic.linked


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    config = (BOARD / 'config.h').read_text()
    def macro(name):
        match = re.search(r'^#define ' + name + r'\s*\{([^}]+)\}', config, re.M)
        if not match:
            raise ValueError(f'Missing {name}')
        return [int(value.strip(), 0) for value in match[1].split(',')]
    mask, leds = macro('AK820_MATRIX_MASK'), macro('AK820_RGB_SLOT_MAP')
    if len(mask) != 16 or any(value & ~0x3f for value in mask):
        raise ValueError('Matrix mask does not fit six columns')
    physical = {(row, col) for row, bits in enumerate(mask) for col in range(8) if bits & (1 << col)}
    layout = json.loads((BOARD / 'info.json').read_text())['layouts']['LAYOUT']['layout']
    positions = [tuple(key['matrix']) for key in layout]
    vial = json.loads((BOARD / 'keymaps/vial/vial.json').read_text())
    keys, encoders = [], []
    if vial['matrix'] != {'rows': 16, 'cols': 8}:
        raise ValueError('Unexpected Vial matrix geometry')
    for row in vial['layouts']['keymap']:
        for item in row:
            if isinstance(item, str):
                fields = item.split('\n')
                pos = tuple(map(int, fields[0].split(',')))
                (encoders if 'e' in fields[1:] else keys).append(pos)
    if len(positions) != len(set(positions)) or set(positions) != physical:
        raise ValueError('Board layout and scan mask differ')
    if len(keys) != len(set(keys)) or set(keys) != physical:
        raise ValueError('Vial positions and scan mask differ')
    if sorted(encoders) != [(0, 0), (0, 1)]:
        raise ValueError('Unexpected Vial encoder positions')
    if len(leds) != 82 or len(set(leds)) != 82 or {divmod(slot, 8) for slot in leds} != physical - {(13, 0)}:
        raise ValueError('Board RGB electrical slots differ from switch layout')
    return physical


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('build-dir', 's51', 'output-dir'):
        parser.add_argument('--' + flag, required=True, type=Path)
    args = parser.parse_args()
    physical = sources()
    classic.VALID = physical
    fw = linked.Firmware(args.build_dir.resolve(), args.s51.resolve(), args.output_dir.resolve())
    if not fw.compiled_feature('qmk-settings'):
        raise ValueError('Classic cache requires QMK settings')
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Linked image overlaps simulator fixture')
    cache = '_source_keycodes_cache'
    if fw.symbol_sizes.get(cache) != 196 or fw.symbol_space(cache) != 'xram':
        raise ValueError('Expected 98 16-bit XRAM cache slots')
    addr = fw.address(cache)
    if addr == 0 or addr + 196 >= 0x10000:
        raise ValueError('Cache guards outside XRAM')
    commands = fw.initialize()
    # Cover all six accepted columns, including unpopulated mask positions.
    positions = [(row, col) for row in range(16) for col in range(6)] + [(253, 0), (252, 0)]
    expected = []
    for index, (row, col) in enumerate(positions):
        value = 0x4100 + index
        commands += fw.write('_ak820_cache_keycode_PARM_2', value.to_bytes(2, 'little'))
        commands += fw.call('_ak820_cache_keycode', (row << 8) | col)
        expected.extend(value.to_bytes(2, 'little'))
    commands += fw.dump('filled', 'xram', addr, 196)
    # Capture the scalar return in simulator-only XRAM. The trampoline calls
    # the linked accessor and stores DPL/DPH before exiting to the stop PC.
    read_addr = 0x3000
    target = fw.address('_ak820_cached_key')
    for index, (row, col) in enumerate(positions):
        dest = read_addr + 2 * index
        trampoline = [0x12, target >> 8, target & 255, 0xaf, 0x83, 0xe5, 0x82,
                      0x90, dest >> 8, dest & 255, 0xf0, 0xa3, 0xef, 0xf0, 0x02, 0x27, 0x00]
        commands += [linked.memory('rom', 0x2600, trampoline),
                     linked.memory('sfr', 0x82, [col, row]), 'run 0x2600 0x2700']
    commands += fw.dump('readback', 'xram', read_addr, 196)
    commands += fw.write('_ak820_cache_keycode_PARM_2', [0xef, 0xbe])
    commands += fw.dump('guard_before', 'xram', addr - 1, 198)
    # All rows' unwired columns, row boundaries, special rows and high columns.
    invalid = [(r, c) for r in range(16) for c in (6, 7, 8, 255)]
    invalid += [(r, c) for r in (16, 17, 127, 251, 252, 253, 254, 255) for c in (0, 1, 5, 6, 7, 255) if (r, c) not in positions]
    for row, col in invalid:
        commands += fw.call('_ak820_cache_keycode', (row << 8) | col)
    commands += fw.dump('guard_after', 'xram', addr - 1, 198)
    # Sample the entire P7 byte, including unrelated input bits. Store DPL
    # before the simulator trampoline clobbers DPTR.
    sample = fw.address('_ak820_encoder_sample')
    for pins in range(256):
        commands += [linked.memory('sfr', 0xf1, [pins]),
                     linked.memory('rom', 0x2600, [0x12, sample >> 8, sample & 255,
                         0xe5, 0x82, 0x90, 0x31, pins, 0xf0, 0x02, 0x27, 0]),
                     'run 0x2600 0x2700']
    commands += fw.dump('encoder', 'xram', 0x3100, 256)
    log, stack = fw.execute('cache', commands)
    encoder = fw.extract(log, 'encoder', 0x3100, 256)
    reference = [(1 if p & 32 else 0) | (2 if p & 16 else 0) for p in range(256)]
    actual = fw.extract(log, 'filled', addr, 196)
    readback = fw.extract(log, 'readback', read_addr, 196)
    before = fw.extract(log, 'guard_before', addr - 1, 198)
    after = fw.extract(log, 'guard_after', addr - 1, 198)
    tests = [dict(name='encoder-all-256-port-values', passed=encoder == reference),
             dict(name='all-dense-slots-unique', passed=actual == expected),
             dict(name='all-dense-slots-readable', passed=readback == expected),
             dict(name='invalid-writes-preserve-cache-and-neighbor-bytes', passed=before == after)]
    # Run physical event path through a press, ROM remap and release.
    t = classic.Physical(fw, 'cache-release-after-remap')
    t.map((1, 2), 4); t.event((1, 2), True, 100); t.check('pressed', classic.packet(0, 4))
    t.map((1, 2), 5); t.event((1, 2), False, 110); t.check('released', classic.packet())
    result = t.run()
    tests.append(dict(name=result['name'], passed=result['pass_'], checks=result['checks'], hid_send_trace=result['hid_send_trace']))
    report = dict(level='linked SDCC 8051 C52 model', physical_switches=len(physical),
                  dense_slots=len(positions), invalid_positions_tested=len(invalid),
                  image_sha256=digest(fw.image), linked_map_sha256=digest(fw.build / 'ajazz_ak820_vial.map'),
                  runner_sha256=digest(Path(__file__)), simulator_sha256=digest(args.s51),
                  source_sha256={str(path.relative_to(ROOT)): digest(path) for path in (BOARD / 'config.h', BOARD / 'info.json', BOARD / 'keymaps/vial/vial.json')},
                  tests=tests, stack=stack, hardware_validated=False,
                  limits='Source mappings and simulator model only; no physical pins, USB, IRQ overlap, durable NVM or hardware timing tested.',
                  passed=all(test['passed'] for test in tests))
    (fw.output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': report['passed'], 'tests': tests}, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
