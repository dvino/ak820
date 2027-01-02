"""Narrow offline proof and rewrite of six linked helper DPTR loads.

Inputs must be authenticated by short.modules; entries must include all possible
code entries, including computed dispatch and labels. No files are written here.
"""
from dataclasses import replace
import re

from link import require

# One-based source lines, exact operand/encoding, including the anchor.
WINDOWS = (
    ('quantum/vial.asm', 'ak820_outline_0062', 665, (
        ('mov', 'dptr,#(_raw_buffer+0x0002)', None), ('movx', 'a,@dptr', 'e0'),
        ('mov', 'r7,a', 'ff'), ('mov', 'dptr,#(_raw_buffer+0x0003)', None))),
    ('quantum/vialrgb.asm', 'ak820_outline_0085', 696, (
        ('mov', 'dptr,#(_raw_buffer+0x0002)', None), ('movx', 'a,@dptr', 'e0'),
        ('mov', 'r7,a', 'ff'), ('mov', 'dptr,#(_raw_buffer+0x0003)', None))),
    ('quantum/via.asm', 'ak820_outline_0089', 633, (
        ('mov', 'dptr,#(_raw_buffer+0x0001)', None), ('movx', 'a,@dptr', 'e0'),
        ('mov', 'r5,a', 'fd'), ('mov', 'dptr,#(_raw_buffer+0x0002)', None),
        ('movx', 'a,@dptr', 'e0'), ('mov', 'r4,a', 'fc'),
        ('mov', 'dptr,#(_raw_buffer+0x0003)', None))),
    ('quantum/keymap_common.asm', 'ak820_outline_0097', 573, (
        ('mov', 'dptr,#_keycode_at_encodermap_location_PARM_2', None),
        ('clr', 'a', 'e4'), ('movx', '@dptr,a', 'f0'),
        ('mov', 'dptr,#_keycode_at_encodermap_location_PARM_3', None))),
    ('quantum/bitwise.asm', 'ak820_outline_0100', 567, (
        ('mov', 'dptr,#_biton_bits_10000_58', None), ('mov', 'a,r7', 'ef'),
        ('movx', '@dptr,a', 'f0'), ('mov', 'dptr,#_biton_n_10000_59', None))),
)
LOAD = re.compile(r'dptr,#(?:(_\w+)|\((_\w+)\+(0x[0-9a-fA-F]+)\))')


def _target(name, operand, labels):
    match = LOAD.fullmatch(operand)
    require(match is not None, 'Unexpected symbolic XDATA operand')
    symbol = match[1] or match[2]
    local = labels.get((name, symbol))
    values = [value for (_, sym), value in labels.items() if sym == symbol]
    require(local is not None or len(values) == 1, 'Missing or ambiguous XDATA symbol: ' + symbol)
    base = local if local is not None else values[0]
    target = base + int(match[3] or '0', 0)
    require(0x440 <= base <= target < 0x1000, 'Pointer outside ordinary XDATA')
    return target


def _check(modules, entries, labels, rewritten):
    edits, protected = [], set()
    for name, function, first, spec in WINDOWS:
        require(name in modules, 'Missing module: ' + name)
        mod = modules[name]
        previous = None
        pointer = None
        for offset, (opcode, operand, fixed) in enumerate(spec):
            line = first + offset
            require(line - 1 in mod.instructions and line <= len(mod.source), 'Missing source instruction')
            row = mod.instructions[line - 1]
            changed = fixed is None and offset > 0
            expected_op, expected_arg = ('inc', 'dptr') if changed and rewritten else (opcode, operand)
            source = mod.source[line - 1].split(';', 1)[0].strip().split(None, 1)
            require(len(source) == 2 and source[0].lower() == expected_op and
                    re.sub(r'\s+', '', source[1]) == expected_arg, 'Source instruction mismatch')
            require(row.opcode == expected_op and row.operand == expected_arg and
                    row.function == function and row.area == 'CSEG', 'Instruction identity mismatch')
            if previous is not None:
                require(previous.address + len(previous.data) == row.address, 'Non-contiguous window')
            require(not any(pc in entries for pc in range(row.address + (offset == 0),
                                                         row.address + len(row.data))), 'Side entry into window')
            if fixed is None:
                target = _target(name, operand, labels)
                original = bytes((0x90, target >> 8, target & 255))
                require(row.data == (b'\xa3' if changed and rewritten else original), 'Pointer instruction bytes mismatch')
                if changed:
                    require(pointer is not None and pointer < 0xffff and pointer + 1 == target,
                            'Pointer increment is not equivalent')
                    edits.append(dict(module=name, line=line, function=function, old=original.hex(),
                                      new='a3', anchor_line=first, operand=operand))
                pointer = target
            else:
                require(row.data == bytes.fromhex(fixed), 'Intervening instruction bytes mismatch')
            protected.add(row.address)
            previous = row
    require(len(edits) == 6, 'Unexpected edit count')
    return edits, protected


def apply(modules, entries, labels):
    """Authenticate all windows before mutating expected pre-shortcall rows."""
    edits, _ = _check(modules, entries, labels, False)
    for edit in edits:
        mod = modules[edit['module']]
        line = edit['line'] - 1
        mod.source[line] = '\tinc\tdptr\n'
        mod.instructions[line] = replace(mod.instructions[line], opcode='inc', operand='dptr', data=b'\xa3')
    return edits


def verify(modules, entries, labels, edits):
    """Check reassembled rows and return all instruction PCs in the windows."""
    actual, protected = _check(modules, entries, labels, True)
    require(edits == actual, 'Changed edit manifest or XDATA identity')
    return protected
