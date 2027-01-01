"""Focused linked C52 predicate contracts; check(fw) returns JSON-safe evidence.

Cycles include the simulator's call trampoline. This is not a hardware test or
an exhaustive output-domain test. The caller owns image identity and evidence.
"""
import hashlib
import re
import struct

from generate import codec


def _memory(space, address, data):
    return f"set memory {space} {address:#x} " + ' '.join(f'{v:#x}' for v in data)


def _row(trigger=0, replacement=0, layers=0, mods=0, negative=0, suppressed=0, options=0):
    return struct.pack('<HHHBBBB', trigger, replacement, layers, mods, negative, suppressed, options)


def _oracle(row):
    try:
        codec.validate_entry('key_overrides', row)
        return 1
    except ValueError:
        return 0


def _rows():
    # Explicit anchors also validate the codec assumptions independently.
    anchors = [(_row(), 1), (_row(4, 4, 0xffff, 0xff, 0x80, 0x55, 0x80), 1),
               (_row(3, 4), 0), (_row(0xa5, 4), 0), (_row(0x104, 4), 0),
               (_row(4, 3), 0), (_row(4, 0x1000), 0),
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


def row_fields(fw):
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


def check(fw):
    """Check focused full-row and output ABI cases on an emitted.Firmware image."""
    if any(0x2600 <= a <= 0x2700 for a in fw.code):
        raise ValueError('Simulator trampoline overlaps linked code')
    rows = _rows()
    # 0xf7..0xff exercise row crossings; 0xf7 specifically makes (+3)+6 carry.
    row_inputs = [(0x2820, row) for row in rows]
    row_inputs += [(0x2800 + low, row) for low in range(0xf7, 0x100)
                   for row in (rows[1], rows[3], rows[6], rows[7])]
    row_cases = [((address, row), carry, _oracle(row))
                 for address, row in row_inputs for carry in (0, 1)]
    outputs = (0, 1, 3, 4, 0xa4, 0xa5, 0xc2, 0xc3, 0xcd, 0xdf, 0xe0, 0xe7, 0xe8,
               0x100, 0x1000, 0x1004, 0x10a5, 0x10e0, 0x1fff, 0x2000,
               0x4fff, 0x5000, 0x50bf, 0x50c0, 0x5200, 0x5205, 0x5206, 0x527f,
               0x7000, 0x7010, 0x7011, 0x7014, 0x701d, 0x701e, 0x7700, 0x770f,
               0x7710, 0x7820, 0x782d, 0x782e, 0x7c10, 0x7c15, 0x7c16,
               0x7c53, 0x7c57, 0x7c58, 0x7c5a, 0x7c5f, 0x7c60,
               0x7c70, 0x7c73, 0x7c74, 0x7c79, 0x7c7b, 0x7c7c, 0xffff)
    output_cases = [(v, carry, int(codec.generated_output_valid(v)))
                    for v in outputs for carry in (0, 1)]
    report = row_fields(fw)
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
