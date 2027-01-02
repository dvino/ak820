"""Check the four MOVC readers of the packed bit masks on the actual link.

The input is authenticated by short.modules, mask_data and preserved._entries.
As with XDATA placement, assume defined pointer use, the stock SDCC ABI, valid
foreground key records, no writes by another owner, and the proved interrupt
wrappers. Arbitrary integer-to-pointer casts are outside the contract.
"""
import importlib.util
import re

import preserved
from generate import ROOT
from link import short, require

DM = 'ak820_dynamic_macro.asm'
LEADER = 'ak820_leader.asm'
MOUSE = 'keyboards/ajazz/ak820/ak820_mousekey.asm'


def dispatch_targets(index, code):
    """Distinguish actual computed edges from local guard labels and direct edges."""
    path = ROOT / 'qmk-8051-ak820/tests/ak820_stack/analyze.py'
    spec = importlib.util.spec_from_file_location('mask_dispatch_proof', path)
    analysis = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(analysis)
    analyzer = analysis.Analyzer({pc: row.data for pc, (_, _, row) in index.items()}, code)
    targets = set()
    for pc in index:
        for recognize in (analyzer.split_dispatch, analyzer.register_dispatch, analyzer.masked_bit_dispatch):
            sites = recognize(pc)
            if sites:
                targets.update(sites)
    return targets


def check(modules, symbols, code, entries, *, cached):
    index = preserved._index(modules)
    edges = [(pc, short.edge(row)) for pc, (_, _, row) in index.items()]
    other = set(symbols.values()) | dispatch_targets(index, code)
    protected = set()

    def block(name, first, last, expected, *, internal=(), early_exit=None):
        module = modules[name]
        rows = {i+1: r for i, r in module.instructions.items() if first <= i+1 <= last}
        require(first in rows and last in rows and len(rows) == len(expected.split()),
                'Changed mask reader inventory in ' + name)
        begin = rows[first].address
        pc = begin
        for (line, row), token in zip(rows.items(), expected.split(), strict=True):
            raw = row.data
            require(pc == row.address and row.area == 'CSEG' and
                    all(code[pc+i] == b for i, b in enumerate(raw)), 'Mask reader bytes differ')
            protected.add(pc)
            if token.startswith('@'):
                preserved._call(module, row, rows[first].function, token[1:], symbols)
            elif ':' in token:
                op, dest = token.split(':')
                target = module.instructions[int(dest)-1].address
                require(short.edge(row) == target and
                        (raw.hex().startswith(op) if op != 'jump' else row.opcode in ('ljmp', 'ajmp')),
                        'Mask guard branch changed')
            elif token == 'table':
                require(row.opcode == 'mov' and row.operand.startswith('dptr,#_') and
                        raw[0] == 0x90 and len(raw) == 3, 'Unexpected MOVC base')
            else:
                require(raw.hex() == token, 'Mask guard changed: %s %d' % (name, line))
            pc += len(raw)
        interior = set(range(begin+1, pc))
        allowed = {rows[n].address for n in internal}
        require(entries & interior == allowed and not (other & interior), 'Mask guard side entry')
        for origin, target in edges:
            if target in interior and not begin <= origin < pc:
                # The earlier row and event type tests share the same terminating RET.
                require(early_exit and target == rows[early_exit].address and
                        rows[early_exit].data == b'\xd3' and rows[early_exit+1].data == b'\x22',
                        'Branch bypasses mask bound')
        return rows

    def body(address, pattern):
        for token in pattern.split():
            row = index[address][2]
            if token.startswith('>'):
                require(row.opcode in ('ajmp', 'ljmp') and short.edge(row) == symbols[token[1:]],
                        'Unexpected mask helper tail')
                address = short.edge(row)
            else:
                require(row.data.hex() == token, 'Unexpected mask helper body at %04x' % address)
                address += len(row.data)

    # These two dynamic macro sites use either A &= 7 or A = 7 & R7.
    block(DM, 673, 678, '5407 table 93 f5f0 e8 22')
    block(DM, 1445, 1450, '7407 5f table 93 4204 @_ak820_outline_0167')
    body(symbols['_ak820_outline_0167'], '8e82 8d83 22')
    # Both callers of 0159 immediately replace the old DPTR before using memory.
    target = symbols['_ak820_outline_0159']
    require({(name, i+1) for name, i, r in index.values() if short.edge(r) == target}
            == {(DM, 947), (DM, 1018)}, 'Unexpected mask helper caller')
    block(DM, 947, 948, '@_ak820_outline_0159 @_ak820_outline_0035')
    block(DM, 1018, 1023, '@_ak820_outline_0159 03 03 03 541f @_ak820_outline_0035')
    body(symbols['_ak820_outline_0035'], '249c f582 e4 3406 f583 22')

    # The leader path checks the column in R1. The input reads the same record
    # twice with no intervening foreground write. The packed image uses that
    # checked register directly, removing the second XDATA load.
    col = 'e9' if cached else 'e0'
    block(LEADER, 753, 784,
          '@_ak820_outline_0099 e0 f9 b90800 50:765 2016:765 204a:765 @_get_repeat_key_count '
          'e582 60:769 d3 22 @_ak820_outline_0144 e0 fc @_ak820_outline_0143 ' + col +
          ' table 93 fd ec 2450 fb e4 340f @_ak820_outline_0058',
          internal=(758, 765, 769), early_exit=765)
    body(symbols['_ak820_outline_0099'], '8e02 8f03 >_ak820_xtail_00020 8a82 8b83 22')
    body(symbols['_get_repeat_key_count'], '900fb4 >_ak820_xtail_00005 e0 f582 22')
    body(symbols['_ak820_outline_0144'], '8c82 8d83 22')
    body(symbols['_ak820_outline_0143'], '8a82 8b83 22')
    body(symbols['_ak820_outline_0058'], '>_ak820_xtail_00009 fc 8b82 8c83 e0 fa 22')

    # The fixed mouse base is unchanged. The guard checks the complete unsigned
    # value stored in R6. No path to MOVC between here and the use writes R6.
    block(MOUSE, 829, 864, 'fe c3 9413 40:835 jump:947 ee 245e f582 e4 3409 f583 e0 f5f0 ef '
          '60:852 e5f0 04 f0 e5f0 60:862 jump:947 e5f0 70:856 jump:947 14 f0 60:862 jump:947 table ee 93',
          internal=(835, 852, 856, 862))
    block(MOUSE, 947, 950, 'd007 d006 d005 22')
    return protected


def check_exports(tree, packed):
    """Check all ASlink objects, including the global GPIO alias without readers."""
    aliases = ('_pin_to_pinmask', '_dm_masks', '_ak820_leader_process_masks_10001_660', '_mouse_masks')
    actual = []
    objects = {p.relative_to(tree).with_suffix('.asm').as_posix() for p in tree.rglob('*.rel')}
    require(objects == {p.relative_to(tree).as_posix() for p in tree.rglob('*.asm')},
            'Incomplete ASlink module inventory')
    for name in objects:
        for line in (tree / name).with_suffix('.rel').read_text().splitlines():
            if not line.startswith('S '):
                continue
            _, symbol, value = line.split()
            if symbol in aliases:
                require(re.fullmatch(r'(?:Def|Ref)[0-9a-fA-F]{6}', value), 'Unexpected object record')
                actual.append((name, symbol, value[:3]))
    gpio = 'lib/ch555/gpio.asm'
    expected = [(gpio, aliases[0], 'Def')]
    if packed:
        expected = [(MOUSE, a, 'Def') for a in aliases[:3]] + [
            (gpio, aliases[0], 'Ref'), (DM, aliases[1], 'Ref'), (LEADER, aliases[2], 'Ref')]
    require(sorted(actual) == sorted(expected), 'Unexpected external mask symbols: ' + repr(actual))
