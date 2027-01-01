"""Feed authenticated ASlink rows to the Rust optimizer and check its edits independently."""
from dataclasses import replace
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
QMK = HERE.parents[1] / 'qmk-8051-ak820'
sys.path.insert(0, str(QMK / 'util'))
import ak820_shortcalls as short

OPS = {'f5f0': 'mov b,a', 'a3': 'inc dptr', '00': 'nop', '1582': 'dec dpl', '0583': 'inc dph', '1583': 'dec dph'}
LOAD = re.compile(r'dptr,#(?:(_\w+)|\((_\w+)\+(0x[\da-fA-F]{1,4})\))')
# The stack analyzer recognizes private recursion guards by the exact
# MOV DPTR / MOVX idiom. Keep both reads and writes in that form.
GUARDS = ('_dynamic_keymap_macro_send_sending_', '_ak820_repeat_invoking', '_ak820_td_invoking')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def xdata(tree):
    """Retain local symbol identity. A CODE relocation must never become a constant."""
    result = {}
    for path in tree.rglob('*.rst'):
        module = path.relative_to(tree).with_suffix('.asm').as_posix()
        area = ''
        for line in path.read_text().splitlines():
            section = re.match(r'^\s*\d+\s+\.area\s+(\w+)', line[34:])
            if section:
                area = section[1]
            match = re.fullmatch(r'      ([0-9A-F]{6})\s+\d+\s+(_\w+)::?\s*', line)
            if area in ('XSEG', 'XISEG') and match:
                key = module, match[2]
                require(key not in result, 'Ambiguous XDATA label')
                result[key] = int(match[1], 16)
    require(result, 'Missing XDATA labels')
    return result


def data_load(name, ins, labels):
    match = LOAD.fullmatch(ins.operand)
    if not match or ins.opcode != 'mov' or ins.data[:1] != b'\x90':
        return False
    symbol = match[1] or match[2]
    base = labels.get((name, symbol))
    if base is None:
        exported = [v for (_, sym), v in labels.items() if sym == symbol]
        if len(exported) != 1:
            return False
        base = exported[0]
    target = base + int(match[3] or '0', 0)
    return 0x440 <= base <= target < 0x1000 and int.from_bytes(ins.data[1:], 'big') == target


def blocks(modules, symbols, protected, labels):
    """Each label, entry point, incoming direct edge, data or gap is a barrier."""
    entries = set(symbols.values())
    guards = {addr for (_, symbol), addr in labels.items() if symbol.startswith(GUARDS)}
    for module in modules.values():
        entries.update(module.labels.values())
        entries.update(short.edge(ins) for ins in module.instructions.values())
    result = []
    for name, module in modules.items():
        if not short.eligible(name) or name in protected:
            continue
        unsafe = {ins.function for ins in module.instructions.values()
                  if ins.opcode == 'jmp' or 'pc' in ins.operand.lower()}
        block = []
        for line, ins in sorted(module.instructions.items()):
            if (not ins.function or ins.area != 'CSEG' or ins.function in unsafe
                    or ins.function.startswith('ak820_outline_')
                    or any(ins.address + i in entries for i in range(1, len(ins.data)))
                    or (ins.data[0] == 0x90 and (int.from_bytes(ins.data[1:], 'big') in guards
                                               or not data_load(name, ins, labels)))):
                block = []
                continue
            if block:
                _, prev_line, prev = block[-1]
                if (ins.address in entries or ins.function != prev.function
                        or prev.address + len(prev.data) != ins.address
                        or any(s.split(';', 1)[0].strip() for s in module.source[prev_line+1:line])):
                    block = []
            if not block:
                result.append(block)
            block.append((name, line, ins))
    return sorted(result, key=lambda group: group[0][2].address)


def check_effect(block, index, op):
    """Verify the source register or walk back to a real DPTR load.

    Use SDAS mnemonics and destinations independently of the Rust opcode table.
    An earlier shortened load has the same postcondition by induction.
    """
    target = block[index][2]
    if op == 'f5f0':
        require(index > 0 and target.opcode == 'mov' and re.fullmatch(r'b,r[0-7]', target.operand),
                'Unexpected B copy')
        prev = block[index-1][2]
        reg = int(target.operand[-1])
        require(prev.opcode == 'mov' and prev.operand == f'r{reg},a'
                and prev.data == bytes([0xf8 + reg]) and target.data == bytes([0x88 + reg, 0xf0])
                and prev.address + 1 == target.address, 'Unproved accumulator copy')
        return prev.address
    require(target.data[0] == 0x90 and op in OPS, 'Unexpected edit')
    steps = 0
    for _, _, row in reversed(block[:index]):
        if row.data[0] == 0x90:
            old = int.from_bytes(row.data[1:], 'big') + steps
            require(0x440 <= old < 0x1000, 'Pointer outside ordinary XRAM')
            hi, lo = divmod(old, 256)
            expected = {'a3': old + 1, '00': old, '1582': hi*256 + (lo-1) % 256,
                        '0583': (hi+1)*256 + lo, '1583': (hi-1)*256 + lo}
            require(expected[op] == int.from_bytes(target.data[1:], 'big'), 'Wrong DPTR result')
            return row.address
        if row.data == b'\xa3':
            steps += 1
        elif row.opcode == 'movx' and row.operand in ('a,@dptr', '@dptr,a'):
            continue
        elif row.opcode in ('jc', 'jnc', 'jz', 'jnz', 'jb', 'jnb', 'cjne'):
            # No incoming edge is allowed past the anchor in this window.
            require(short.edge(row) is not None, 'Unknown conditional branch')
        elif row.opcode == 'djnz' and re.fullmatch(r'r[0-7]', row.operand.split(',')[0]):
            require(0xd8 <= row.data[0] <= 0xdf, 'Not a register-only decrement')
        elif row.opcode in ('clr', 'setb') and row.operand == 'c':
            continue
        elif row.opcode in ('rr', 'rl', 'rrc', 'rlc', 'swap', 'addc', 'subb', 'mov', 'clr', 'cpl', 'inc', 'dec', 'anl', 'orl', 'xrl', 'add', 'nop'):
            dest = row.operand.split(',')[0]
            if re.fullmatch(r'a|r[0-7]', dest) or row.opcode == 'nop':
                continue
            # Except MOV direct,direct (source first), a direct destination
            # is the first operand byte. Exclude every SFR, even an alias.
            pos = 2 if row.data[0] == 0x85 else 1
            if (row.opcode in ('mov', 'anl', 'orl', 'xrl') and len(row.data) > pos
                    and row.data[pos] < 0x80 and re.fullmatch(r'ar[0-7]|_\w+', dest)):
                continue
            raise ValueError('Unproved destination in DPTR window')
        else:
            raise ValueError('Unproved instruction in DPTR window')
    raise ValueError('No dominating load in single-entry window')


def plan(groups, binary, output):
    stream = ''.join(''.join(f'{r.address:04x} {r.data.hex()}\n' for _, _, r in g) + '\n' for g in groups)
    (output / 'blocks.txt').write_text(stream)
    reply = subprocess.run([binary], input=stream, text=True, capture_output=True, timeout=30, check=True)
    (output / 'edits.txt').write_text(reply.stdout)
    return check_plan(groups, reply.stdout)


def check_plan(groups, text):
    by_pc = {r.address: (g, i) for g in groups for i, (_, _, r) in enumerate(g)}
    require(len(by_pc) == sum(map(len, groups)), 'Duplicate instruction address')
    result = []
    last = -1
    for line in text.splitlines():
        match = re.fullmatch(r'([0-9a-f]{4}) (90[0-9a-f]{4}|8[89a-f]f0) ([0-9a-f]+)', line)
        require(match, 'Malformed optimization record')
        pc = int(match[1], 16)
        require(pc in by_pc and pc > last, 'Unknown or duplicate optimization site')
        last = pc
        block, index = by_pc[pc]
        name, number, row = block[index]
        require(row.data.hex() == match[2], 'Stale optimization site')
        anchor = check_effect(block, index, match[3])
        result.append(dict(module=name, line=number+1, function=row.function, pc=pc, anchor=anchor,
                           old=match[2], new=match[3]))
    require(result, 'No optimization proposals')
    return result


def apply(source, dest, modules, edits):
    """Build the expected instruction view at original PCs for relocation checks."""
    short.write_tree(source, dest, [])
    expected = {name: short.Module(m.source.copy(), m.instructions.copy(), m.labels)
                for name, m in modules.items()}
    for edit in edits:
        module = expected[edit['module']]
        i = edit['line'] - 1
        mnemonic, _, operand = OPS[edit['new']].partition(' ')
        module.source[i] = '\t' + OPS[edit['new']] + '\n'
        module.instructions[i] = replace(module.instructions[i], opcode=mnemonic, operand=operand,
                                         data=bytes.fromhex(edit['new']))
    for name in {e['module'] for e in edits}:
        (dest / name).write_text(''.join(expected[name].source))
    return expected
