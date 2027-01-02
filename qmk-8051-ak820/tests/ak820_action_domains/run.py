#!/usr/bin/env python3
"""Offline linked 8051 action-domain and ABI checks; no device access."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'util'))
import ak820_extension_settings as codec
import combo_input
import tap_gate
spec = importlib.util.spec_from_file_location('ak820_emitted_runner', ROOT / 'tests/ak820_emitted/run.py')
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)

def _memory(space, address, data):
    return f"set memory {space} {address:#x} " + ' '.join(f'{v:#x}' for v in data)


def _row(trigger=0, replacement=0, layers=0, mods=0, negative=0, suppressed=0, options=0):
    return struct.pack('<HHHBBBB', trigger, replacement, layers, mods, negative, suppressed, options)


def base_output(x, modifiers):
    return x == 0 or (0 <= x < 0x2000 and (4 <= (x & 255) <= 0xa4 or ((x & 255) == 0 and x >> 8 != 16) or (0xe0 <= (x & 255) <= 0xe7 and (modifiers or x >> 8 != 16))))


def generated(x):
    if x < 0x2000:
        return base_output(x, True) or (x >> 8 != 16 and extra(x & 255))
    if 0x5200 <= x < 0x5300:
        if x & 0xE0 == 0xA0:
            return (x & 15) != 0
        return (x & 31) < 6
    return (0x5000 <= x < 0x50c0 or 0x7000 <= x <= 0x701d or 0x7020 <= x <= 0x7022 or 0x7700 <= x <= 0x770f
            or 0x7800 <= x <= 0x7806 or 0x7e00 <= x <= 0x7e02
            or 0x7820 <= x <= 0x782d or 0x7c10 <= x <= 0x7c16 or 0x7c18 <= x <= 0x7c1e
            or 0x7c50 <= x <= 0x7c58
            or 0x7c5a <= x <= 0x7c5f or 0x7c70 <= x <= 0x7c73 or 0x7c77 <= x <= 0x7c7b)


def extra(x):
    return 0xa5 <= x <= 0xc2 or 0xcd <= x <= 0xdf


def trigger(x):
    return x == 0 or 4 <= x <= 0xa4 or extra(x)


def replacement(x):
    return base_output(x,False) or (x < 0x2000 and x >> 8 != 16 and extra(x & 255))


def _oracle(row):
    t, r = struct.unpack_from('<HH',row)
    return int(trigger(t) and replacement(r) and not row[9] & 64)


def _rows():
    # Explicit anchors also validate the codec assumptions independently.
    anchors = [(_row(), 1), (_row(4, 4, 0xffff, 0xff, 0x80, 0x55, 0x80), 1),
               (_row(3, 4), 0), (_row(0xa5, 4), 1), (_row(0x104, 4), 0),
               (_row(0xcd,0xdf), 1), (_row(0xdc,0x1fe7), 1), (_row(0xc3,4), 0), (_row(4,0x1cd),1), (_row(4,0x10a5),0), (_row(4,0x10cd),0), (_row(4, 3), 0), (_row(4, 0x1000), 0),
               (_row(4, 4, options=0x40), 0), (_row(4, 4, options=0xbf), 1)]
    for row, expected in anchors:
        if _oracle(row) != expected:
            raise AssertionError(f'Host oracle disagrees with anchor {row.hex()}')
    rows = [r for r, _ in anchors]
    rows += [_row(trigger=t, replacement=4, layers=0xa55a, mods=0x81,
                  negative=0x42, suppressed=0xff, options=0x80)
             for t in (0, 1, 3, 4, 0xa4, 0xa5, 0xe0, 0xff, 0x100, 0x104, 0xffff)]
    rows += [_row(4, v, 0x1234, 0x56, 0x78, 0x9a, 0x80)
             for v in (0, 1, 3, 4, 0xa4, 0xa5, 0xdf, 0xe0, 0xe7, 0xe8,
                       0xff, 0x100, 0x1000, 0x1004, 0x10e0, 0x1f00, 0x1fe7, 0x2000, 0xffff)]
    rows += [_row(4, 4, 0xffff, 0xff, 0xff, 0xff, o)
             for o in (0, 1, 2, 4, 8, 0x10, 0x20, 0x40, 0x80, 0xbf, 0xc0, 0xff)]
    # Every byte is independently nonzero, including high/reserved bits.
    for index in range(10):
        for value in (1, 0x40, 0x80, 0xff):
            raw = bytearray(_row(4, 4))
            raw[index] = value
            rows.append(bytes(raw))
    return rows


def row_fields(fw, output):
    """Exhaust triggers and options with a nonempty replacement across a page."""
    target = fw.address('_ak820_key_override_valid')
    if any(0x2000 <= a <= 0x2700 for a in fw.code):
        raise ValueError('Occupied trigger trampoline')
    address = 0x28fd
    result = {}
    for field, offset, pages in [('trigger', 0, 256), ('options', 9, 1)]:
        actual, expected = bytearray(), bytearray()
        for start in range(0, pages, 32):
            commands = fw.initialize()
            count = min(32, pages - start)
            for high in range(start, start + count):
                row = bytearray(_row(high << 8 if not offset else 4, 0x1fe7, 0xffff, 0x41, 2, 8, 0x87))
                commands.append(_memory('xram', address, row))
                for low in range(256):
                    row[offset] = low
                    check_codec_row(bytes(row))
                    expected.append(_oracle(bytes(row)))
                # R0 walks the selected byte. Record the returned carry in
                # scratch XRAM, saving R0 independently of the callee ABI.
                dest = address + offset
                code = [0x78, 0, 0x90, dest >> 8, dest & 255, 0xe8, 0xf0,
                        0x90, address >> 8, address & 255, 0xc0, 0, 0x12, target >> 8, target & 255,
                        0xd0, 0, 0xe4, 0x33, 0x75, 0x83, 0x30 + high - start, 0x88, 0x82,
                        0xf0, 8, 0xe8, 0x70, 0, 2, 0x27, 0]
                code[-4] = (2 - (len(code) - 3)) & 255
                commands += [_memory('rom', 0x2000, code), 'run 0x2000 0x2700']
            commands += fw.dump(field, 'xram', 0x3000, 256 * count)
            log, _ = fw.execute(f'row_{field}_{start}', commands)
            runs = log.split('\nrun 0x2000 0x2700\n')[1:]
            if len(runs) != count or any(r.count('Stop at 0x002700:') != 1 for r in runs):
                raise AssertionError('Incomplete row sweep')
            actual.extend(fw.extract(log, field, 0x3000, 256 * count))
        if actual != expected or len(actual) != 256 * pages:
            raise AssertionError(f'Linked {field} results differ')
        (output/(field+'.bin')).write_bytes(actual)
        result[field] = dict(cases=len(actual), accepted=sum(actual),
                             results_sha256=hashlib.sha256(actual).hexdigest())
    return result


def _check_batch(fw, name, cases, override):
    target = '_ak820_key_override_valid' if override else '_ak820_output_valid'
    commands = fw.initialize()
    regs = [0x19, 0x2a, 0x3b, 0x4c, 0x5d, 0x6e, 0x7f, 0x91]
    for i, (arg, initial_carry, expected) in enumerate(cases):
        label = f'contract_{name}_{i}'
        commands += [_memory('iram', 0, regs), _memory('sfr', 0x81, [fw.initial_sp]),
                     _memory('sfr', 0xd0, [initial_carry << 7]),
                     _memory('sfr', 0xf0, [0 if override else 0x5a])]
        if override:
            address, row = arg
            commands += [_memory('xram', address, row)]
        else:
            address = arg
        commands += [_memory('sfr', 0x82, [address & 255, address >> 8]),
                     f'echo @@start_{label}'] + fw.call(target) + [f'echo @@end_{label}']
        commands += fw.dump(label + '_psw', 'sfr', 0xd0, 1)
        # A plain SP dump uses a symbolic row in uCsim. Request hex explicitly.
        commands += [f'echo @@{label}_sp', 'dump /h sfr 0x81 0x81 16']
        if override:
            commands += fw.dump(label + '_row', 'xram', address, 10)
        else:
            commands += fw.dump(label + '_regs', 'iram', 0, 8)
            commands += fw.dump(label + '_b', 'sfr', 0xf0, 1)
            commands += fw.dump(label + '_dptr', 'sfr', 0x82, 2)
    log, _ = fw.execute('actions_contract_' + name, commands)
    results, cycles = bytearray(), []
    for i, (arg, initial_carry, expected) in enumerate(cases):
        label = f'contract_{name}_{i}'
        start, end = f'\n@@start_{label}\n', f'\n@@end_{label}\n'
        if log.count(start) != 1 or log.count(end) != 1:
            raise AssertionError(f'{label}: missing timing markers')
        block = log.split(start, 1)[1].split(end, 1)[0]
        ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', block)
        if block.count('Stop at 0x002700:') != 1 or len(ticks) != 1 or int(ticks[0]) == 0 or int(ticks[0]) % 12:
            raise AssertionError(f'{label}: incomplete run')
        cycles.append(int(ticks[0]) // 12)
        actual = (fw.extract(log, label + '_psw', 0xd0, 1)[0] >> 7) & 1
        sp = re.findall(rf'(?m)^@@{label}_sp\ndump /h sfr 0x81 0x81 16\n0x81 +([0-9a-f]{{2}}) .$', log)
        if actual != expected or sp != [f'{fw.initial_sp:02x}']:
            raise AssertionError(f'{label}: predicate or SP mismatch; carry={initial_carry}, input={arg!r}')
        if override:
            address, row = arg
            if fw.extract(log, label + '_row', address, 10) != list(row):
                raise AssertionError(f'{label}: input row changed')
        else:
            if (fw.extract(log, label + '_regs', 0, 8) != regs or
                fw.extract(log, label + '_b', 0xf0, 1) != [0x5a] or
                fw.extract(log, label + '_dptr', 0x82, 2) != [arg & 255, arg >> 8]):
                raise AssertionError(f'{label}: register preservation failed')
        results.append(actual)
    return results, cycles


def check(fw,output):
    """Check focused full-row and output ABI cases on an emitted.Firmware image."""
    if any(0x2600 <= a <= 0x2700 for a in fw.code):
        raise ValueError('Simulator trampoline overlaps linked code')
    rows = _rows()
    for row in rows:
        check_codec_row(row)
    # 0xf7..0xff exercise row crossings; 0xf7 specifically makes (+3)+6 carry.
    row_inputs = [(0x2820, row) for row in rows]
    row_inputs += [(0x2800 + low, row) for low in range(0xf7, 0x100)
                   for row in (rows[1], rows[3], rows[6], rows[7])]
    row_cases = [((address, row), carry, _oracle(row))
                 for address, row in row_inputs for carry in (0, 1)]
    outputs = (0, 1, 3, 4, 0xa4, 0xa5, 0xc2, 0xc3, 0xcd, 0xdf, 0xe0, 0xe7, 0xe8,
               0x100, 0x1000, 0x1004, 0x10a5, 0x10e0, 0x1fff, 0x2000,
               0x4fff, 0x5000, 0x50bf, 0x50c0, 0x5200, 0x5205, 0x5206, 0x527f, 0x5280, 0x5285, 0x5286, 0x52a0, 0x52a1, 0x52af, 0x52b0, 0x52b1, 0x52bf, 0x52c0, 0x52c5, 0x52c6, 0x52df, 0x52e0, 0x52e5, 0x52e6, 0x7c58, 0x7c59, 0x7c76, 0x7c77, 0x7c78, 0x7c79,
               0x7000, 0x7010, 0x7011, 0x7014, 0x701d, 0x701e, 0x701f, 0x7020, 0x7021, 0x7022, 0x7023, 0x7700, 0x770f,
               0x7710, 0x77ff, 0x7800, 0x7801, 0x7805, 0x7806, 0x7807, 0x781f, 0x7820, 0x782d, 0x782e, 0x7c10, 0x7c15, 0x7c16,
               0x7c17, *range(0x7c18, 0x7c20),
               0x7c4f, 0x7c50, 0x7c51, 0x7c52, 0x7c53, 0x7c57, 0x7c58, 0x7c5a, 0x7c5f, 0x7c60,
               0x7c70, 0x7c73, 0x7c74, 0x7c79, 0x7c7b, 0x7c7c, 0x7dff, 0x7e00, 0x7e01, 0x7e02, 0x7e03, 0xffff)
    output_cases = [(v, carry, int(generated(v)))
                    for v in outputs for carry in (0, 1)]
    report = row_fields(fw, output)
    for name, cases, override in [('key_override', row_cases, True), ('output', output_cases, False)]:
        result, cycles = bytearray(), []
        for start in range(0, len(cases), 64):
            bits, times = _check_batch(fw, f'{name}_{start:04d}', cases[start:start + 64], override)
            result.extend(bits)
            cycles.extend(times)
        report[name] = {'cases': len(cases), 'accepted': sum(result),
                        'results_sha256': hashlib.sha256(result).hexdigest(),
                        'cycles': {'min': min(cycles), 'max': max(cycles), 'sum': sum(cycles),
                                   'unit': 'C52 machine cycles, including trampoline'}}
    return report

def check_codec_row(row):
    try:
        result = codec.validate_entry('key_overrides', row)
    except ValueError:
        valid = False
    else:
        if result != row:
            raise AssertionError('Codec changed accepted row')
        valid = True
    if valid != bool(_oracle(row)):
        raise AssertionError(f'Codec row mismatch: {row.hex()}')


def collect(fw, override):
    target = fw.address('_ak820_key_override_valid' if override else '_ak820_output_valid')
    if any(0x2000 <= a <= 0x2700 for a in fw.code):
        raise ValueError('Occupied trampoline')
    truth = bytearray()
    for start in range(0, 256, 32):
        commands = fw.initialize()
        for high in range(start, start + 32):
            stub = [0x78, 0]
            if override:
                commands.append(_memory('xram', 0x2800, [0, 0, 0, high] + [0] * 6))
                stub += [0x90, 0x28, 2, 0xe8, 0xf0, 0x75, 0x82, 0]
            else:
                stub += [0x88, 0x82, 0x75, 0x83, high]
            stub += [0xc0, 0, 0x12, target >> 8, target & 255, 0xd0, 0, 0xe4, 0x33, 0x75, 0x83, 0x30 + high - start, 0x88, 0x82, 0xf0, 8, 0xe8, 0x70, 0, 2, 0x27, 0]
            stub[-4] = (2 - (len(stub) - 3)) & 255
            commands += [_memory('rom', 0x2000, stub), 'run 0x2000 0x2700']
        commands += fw.dump('domain', 'xram', 0x3000, 8192)
        log, _ = fw.execute(f'domain_{int(override)}_{start}', commands)
        runs = log.split('\nrun 0x2000 0x2700\n')[1:]
        if len(runs) != 32 or any(r.count('Stop at 0x002700:') != 1 for r in runs):
            raise AssertionError('Incomplete domain sweep')
        truth.extend(fw.extract(log, 'domain', 0x3000, 8192))
    if len(truth) != 65536 or any(v not in (0, 1) for v in truth):
        raise AssertionError('Invalid domain results')
    return bytes(truth)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(build, sim, output):
    listings = sorted((build / 'dce').rglob('*.rst'))
    if not listings:
        raise ValueError('Missing relocated listings')
    files = [build / ('ajazz_ak820_vial.' + ext) for ext in ('ihx', 'map', 'mem')] + listings + [sim, Path(codec.__file__).resolve(), Path(__file__).resolve(), Path(emitted.__file__).resolve(), Path(combo_input.__file__).resolve(), Path(tap_gate.__file__).resolve(), ROOT / 'util/ak820_linked_inventory.py']
    before = {str(p): digest(p) for p in files}
    output.mkdir(parents=False, exist_ok=False)
    fw = emitted.Firmware(build, sim, output)
    report = {'image_sha256': before[str(files[0])], 'map_sha256': before[str(files[1])], 'simulator_sha256': before[str(sim)], 'inputs_sha256': before, 'hardware_validated': False, 'physical_device_commands': 0, 'domains': {}}
    for override, name, oracle, model in ((False, 'generated', generated, codec.generated_output_valid), (True, 'override', replacement, codec.override_replacement_valid)):
        expected = bytes(int(bool(oracle(i))) for i in range(65536))
        coded = bytes(int(bool(model(i))) for i in range(65536))
        if coded != expected:
            first = next(i for i in range(65536) if coded[i] != expected[i])
            raise AssertionError(f'{name} codec/oracle mismatch at {first:#06x}')
        actual = collect(fw, override)
        if actual != expected:
            first = next(i for i in range(65536) if actual[i] != expected[i])
            raise AssertionError(f'{name} linked/oracle mismatch at {first:#06x}')
        if override:
            for i in range(65536):
                check_codec_row(_row(0, i))
        (output / (name + '.bin')).write_bytes(actual)
        report['domains'][name] = {'cases': len(actual), 'accepted': sum(actual), 'sha256': hashlib.sha256(actual).hexdigest()}
    report['physical_combo_input'] = combo_input.check(build)
    report['tap_dance_rows'] = tap_gate.check(fw)
    report['contracts'] = check(fw, output)
    for name in ('trigger', 'options'):
        data = (output / (name + '.bin')).read_bytes()
        if any(v not in (0, 1) for v in data):
            raise AssertionError('Invalid row sweep bytes')
    if before != {str(p): digest(p) for p in files}:
        raise ValueError('Input changed during test')
    (output / 'checks.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report['domains'], sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'sim', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    run(args.build.resolve(strict=True), args.sim.resolve(strict=True), args.output.absolute())
