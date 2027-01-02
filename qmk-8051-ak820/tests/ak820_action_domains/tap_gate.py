"""Offline linked tap-dance validator checks using an emitted.Firmware fixture."""
import hashlib
import re
import struct


def _memory(space, address, data):
    return f"set memory {space} {address:#x} " + ' '.join(f'{v:#x}' for v in data)


def _parts(address, row):
    first = min(len(row), 0x10000 - address)
    yield address, row[:first]
    if first < len(row):
        yield 0, row[first:]


def _cases():
    # Anchored output codes are intentionally a sample; the exhaustive output
    # domain is checked separately. Each position exercises short-circuiting.
    rows = []
    for term, valid in ((0, 1), (1, 1), (0x7ffe, 1), (0x7fff, 1),
                        (0x8000, 0), (0x8001, 0), (0xfffe, 0), (0xffff, 0)):
        rows.append((struct.pack('<5H', 4, 0x1fe7, 0x5000, 0x7000, term), valid))
    for position in range(4):
        for code, valid in ((0, 1), (4, 1), (0x1fe7, 1), (0x5000, 1),
                            (0x7000, 1), (1, 0), (3, 0), (0x2000, 0), (0xffff, 0)):
            words = [4, 4, 4, 4, 0x7fff]
            words[position] = code
            rows.append((struct.pack('<5H', *words), valid))
    # Every offset exercises page carry, and address wrap exercises 16-bit DPTR.
    addresses = [0x2820] + list(range(0x28f7, 0x2900)) + list(range(0xfff7, 0x10000))
    return [(address, row, carry, expected) for address in addresses
            for row, expected in rows for carry in (0, 1)]


def check(fw):
    """Return JSON-serializable evidence; raise on simulator or contract failure."""
    if any(0x2600 <= a <= 0x2700 for a in fw.code):
        raise ValueError('Simulator trampoline overlaps linked code')
    target = fw.address('_ak820_tap_dance_valid')
    cases = _cases()
    results, cycles = bytearray(), []
    for start in range(0, len(cases), 64):
        batch = cases[start:start + 64]
        commands = fw.initialize()
        for i, (address, row, carry, _) in enumerate(batch):
            label = f'tap_gate_{start+i}'
            commands += [_memory('iram', 0, [0x19, 0x2a, 0x3b, 0x4c, 0x5d, 0x6e, 0x7f, 0x91]),
                         _memory('sfr', 0x81, [fw.initial_sp]),
                         _memory('sfr', 0xd0, [carry << 7])]
            for addr, data in _parts(address, row):
                commands.append(_memory('xram', addr, data))
            commands += [_memory('sfr', 0x82, [address & 255, address >> 8]),
                         f'echo @@start_{label}'] + fw.call('_ak820_tap_dance_valid') + [f'echo @@end_{label}']
            commands += fw.dump(label + '_psw', 'sfr', 0xd0, 1)
            commands += [f'echo @@{label}_sp', 'dump /h sfr 0x81 0x81 16']
            for part, (addr, data) in enumerate(_parts(address, row)):
                commands += fw.dump(f'{label}_row{part}', 'xram', addr, len(data))
        log, _ = fw.execute(f'tap_gate_{start:04d}', commands)
        for i, (address, row, carry, expected) in enumerate(batch):
            label = f'tap_gate_{start+i}'
            begin, end = f'\n@@start_{label}\n', f'\n@@end_{label}\n'
            if log.count(begin) != 1 or log.count(end) != 1:
                raise AssertionError(f'{label}: missing markers')
            block = log.split(begin, 1)[1].split(end, 1)[0]
            ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', block)
            if block.count('Stop at 0x002700:') != 1 or len(ticks) != 1 or int(ticks[0]) == 0 or int(ticks[0]) % 12:
                raise AssertionError(f'{label}: incomplete run')
            cycles.append(int(ticks[0]) // 12)
            actual = (fw.extract(log, label + '_psw', 0xd0, 1)[0] >> 7) & 1
            sp = re.findall(rf'(?m)^@@{label}_sp\ndump /h sfr 0x81 0x81 16\n0x81 +([0-9a-f]{{2}}) .$', log)
            if actual != expected or sp != [f'{fw.initial_sp:02x}']:
                raise AssertionError(f'{label}: predicate/SP mismatch: address={address:#x}, row={row.hex()}, carry={carry}, actual={actual}, expected={expected}, sp={sp}')
            for part, (addr, data) in enumerate(_parts(address, row)):
                if fw.extract(log, f'{label}_row{part}', addr, len(data)) != list(data):
                    raise AssertionError(f'{label}: input row changed')
            results.append(actual)
    return {'target': '_ak820_tap_dance_valid', 'target_address': target,
            'cases': len(cases), 'accepted': sum(results),
            'results_sha256': hashlib.sha256(results).hexdigest(),
            'initial_carry_states': [0, 1], 'row_bytes': 10,
            'addresses': sorted({c[0] for c in cases}),
            'timeout_values': [0, 1, 0x7ffe, 0x7fff, 0x8000, 0x8001, 0xfffe, 0xffff],
            'output_positions': 4, 'input_immutable': True, 'sp_restored': True,
            'cycles': {'min': min(cycles), 'max': max(cycles), 'sum': sum(cycles),
                       'unit': 'C52 machine cycles, including trampoline'},
            'scope': 'linked CPU simulation; sampled outputs, not exhaustive output domain',
            'hardware_validated': False}
