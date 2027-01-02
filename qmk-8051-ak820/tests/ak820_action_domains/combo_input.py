#!/usr/bin/env python3
"""Exhaust the linked physical Combo input gate; no device or firmware changes.

check(build_dir) returns a JSON-serializable evidence dictionary. This checks
only the range gate, with r2/r3 supplied as the low/high bytes of code after a
pressed-event path reaches the gate. It does not prove register setup or events.
"""
import hashlib
from pathlib import Path
import re


from ak820_linked_inventory import ihx_bytes


def _one(pattern, text, what):
    found = list(re.finditer(pattern, text, re.M))
    if len(found) != 1:
        raise ValueError(f'Expected exactly one {what}, found {len(found)}')
    return found[0]


def _locate(build, code):
    listing = (build / 'dce/ak820_combo.rst').read_text()
    map_text = (build / 'ajazz_ak820_vial.map').read_text()
    fn = int(_one(r'^C:\s+([0-9A-Fa-f]{8})\s+_ak820_combo_process\s', map_text, 'map function')[1], 16)
    label = _one(r'^\s*([0-9A-Fa-f]{6})\s+\d+\s+_ak820_combo_process:\s*$', listing, 'listing function')
    if int(label[1], 16) != fn:
        raise ValueError('Function address differs between map and listing')
    gate = _one(r'^.*;\s*[^\n]*ak820_combo\.c:\d+:\s*if \(!record->event\.pressed \|\| !COMBO_INPUT\(code\)\) return !held \|\| settle\(\);\s*$', listing, 'physical input gate')
    after = listing[gate.end():]
    next_gate = _one(r'^.*;\s*[^\n]*ak820_combo\.c:\d+:\s*if \(!ak820_nvm_ok\(\)\) return !held \|\| settle\(\);\s*$', after, 'post-gate marker')
    block = after[:next_gate.start()]
    rows = list(re.finditer(r'^\s*([0-9A-Fa-f]{6})\s+((?:[0-9A-Fa-f]{2}\s+)+)\[\d+\]\s+\d+\s+.*$', block, re.M))
    if len(rows) <= 9:
        raise ValueError('Incomplete linked gate listing')
    records = [(int(m[1], 16), bytes.fromhex(m[2])) for m in rows]
    start = records[0][0]
    if start <= fn:
        raise ValueError('Gate is outside function')
    # The next source marker is the accept destination. The first nine
    # instructions are the range gate; its fallthrough is the reject path.
    shapes = (1, 2, 1, 2, 2, 2, 2, 2, 2)
    if tuple(len(b) for _, b in records[:9]) != shapes:
        raise ValueError('Unexpected gate instruction widths')
    expected_opcodes = (0xeb, 0x70, 0xea, 0x24, 0x24, 0x50, 0x24, 0x24, 0x50)
    if tuple(b[0] for _, b in records[:9]) != expected_opcodes:
        raise ValueError('Unsupported gate control flow or instruction')
    cursor = start
    for addr, data in records:
        if addr != cursor:
            raise ValueError('Noncontiguous linked listing')
        if bytes(code.get(addr + i, -1) for i in range(len(data))) != data:
            raise ValueError(f'IHX/listing mismatch at {addr:#x}')
        cursor += len(data)
    reject = records[9][0]
    accept = cursor
    def destination(item):
        addr, b = item
        return addr + len(b) + (b[1] if b[1] < 128 else b[1] - 256)
    if destination(records[1]) != reject or any(destination(records[i]) != accept for i in (5, 8)):
        raise ValueError('Unexpected gate branch destination')
    return start, reject, accept, fn


def _eval(code, start, reject, accept, value, carry):
    pc, a = start, 0
    for _ in range(10):
        if pc == reject:
            return False
        if pc == accept:
            return True
        op = code[pc]
        if op == 0xeb:
            a = value >> 8
            pc += 1
        elif op == 0xea:
            a = value & 255
            pc += 1
        elif op == 0x24:  # ADD ignores the incoming carry.
            total = a + code[pc + 1]
            a, carry = total & 255, int(total > 255)
            pc += 2
        elif op in (0x70, 0x50):
            displacement = code[pc + 1]
            pc += 2
            if (a != 0 if op == 0x70 else carry == 0):
                pc += displacement if displacement < 128 else displacement - 256
        else:
            raise ValueError(f'Unexpected opcode {op:#x} at {pc:#x}')
    raise ValueError('Gate failed to terminate')


def check(build_dir):
    build = Path(build_dir)
    image = build / 'ajazz_ak820_vial.ihx'
    code = ihx_bytes(image)
    start, reject, accept, fn = _locate(build, code)
    actual = bytearray()
    for value in range(65536):
        # Independent C COMBO_INPUT domain: KC_A=0x04, KC_LAUNCHPAD=0xc2.
        expected = 0x04 <= value <= 0xc2 or 0xcd <= value <= 0xdf
        for carry in (0, 1):
            result = _eval(code, start, reject, accept, value, carry)
            if result != expected:
                raise AssertionError(f'COMBO_INPUT mismatch value={value:#06x} carry={carry}: got {result}, expected {expected}')
            actual.append(result)
    return {'cases': len(actual), 'values': 65536, 'initial_carries': [0, 1],
            'accepted_per_carry': sum(actual) // 2, 'function_pc': fn,
            'gate_pc': start, 'reject_pc': reject, 'accept_pc': accept,
            'ihx_sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
            'result_sha256': hashlib.sha256(actual).hexdigest(),
            'scope': 'linked range gate only; assumes pressed event and r2/r3 input'}
