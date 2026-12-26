#!/usr/bin/env python3
"""Check the event-copy ABI and modifier owners in the linked C52 image."""
import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('emitted', ROOT / 'tests/ak820_emitted/run.py')
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)


def check_dumps(fw, log, prefix, expected):
    """Match the ordered observations in one pass, masking only PSW status bits."""
    parts = re.split(r'(?m)(?=^@@' + re.escape(prefix) + r'-)', log)[1:]
    if len(parts) != len(expected):
        raise ValueError(f'Incomplete {prefix} trace')
    failures = []
    for block, (label, addr, data) in zip(parts, expected):
        actual = fw.extract(block, label, addr, len(data))
        if label.endswith('-carry'):
            actual = [actual[0] >> 7]
        if actual != data:
            failures.append(dict(label=label, expected=data, actual=actual))
    return failures


def owner_map(fw):
    """Check all 208 owner bits, press/release, repeats and physical bypass."""
    cases = 0
    failures = []
    for macro in (0, 1):
        for add in (0, 1):
            commands = fw.initialize() + fw.write('_ak820_macro_primitive', [macro])
            expected = []
            for index in range(208):
                for present in (0, 1):
                    held = [(i * 43 + index) & 255 for i in range(26)]
                    at, shift = divmod(index, 8)
                    mask = 1 << shift
                    held[at] = (held[at] & ~mask) | (present << shift)
                    commands += fw.write('_ak820_macro_held', held)
                    # SDCC keeps live keycode/index registers across this local
                    # naked function. Validate the caller's whole register bank.
                    regs = [(i * 13 + index) & 255 for i in range(8)]
                    commands += [emitted.memory('iram', 0, regs)]
                    commands += fw.call('_ak820_macro_change', index | (add << 8))
                    label = f'ownership-{cases}'
                    commands += fw.dump(label + '-carry', 'sfr', 0xd0, 1)
                    commands += fw.dump(label + '-registers', 'iram', 0, len(regs))
                    commands += fw.dump_symbol(label + '-map', '_ak820_macro_held', len(held))
                    if macro and add != present:
                        held[at] ^= mask
                    expected.append((label + '-carry', 0xd0, [int(not macro or add != present)]))
                    expected.append((label + '-registers', 0, regs))
                    expected.append((label + '-map', fw.address('_ak820_macro_held'), held))
                    cases += 1
            log, _ = fw.execute(f'ownership-{macro}-{add}', commands)
            failures.extend(check_dumps(fw, log, 'ownership', expected))
    return cases, failures


def packet_identity(fw):
    """Exercise all 256 values of each generic pointer byte independently."""
    expected = []
    packet = fw.address('_raw_buffer')
    commands = fw.initialize()
    for shift in (0, 8, 16):
        for value in range(256):
            pointer = (packet & ~(255 << shift)) | (value << shift)
            label = f'packet-{shift}-{value}-carry'
            commands += fw.call('_ak820_is_raw_packet', pointer)
            commands += fw.dump(label, 'sfr', 0xd0, 1)
            expected.append((label, 0xd0, [int(pointer == packet)]))
    log, _ = fw.execute('packet-identity', commands)
    return len(expected), check_dumps(fw, log, 'packet', expected)


def encoder(fw):
    """Exercise the actual port sample, pulse accumulator and both event directions."""
    pins = (ROOT / 'keyboards/ajazz/ak820/config.h').read_text()
    for pad, bit in (('A', 1), ('B', 0)):
        if not re.search(r'^#define ENCODERS_PAD_' + pad + r' +\{ *PORT7_' + str(bit) + r' *\} *$', pins, re.M):
            raise ValueError('The fixed encoder input no longer matches the configured pins')
    def port(state):
        return ((state & 1) << 5) | ((state & 2) << 3)
    # Gray cycle follows the configured direction. A skipped state has
    # zero weight and a bounce cancels the preceding transition.
    cycle = (0, 1, 3, 2)
    commands = fw.initialize() + fw.write('_vial_unlock_in_progress', [1])
    expected = []
    events = [name for name in fw.symbols if name.startswith('_encoder_exec_mapping_dummy_event_')]
    if len(events) != 1:
        raise ValueError(f'Expected one encoder event storage slot, found {events}')
    event = events[0]
    cases = 0
    for previous in range(4):
        commands += [emitted.memory('sfr', 0xf1, [0xcc | port(previous)])]
        commands += fw.call('_encoder_init')
        label = f'encoder-start-{previous}'
        commands += fw.dump(label + '-port', 'sfr', 0xf1, 1)
        commands += fw.dump_symbol(label + '-state', '_encoder_state', 1)
        expected += [(label + '-port', 0xf1, [0xc3 | port(previous)]),
                     (label + '-state', fw.address('_encoder_state'), [previous])]
        cases += 1
        for current in range(4):
            step = (cycle.index(current) - cycle.index(previous)) % 4
            delta = (0, -1, 0, 1)[step]
            for pending in (-1, 0, 1):
                commands += fw.write('_encoder_state', [previous])
                commands += fw.write('_encoder_pulses', [pending & 255])
                commands += fw.write(event, [0xa5] * 6)
                commands += [emitted.memory('sfr', 0xf1, [0xc3 | port(current)])]
                commands += fw.clock(0x1345) + fw.call('_encoder_read')
                label = f'encoder-read-{cases}'
                pulses = pending + delta
                triggered = abs(pulses) == 2
                observed_event = ([0, 0xfd if pulses < 0 else 0xfc, 0x45, 0x13,
                                   2 if pulses < 0 else 3, 0] if triggered else [0xa5] * 6)
                commands += fw.dump(label + '-changed', 'sfr', 0x82, 1)
                expected.append((label + '-changed', 0x82, [int(triggered)]))
                for field, data in (('_encoder_state', [previous if previous == current else previous * 4 + current]),
                                    ('_encoder_pulses', [0 if triggered else pulses & 255]),
                                    (event, observed_event)):
                    commands += fw.dump_symbol(label + field, field, len(data))
                    expected.append((label + field, fw.address(field), data))
                cases += 1
    log, _ = fw.execute('encoder', commands)
    return cases, check_dumps(fw, log, 'encoder', expected)


def debounce(fw):
    """Check the changed result as well as the cooked bytes at the 5 ms boundary."""
    commands = fw.initialize()
    expected = []
    raw, cooked = 0x18fc, 0x1af7
    rows = [0] * 16
    commands += [emitted.memory('xram', cooked, rows)]
    cases = 0
    for bit in range(128):
        changed = rows.copy()
        changed[bit >> 3] ^= 1 << (bit & 7)
        commands += [emitted.memory('xram', raw, changed)]
        # Re-publishing identical input must not schedule duplicate actions.
        for elapsed, ready in ((0, 1), (4, 0), (5, 0), (6, 0), (7, 1), (12, 0)):
            commands += fw.clock(0xfffc + bit * 16 + elapsed)
            commands += fw.write('_debounce_PARM_2', cooked.to_bytes(3, 'little'))
            commands += fw.write('_debounce_PARM_3', [16]) + fw.write('_debounce_PARM_4', [ready])
            commands += fw.call('_debounce', raw)
            label = f'debounce-{bit}-{elapsed}'
            commands += fw.dump(label + '-changed', 'sfr', 0x82, 1)
            commands += fw.dump(label + '-rows', 'xram', cooked, 16)
            expected.append((label + '-changed', 0x82, [int(elapsed == 5)]))
            expected.append((label + '-rows', cooked, rows if elapsed < 5 else changed))
            cases += 1
        rows = changed
    log, _ = fw.execute('debounce', commands)
    return cases, check_dumps(fw, log, 'debounce', expected)


def matrix_snapshot(fw):
    """Check all row masks, both IRQ states, no frame and a page-crossing destination."""
    masks = [0x3f, 0x2f, 0x3f, 0x1f, 0x1f, 0x3f, 0x1f, 0x1f,
             0x1f, 0x3f, 0x3f, 0x3f, 0x07, 0x3f, 0x3c, 0x2e]
    dest = 0x18f8
    zero = [0] * 16
    full = [255] * 16
    cases = 0
    failures = []
    for irq in (0xdb, 0xfb):
        commands = fw.initialize()
        expected = []
        patterns = [(0, full, zero), (0, zero, masks), (1, full, masks),
                    (1, full, zero), (1, zero, masks), (1, zero, full)]
        for bit in range(128):
            row, col = divmod(bit, 8)
            down = zero.copy()
            down[row] = 1 << col
            up = full.copy()
            up[row] ^= 1 << col
            patterns.extend([(1, down, zero), (1, up, masks)])
        for ready, source, before in patterns:
            after = [v & mask for v, mask in zip(source, masks)] if ready else before
            commands += [emitted.memory('sfr', 0xe8, [irq]),
                         emitted.memory('xram', dest - 1, [0xa5] + before + [0x5a])]
            commands += fw.write('_ak820_scan_rows', source) + fw.write('_ak820_scan_ready', [ready])
            commands += fw.call('_ak820_matrix_snapshot', dest)
            for name, space, addr, data in (
                    ('changed', 'sfr', 0x82, [int(after != before)]),
                    ('irq', 'sfr', 0xe8, [irq]),
                    ('ready', 'xram', fw.address('_ak820_scan_ready'), [0]),
                    ('source', 'xram', fw.address('_ak820_scan_rows'), source),
                    ('rows', 'xram', dest - 1, [0xa5] + after + [0x5a])):
                label = f'snapshot-{cases}-{name}'
                commands += fw.dump(label, space, addr, len(data))
                expected.append((label, addr, data))
            cases += 1
        log, _ = fw.execute(f'snapshot-{irq}', commands)
        failures.extend(check_dumps(fw, log, 'snapshot', expected))
    return cases, failures


def byte_operations(fw):
    """Check all byte counts, untouched guards and both DPTR page carries."""
    failures = []
    cases = 0
    for name in ('_ak820_copy_bytes', '_ak820_zero_bytes'):
        copy = name == '_ak820_copy_bytes'
        for first in range(0, 256, 64):
            commands = fw.initialize()
            expected = []
            for n in range(first, first + 64):
                source, dest = (0x18ff, 0x1af7) if n & 1 else (0x1af7, 0x18ff)
                # The endpoints differ in the low and high address bytes. Write
                # a full range even for length zero to catch a wrapped counter.
                pattern = [(i * 73 + n) & 255 for i in range(257)]
                before = [v ^ 0xff for v in pattern]
                for addr, data in ((source, pattern), (dest, before)):
                    for i in range(0, len(data), 32):
                        commands += [emitted.memory('xram', addr - 1 + i, data[i:i+32])]
                if copy:
                    commands += fw.write(name + '_PARM_2', source.to_bytes(2, 'little'))
                commands += fw.write(name + ('_PARM_3' if copy else '_PARM_2'), [n])
                commands += fw.call(name, dest)
                if copy:
                    label = f'bytes-{n}-first-carry'
                    commands += fw.dump(label, 'sfr', 0xd0, 1)
                    expected.append((label, 0xd0, [int(n != 0)]))
                after = before.copy()
                after[1:n+1] = pattern[1:n+1] if copy else [0] * n
                for field, addr, data in (('src', source, pattern), ('dst', dest, after)):
                    label = f'bytes-{n}-{field}'
                    commands += fw.dump(label, 'xram', addr - 1, len(data))
                    expected.append((label, addr - 1, data))
                if copy:
                    # Detect both a late difference and one followed by
                    # equal bytes, which must not clear the changed flag.
                    for change in range(1 + min(n, 2)):
                        if change:
                            index = n - 1 if change == 1 else 0
                            value = pattern[index + 1] ^ (1 << (n & 7))
                            commands += [emitted.memory('xram', dest + index, [value])]
                        commands += fw.write(name + '_PARM_2', source.to_bytes(2, 'little'))
                        commands += fw.write(name + '_PARM_3', [n])
                        commands += fw.call(name, dest)
                        label = f'bytes-{n}-repeat-{change}'
                        commands += fw.dump(label + '-carry', 'sfr', 0xd0, 1)
                        expected.append((label + '-carry', 0xd0, [int(change != 0)]))
                        if change:
                            commands += fw.dump(label, 'xram', dest + index, 1)
                            expected.append((label, dest + index, [pattern[index + 1]]))
                        cases += 1
                cases += 1
            log, _ = fw.execute(f'{name}-{first}', commands)
            failures.extend(check_dumps(fw, log, 'bytes', expected))
    return cases, failures


def modifier_owners(fw):
    """Observe all four public callers, including both banks and macro ownership."""
    failures = []
    cases = 0
    for mode, function in enumerate(('_del_owned_mods', '_add_owned_mods',
                                     '_del_owned_weak_mods', '_add_owned_weak_mods')):
        bank = mode >> 1
        add = mode & 1
        for macro in (0, 1):
            commands = fw.initialize() + fw.write('_ak820_macro_primitive', [macro])
            expected = []
            for mask in range(256):
                refs = [[(i + mask + j) % 4 for i in range(8)] for j in range(2)]
                owners = [0x69 ^ mask, 0x96 ^ mask]
                # Set both banks. A store to the wrong bank must be observable.
                for j, field in enumerate(('_owned_mod_refs', '_owned_weak_refs')):
                    commands += fw.write(field, refs[j])
                commands += fw.write('_macro_mods', owners)
                commands += fw.write('_owned_mods', [0x5a])
                commands += fw.write('_owned_weak_mods', [0xa5])
                commands += fw.call(function, mask)
                for i in range(8):
                    bit = 1 << i
                    if not mask & bit:
                        continue
                    if macro:
                        if bool(owners[bank] & bit) == bool(add):
                            continue
                        owners[bank] ^= bit
                    refs[bank][i] = max(0, refs[bank][i] + (1 if add else -1))
                result = [0x5a, 0xa5]
                result[bank] = sum(1 << i for i, count in enumerate(refs[bank]) if count)
                for field, values in (('_owned_mod_refs', refs[0]), ('_owned_weak_refs', refs[1]),
                                      ('_macro_mods', owners), ('_owned_mods', [result[0]]),
                                      ('_owned_weak_mods', [result[1]])):
                    label = f'owner-{mask}{field}'
                    commands += fw.dump_symbol(label, field, len(values))
                    expected.append((label, fw.address(field), values))
                cases += 1
            log, _ = fw.execute(f'owners-{mode}-{macro}', commands)
            failures.extend(check_dumps(fw, log, 'owner', expected))
    return cases, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--s51', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    fw = emitted.Firmware(args.build_dir.resolve(), args.s51.resolve(), args.output_dir.resolve())
    if max(fw.code) >= 0xc700 or fw.symbol_sizes['_action_exec_PARM_1'] != 6:
        raise ValueError('Requires a production-bounded image with the pinned event ABI')
    # Only simulated XRAM is used. A nonzero high address byte and unrelated
    # first payload byte expose SDCC #4054's erroneous extra dereference.
    source = 0x1f37
    commands = fw.initialize() + fw.write('_vial_unlock_in_progress', [1])
    observations = []
    for row, col in [(0, 0), (1, 3), (15, 7), (0xfd, 0), (0xfc, 0), (0xf0, 0xf0), (0xff, 0xff)]:
        for time in (0, 1, 0x7e85, 0xffff):
            for kind in range(5):
                for pressed in (0, 1):
                    label = 'event-' + str(len(observations))
                    event = [col, row, time & 255, time >> 8, kind, pressed]
                    commands += [emitted.memory('xram', source, event)]
                    commands += fw.call('_ak820_action_exec', source)
                    commands += fw.dump_symbol(label + '-copy', '_action_exec_PARM_1', 6)
                    commands += fw.dump(label + '-input', 'xram', source, 6)
                    observations.append((label, event))
    log, stack = fw.execute('event-copy', commands)
    failures = []
    for label, event in observations:
        actual = fw.extract(log, label + '-copy', fw.address('_action_exec_PARM_1'), 6)
        original = fw.extract(log, label + '-input', source, 6)
        if actual != event or original != event:
            failures.append({'label': label, 'expected': event, 'actual': actual, 'input_after': original})
    counts = {'event_copy_cases': len(observations)}
    for fn in (encoder, matrix_snapshot, debounce, owner_map, packet_identity, byte_operations, modifier_owners):
        count, errors = fn(fw)
        failures.extend(errors)
        counts[fn.__name__ + '_cases'] = count
    paths = [Path(__file__), Path(emitted.__file__), ROOT / 'quantum/action.c', ROOT / 'quantum/action.h',
             ROOT / 'quantum/action_util.c', ROOT / 'quantum/action_util.h',
             ROOT / 'keyboards/ajazz/ak820/ak820_bytes.h', ROOT / 'keyboards/ajazz/ak820/ak820_board.c',
             ROOT / 'quantum/keyboard.c', ROOT / 'quantum/encoder.c', ROOT / 'quantum/vial.c',
             ROOT / 'quantum/debounce/sym_defer_g.c', ROOT / 'quantum/via.c', ROOT / 'quantum/vial.h', ROOT / 'keyboards/ajazz/ak820/config.h']
    report = {
        'pass': not failures, 'cases': sum(counts.values()), **counts, 'failures': failures,
        'hardware_validated': False, 'physical_device_commands': 0,
        'limits': 'C52 input, ownership, packet identity and XDATA operations. No device or IRQ timing proof.',
        'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        'map_sha256': hashlib.sha256((fw.build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
        'simulator_sha256': hashlib.sha256(args.s51.read_bytes()).hexdigest(),
        'source_sha256': {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        **stack,
    }
    (fw.output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return not report['pass']


if __name__ == '__main__':
    raise SystemExit(main())
