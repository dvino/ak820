#!/usr/bin/env python3
"""Exhaustive linked CPU check of Magic flag projection; no device access."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('emitted', ROOT / 'tests/ak820_emitted/run.py')
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)


def command_cases(fw, failures, esc_caps):
    # Positive commands force a flag on, negative ones force it off.
    # A toggle derives both sides from the previous left value, even
    # when only the right side was selected in Vial.
    switch = {0x7000: 1, 0x7001: -1, 0x7003: -2, 0x7004: 2,
              0x7005: 4, 0x7006: -4, 0x7007: 8, 0x7008: -8,
              0x7009: -16, 0x700a: 16, 0x700c: 32, 0x700d: -32,
              0x700e: 64, 0x700f: -64, 0x7014: 12, 0x7015: -12,
              0x7017: 256, 0x7018: -256, 0x7019: 512, 0x701a: -512,
              0x701b: 768, 0x701c: -768}
    toggle = {0x7002: 1, 0x700b: 16, 0x7010: 64, 0x7016: 12, 0x701d: 768}
    if esc_caps:
        switch.update({0x7020: 0x800, 0x7021: -0x800})
        toggle[0x7022] = 0x800
    count = 0
    for initial in (0, 0x3ff, 0x104, 0x208, 0x155, 0xfeaa):
        commands, expected = fw.initialize(), []
        for code in (*range(0x6fff, 0x7024), 0x7101):
            for down in (0, 1):
                commands += fw.call('_ak820_magic_configure', initial)
                commands += fw.write('_ak820_gui_process_PARM_2', [down])
                commands += fw.call('_ak820_gui_process', code)
                label = f'cmd-{initial}-{code}-{down}'
                value = initial
                if down and code in switch:
                    flag = switch[code]
                    value = initial | flag if flag > 0 else initial & ~(-flag)
                if down and code in toggle:
                    mask = toggle[code]
                    value = initial & ~mask if initial & (mask & -mask) else initial | mask
                for name, result in (('_keymap_config', [value & 255, value >> 8]),
                                     ('_alt_gui_mask', [(value & 4) | ((value & 8) << 3)]),
                                     ('_ctrl_gui_mask', [((value >> 8) & 1) | ((value >> 5) & 16)])):
                    tag = label + name
                    commands += fw.dump_symbol(tag, name, len(result))
                    expected.append((tag, fw.address(name), result))
                count += 1
        log, _ = fw.execute(f'commands-{initial}', commands)
        for tag, address, result in expected:
            actual = fw.extract(log, tag, address, len(result))
            if actual != result:
                failures.append(dict(label=tag, expected=result, actual=actual))
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--s51', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--esc-caps', action='store_true')
    args = parser.parse_args()
    fw = emitted.Firmware(args.build_dir.resolve(), args.s51.resolve(), args.output_dir.resolve())
    flags_bits = ('_ak820_mac_mode', '_ctrl_gui_swapped', '_gui_disabled')
    if args.esc_caps:
        flags_bits += ('_ak820_ec_swap',)
    failures = []
    count = 0
    for upper in (0, 0xfc00):
        for start in range(0, 1024, 128):
            commands = fw.initialize()
            expected = []
            for low in range(start, start + 128):
                flags = upper | low
                commands += fw.call('_ak820_magic_configure', flags)
                values = (('_keymap_config', [flags & 255, flags >> 8]),
                          ('_alt_gui_mask', [(flags & 4) | ((flags & 8) << 3)]),
                          ('_ctrl_gui_mask', [((flags >> 8) & 1) | ((flags >> 5) & 16)]))
                for name, value in values:
                    label = f'magic-{flags}-{name}'
                    commands += fw.dump_symbol(label, name, len(value))
                    expected.append((label, fw.address(name), value, None))
                expected_bits = ((flags & 12) == 12, (flags & 768) == 768, bool(flags & 16))
                if args.esc_caps:
                    expected_bits += (bool(flags & 0x800),)
                for name, value in zip(flags_bits, expected_bits, strict=True):
                    bit = fw.address(name)
                    address = 0x20 + bit // 8
                    label = f'magic-{flags}-{name}'
                    commands += fw.dump(label, 'iram', address, 1)
                    expected.append((label, address, [int(value)], bit % 8))
                count += 1
            log, _ = fw.execute(f'magic-{upper}-{start}', commands)
            for label, address, value, bit in expected:
                actual = fw.extract(log, label, address, len(value))
                if bit is not None:
                    actual = [(actual[0] >> bit) & 1]
                if actual != value:
                    failures.append({'label': label, 'expected': value, 'actual': actual})
    extra = command_cases(fw, failures, args.esc_caps)
    report = {'pass': not failures, 'cases': count, 'commands': extra, 'failures': failures,
              'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
              'source_sha256': hashlib.sha256((ROOT / 'quantum/action_util.c').read_bytes()).hexdigest(),
              'hardware_validated': False, 'physical_device_commands': 0}
    (fw.output / 'magic-results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
