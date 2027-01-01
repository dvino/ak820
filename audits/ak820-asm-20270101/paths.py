#!/usr/bin/env python3
"""Exercise the three changed paths in both linked main images, offline only."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'audits/ak820-ralloc-20270101'))
from rgb_usb import config, emitted, HELPER, load_json, require, sha, verify


def run(fw, name, cases):
    cmd = fw.initialize()
    expected = []
    labels = []
    for label, setup, call, checks in cases:
        cmd += setup + ['echo @@timed_' + label] + call + ['echo @@stop_' + label]
        labels.append(label)
        for tag, addr, data in checks:
            marker = 'check_' + label + '_' + tag
            if isinstance(addr, str):
                cmd += fw.dump_symbol(marker, addr, len(data))
                addr = fw.address(addr)
            else:
                cmd += fw.dump(marker, 'sfr' if addr < 256 else 'xram', addr, len(data))
            expected.append((marker, addr, data))
    log, _ = fw.execute(name, cmd)
    samples = re.findall(r'(?ms)^@@timed_(\w+)\n(.*?)^@@stop_\1$', log)
    require([label for label, _ in samples] == labels and len(set(labels)) == len(labels), name)
    cycles = {}
    for label, part in samples:
        ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', part)
        require(len(ticks) == 1 and int(ticks[0]) > 0 and not int(ticks[0]) % 12
                and part.count('Stop at 0x002700:') == 1, 'Unexpected stop ' + label)
        cycles[label] = int(ticks[0]) // 12
    blocks = re.split(r'(?m)(?=^@@check_)', log)[1:]
    for block, (label, addr, data) in zip(blocks, expected, strict=True):
        actual = fw.extract(block, label, addr, len(data))
        if addr == 0xd0:
            actual = [actual[0] >> 7]
        require(actual == data, f'{name} {label} expected {data}, got {actual}')
    return cycles


def leader(fw):
    # Packed main keyrecord, KEY_EVENT and QK_LEAD. Include synthetic holes
    # because the suppression table spans the full logical matrix.
    addr = 0x1afc
    for row in (*range(16), 16, 255):
        for col in (*range(8), 8, 255):
            valid = row < 16 and col < 8
            for event, down in [('press', 1), ('release', 0), ('unowned', 0)]:
                data = [col, row, 100, 0, 1, down, 0, 0x58, 0x7c]
                mask = [0] * 16
                if valid and down:
                    mask[row] = 1 << col
                label = f'row{row}_col{col}_{event}'
                yield (label, [emitted.memory('xram', addr, data)], fw.call('_ak820_leader_process', addr),
                       [('bits', '_leader_suppressed', mask), ('carry', 0xd0, [int(not valid or event == 'unowned')])])


def copies(fw):
    for n in range(256):
        src, dst = 0x18ff, 0x1af7
        values = [(n * 53 + i * 7) & 255 for i in range(n)]
        for changed in (True, False):
            pattern = [0xa5] + values + [0x5a]
            setup = []
            if changed:
                for i in range(0, len(pattern), 32):
                    data = pattern[i:i + 32]
                    setup += [emitted.memory('xram', src - 1 + i, data),
                              emitted.memory('xram', dst - 1 + i, [255 ^ x for x in data])]
            setup += fw.write('_ak820_copy_bytes_PARM_2', src.to_bytes(2, 'little'))
            setup += fw.write('_ak820_copy_bytes_PARM_3', [n])
            yield (f"n{n}_{'changed' if changed else 'equal'}", setup, fw.call('_ak820_copy_bytes', dst),
                   [('dst', dst - 1, [0x5a] + values + [0xa5]), ('src', src - 1, pattern),
                    ('carry', 0xd0, [int(changed and n != 0)])])


def staging(fw):
    types = [('keyboard', 1, 0, 8, 0), ('nkro', 2, 6, 32, 8), ('mouse', 2, 2, 6, 40),
             ('system', 2, 3, 3, 46), ('consumer', 2, 4, 3, 49), ('raw', 3, 0, 32, None)]
    require(fw.symbol_sizes['_input_snapshot'] == 52, 'Unexpected snapshot size')
    for kind, ep, code, size, offset in types:
        for i in range(size + 1):
            # Include every possible source-page split and an aligned buffer.
            src, fifo = 0x1700 - i, 0x1000 + ep * 64
            payload = [code] + [(0x7d + j * 43 + i) & 255 for j in range(1, size)]
            for ie in (0, 128):
                snapshot = [0x3c] * 52
                setup = fw.write('_input_snapshot', snapshot)
                setup += ['fill xram 0x2201 0x2203 0x12', emitted.memory('xram', src, payload),
                          emitted.memory('xram', fifo - 1, [0xa5] * (size + 2)),
                          emitted.memory('sfr', 0xa8, [ie])]
                setup += fw.write('_ak820_usb_send_PARM_2', src.to_bytes(2, 'little'))
                setup += fw.write('_ak820_usb_send_PARM_3', [size])
                setup += fw.write('_ak820_usb_send_PARM_4', [2 if ep == 3 else 1])
                if ep == 3:
                    setup += fw.write('_raw_state', [3])
                else:
                    snapshot[offset:offset + size] = payload
                yield (f'{kind}_{i}_ie{ie}', setup, fw.call('_ak820_usb_send', ep),
                       [('fifo', fifo - 1, [0xa5] + payload + [0xa5]), ('length', 0x2208 + ep, [size]),
                        ('ack', 0x2200 + ep, [0x10]), ('snapshot', '_input_snapshot', snapshot),
                        ('interrupts', 0xa8, [ie])])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'allocator', 'asm', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    sides = ('allocator', 'asm')
    identities = [verify(args.generator, getattr(args, side))[1] for side in sides]
    expected = load_json(ROOT / 'audits/ak820-ralloc-20270101/build-report.json')
    require(identities[0]['ihx_sha256'] == expected['identity']['ihx_sha256'], 'Wrong control')
    simulator = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    args.output.mkdir(parents=True)
    pair = [emitted.Firmware(getattr(args, side), simulator, args.output / side) for side in sides]
    result = dict(format='ak820-asm-paths-1', runner_sha256=sha(Path(__file__)), helper_sha256=sha(HELPER),
                  simulator_sha256=sha(simulator), identities=identities, hardware_validated=False,
                  physical_device_commands=0, columns=sides, unit='C52 machine cycles', tests={})
    for case in (leader, copies, staging):
        before, after = [run(fw, case.__name__, case(fw)) for fw in pair]
        require(before.keys() == after.keys(), 'Mismatched scenarios')
        pairs = {k: [v, after[k]] for k, v in before.items()}
        summary = dict(total=len(pairs), faster=sum(b < a for a, b in pairs.values()),
                       slower=[k for k, (a, b) in pairs.items() if b > a])
        print(case.__name__, summary, flush=True)
        result['tests'][case.__name__] = dict(summary, cycles=pairs)
    require(identities == [verify(args.generator, getattr(args, side))[1] for side in sides], 'Changed images')
    result['passed'] = all(not v['slower'] for v in result['tests'].values())
    (args.output / 'paths.json').write_text(json.dumps(result, indent=2) + '\n')
    require(result['passed'], 'Slower path')


if __name__ == '__main__':
    main()
