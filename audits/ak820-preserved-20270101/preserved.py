"""Find redundant register saves and admit only the reviewed call sites.

The caller must authenticate listings with short.modules and perform short.verify
on the resulting relink. No assumptions about interrupt handlers are proved here.
"""
from graphlib import TopologicalSorter
import importlib.util
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'ak820-vial-selection-20270101'))
import select_actions  # noqa: F401 -- installs the audit import paths
from generate import ROOT
from link import short, require

# call line, ordered outer-to-inner register saves, permitted post-call instruction
SITES = (
    ('ak820_indicators.asm', 'ak820_update_indicators', '_is_caps_word_on', 790, '654', 'ab82'),
    ('ak820_indicators.asm', 'ak820_update_indicators', '_gui_pulse_reset', 816, '765', ''),
    ('ak820_indicators.asm', 'ak820_update_indicators', '_ak820_gui_lock_is_active', 826, '765', 'e582'),
    ('ak820_indicators.asm', 'ak820_update_indicators', '_gui_pulse_reset', 845, '765', ''),
    ('ak820_indicators.asm', 'ak820_update_indicators', '_gui_pulse_reset', 868, '765', ''),
    ('ak820_leader.asm', 'ak820_leader_process', '_ak820_leader_slot', 927, '543', 'e582'),
    ('ak820_tapping.asm', 'commit_pending', '_ak820_settings_tapping_flags', 2448, '7', 'e582'),
    ('quantum/process_keycode/process_caps_word.asm', 'process_caps_word', '_is_caps_word_on', 854, '76543', 'e582'),
    ('quantum/process_keycode/process_caps_word.asm', 'process_caps_word', '_clear_weak_mods', 1126, '76', ''),
    ('ak820_tap_dance.asm', 'ak820_tap_dance_valid', '_ak820_output_valid', 875, '76', ''),
    ('ak820_tap_dance.asm', 'ak820_tap_dance_valid', '_ak820_output_valid', 885, '76', ''),
    ('ak820_tap_dance.asm', 'ak820_tap_dance_valid', '_ak820_output_valid', 895, '76', ''),
)


def _index(modules):
    result = {}
    for name, module in modules.items():
        for line, row in module.instructions.items():
            require(row.address not in result, 'Overlapping linked instructions')
            result[row.address] = (name, line, row)
    return result


def _callee(modules, symbols, start, index=None):
    """Explore every reachable branch and direct call using authenticated bytes.

    This is deliberately a small whitelist: no register-bank selection, SP
    reads, stack accesses, indirect internal RAM, or internal register writes.
    """
    if index is None:
        index = _index(modules)
    graph = TopologicalSorter()
    todo, seen = [(start, ())], set()
    returned = False
    while todo:
        pc, returns = todo.pop()
        if (pc, returns) in seen:
            continue
        seen.add((pc, returns))
        def follow(target, frames=returns):
            graph.add((pc, returns), (target, frames))
            todo.append((target, frames))

        require(len(seen) < 1000 and pc in index, 'Unknown callee instruction or excessive closure')
        name, _, row = index[pc]
        b = row.data
        require(row.area in ('CSEG', 'AK820LOW') and b, 'Invalid callee instruction')
        op = b[0]
        nxt = pc + len(b)
        if op == 0x22 and b == b'\x22':
            if returns:
                follow(returns[-1], returns[:-1])
            else:
                returned = True
            continue
        if op == 0x12 or op & 31 == 17:
            require((op == 0x12 and len(b) == 3 and row.opcode == 'lcall') or
                    (op & 31 == 17 and len(b) == 2 and row.opcode == 'acall'), 'Invalid call encoding')
            target = short.edge(row)
            require(target == short.resolve(modules[name], row.function, row.operand, symbols), 'Callee call target mismatch')
            require(len(returns) < 16 and target not in (p for p, _ in seen), 'Recursive callee')
            follow(target, returns + (nxt,))
            continue
        if op == 0x02 or op & 31 == 1:
            require((op == 0x02 and len(b) == 3 and row.opcode == 'ljmp') or
                    (op & 31 == 1 and len(b) == 2 and row.opcode == 'ajmp'), 'Invalid jump encoding')
            target = short.edge(row)
            require(target == short.resolve(modules[name], row.function, row.operand, symbols), 'Callee jump target mismatch')
            follow(target)
            continue
        if op in (0x40, 0x50, 0x60, 0x70, 0xb4):
            require(len(b) == (3 if op == 0xb4 else 2), 'Invalid conditional encoding')
            target = short.edge(row)
            require(target == short.resolve(modules[name], row.function, row.operand.split(',')[-1], symbols), 'Branch target mismatch')
            follow(target)
            follow(nxt)
            continue
        # All operands are constrained where an instruction accesses direct or bit memory.
        allowed = (b in (b'\xe4', b'\x33', b'\xc3', b'\xd3', b'\xf4', b'\xf0', b'\xa3',
                         b'\xe5\x82', b'\xe5\x83', b'\xf5\x82', b'\xc2\x0e',
                         b'\xa2\x48', b'\xa2\x4e', b'\xa2\xe3',
                         b'\xe0', b'\x75\x82\xff') or
                   (op in (0x24, 0x94, 0x54) and len(b) == 2) or
                   (op == 0x90 and len(b) == 3))
        require(allowed, 'Unsafe or unsupported callee bytes at %s:%d: %s' % (name, pc, b.hex()))
        follow(nxt)
    require(returned, 'Callee has no return')
    graph.prepare()  # Reject loops, including a branch with a terminating sibling.


def _call(module, row, function, callee, symbols):
    require(row.function == function and row.area in ('CSEG', 'AK820LOW') and row.operand == callee,
            'Call identity changed: ' + callee)
    require((row.opcode == 'lcall' and len(row.data) == 3 and row.data[0] == 0x12) or
            (row.opcode == 'acall' and len(row.data) == 2 and row.data[0] & 31 == 17),
            'Unexpected call encoding: ' + callee)
    target = short.edge(row)
    require(target == short.resolve(module, function, callee, symbols), 'Call target mismatch: ' + callee)
    return target


def _entries(modules, symbols, code):
    """Prove computed entries in the linked listings. Check startup separately."""
    require(code is not None, 'Authenticated image bytes required for computed jumps')
    index = _index(modules)
    for pc, (_, _, row) in index.items():
        require(all(code.get(pc+i) == value for i, value in enumerate(row.data)),
                'Image/listing mismatch at %04x' % pc)
    path = ROOT / 'qmk-8051-ak820/tests/ak820_stack/analyze.py'
    spec = importlib.util.spec_from_file_location('ak820_stack_dispatch_proof', path)
    analyzer_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(analyzer_module)
    analyzer = analyzer_module.Analyzer({pc: row.data for pc, (_, _, row) in index.items()}, code)
    jumps = {pc for pc, (_, _, row) in index.items() if row.data[0] == 0x73 or row.opcode == 'jmp'}
    proofs = {}
    for pc in index:
        for kind, recognizer in (('split', analyzer.split_dispatch),
                                 ('masked', analyzer.masked_bit_dispatch),
                                 ('register', analyzer.register_dispatch)):
            targets = recognizer(pc)
            if targets is None:
                continue
            if kind == 'split':
                jump = pc + 29
            elif kind == 'masked':
                jump = pc + 8
            else:
                guard = analyzer.peek_instruction(pc + 3)
                delta = int.from_bytes(guard[1:], 'big', signed=True)
                dispatch = pc + 5 if guard[0] == 0x40 else pc + 5 + delta
                jump = dispatch + 13
            if jump not in jumps:
                continue
            require(jump not in proofs, 'Ambiguous computed jump proof at %04x' % jump)
            require(all(target in index for target in targets), 'Unknown computed target at %04x' % jump)
            proofs[jump] = (pc, set(targets), set(targets if kind == 'masked' else targets[1:]))
    require(set(proofs) == jumps, 'Unresolved computed jump(s): ' +
            ', '.join('%04x' % pc for pc in sorted(jumps - set(proofs))))
    computed = set().union(*(targets for _, targets, _ in proofs.values())) if proofs else set()
    direct = [(row.address, short.edge(row)) for _, _, row in index.values()]
    indirect = set().union(*(targets for _, _, targets in proofs.values())) if proofs else set()
    for jump, (start, _, _) in proofs.items():
        interior = set(range(start + 1, jump + 1))
        require(not interior.intersection(symbols.values()) and not interior.intersection(indirect),
                'Entry into computed jump guard at %04x' % jump)
        require(not any(target in interior and not start <= origin <= jump for origin, target in direct),
                'External branch into computed jump guard at %04x' % jump)
        # A local label in the guard may be used only by an internal direct edge.
        for name, mod in modules.items():
            for (function, label), address in mod.labels.items():
                if address not in interior:
                    continue
                pattern = re.compile(r'(?<![\w$])' + re.escape(label) + r'(?![\w$])')
                for line, text in enumerate(mod.source):
                    text = text.split(';', 1)[0]
                    if not pattern.search(text) or re.match(r'^\s*' + re.escape(label) + r'\s*:', text):
                        continue
                    row = mod.instructions.get(line)
                    require(row is not None and row.function == function and start <= row.address <= jump
                            and short.edge(row) == address,
                            'Address-taken or external guard label: %s:%s' % (name, label))
    entries = set(symbols.values()) | computed
    for mod in modules.values():
        entries.update(mod.labels.values())
    entries.update(target for _, target in direct if target is not None)
    return entries


def _alias(name, lineno):
    return '__preserved_entry_%s_%d' % (name.replace('/', '_').replace('.', '_'), lineno)


def discover(modules, symbols, entries):
    """Match complete register runs around foreground calls, never partial runs."""
    index = _index(modules)
    for name, mod in modules.items():
        if not short.eligible(name):
            continue
        lines = list(mod.instructions)
        rows = [mod.instructions[i] for i in lines]
        for at, call in enumerate(rows):
            if call.opcode not in ('acall', 'lcall') or call.area != 'CSEG':
                continue
            start = at
            while start and rows[start-1].opcode == 'push':
                start -= 1
            count = at - start
            if not count or at + 1 >= len(rows):
                continue
            middle = rows[at+1].data.hex()
            if middle not in ('ab82', 'e582'):
                middle = ''
            first = at + 1 + bool(middle)
            end = first + count
            if end > len(rows) or (end < len(rows) and rows[end].opcode == 'pop'):
                continue
            regs = ''
            for push, pop in zip(rows[start:at], reversed(rows[first:end]), strict=True):
                if (len(push.data) != 2 or push.data[0] != 0xc0 or push.data[1] >= 8
                        or pop.data != bytes((0xd0, push.data[1]))
                        or push.operand != pop.operand or push.operand != 'ar' + str(push.data[1])):
                    break
                regs += str(push.data[1])
            if (len(set(regs)) != count or (middle == 'ab82' and '3' in regs)
                    or any(r.function != call.function or r.area != call.area for r in rows[start:end])
                    or any(a.address + len(a.data) != b.address
                           for a, b in zip(rows[start:end-1], rows[start+1:end]))
                    or any(pc in entries for pc in range(rows[start].address+1, rows[end-1].address+2))):
                continue
            try:
                target = _call(mod, call, call.function, call.operand, symbols)
                _callee(modules, symbols, target, index)
            except ValueError:
                continue
            yield name, call.function, call.operand, lines[at]+1, regs, middle


def remove(source, dest, modules, symbols, *, code=None):
    entries = _entries(modules, symbols, code)
    require(sorted(discover(modules, symbols, entries)) == sorted(SITES), 'Changed call-site selection')
    changes = []
    aliases = {}
    for name, function, callee, lineno, regs, middle in SITES:
        mod = modules[name]
        lines = list(mod.instructions)
        at = lines.index(lineno - 1)
        call = mod.instructions[lineno - 1]
        target = _call(mod, call, function, callee, symbols)
        _callee(modules, symbols, target)
        n = len(regs)
        post = 1 if middle else 0
        selected = lines[at-n:at+1+post+n]
        require(len(selected) == 2*n+1+post, 'Incomplete call neighborhood')
        rows = [mod.instructions[i] for i in selected]
        for i, row in enumerate(rows):
            require(row.function == function and row.area in ('CSEG', 'AK820LOW'), 'Call neighborhood leaves function')
            if i:
                require(rows[i-1].address + len(rows[i-1].data) == row.address, 'Non-contiguous neighborhood')
            require(not any(address in entries for address in range(row.address + (i == 0), row.address + len(row.data))),
                    'Side entry into call neighborhood')
        if middle:
            require(rows[n+1].data.hex() == middle, 'Unexpected post-call instruction')
        alias = _alias(name, lineno)
        require(alias not in symbols and alias not in aliases, 'Synthetic entry symbol already exists')
        aliases[alias] = rows[0].address
        for i, reg in enumerate(regs):
            push_line = selected[i]
            pop_line = selected[-1-i]
            push, pop = mod.instructions[push_line], mod.instructions[pop_line]
            require(push.data == bytes((0xc0, int(reg))) and push.operand == 'ar'+reg and
                    pop.data == bytes((0xd0, int(reg))) and pop.operand == 'ar'+reg,
                    'Partial or mismatched register pair')
            changes.append(dict(module=name, function=function, callee=callee, call_line=lineno,
                                push_line=push_line+1, pop_line=pop_line+1, register='R'+reg))
    require(len(changes) == 32, 'Unexpected number of pairs')
    short.write_tree(source, dest, [])
    touched = set()
    for change in changes:
        name = change['module']
        mod = modules[name]
        for key in ('push_line', 'pop_line'):
            line = change[key]-1
            mod.source[line] = '; Offline preserved-register pair removed.\n'
            del mod.instructions[line]
        touched.add(name)
    for name in touched:
        (Path(dest) / name).write_text(''.join(modules[name].source))
    symbols.update(aliases)
    return changes


def verify_final(modules, symbols, changes, *, code=None):
    entries = _entries(modules, symbols, code)
    aliases = {}
    expected = {(n, f, c, line, 'R'+r) for n, f, c, line, regs, _ in SITES for r in regs}
    actual = {(c['module'], c['function'], c['callee'], c['call_line'], c['register']) for c in changes}
    require(len(changes) == len(expected) and actual == expected, 'Changed pair manifest')
    for name, function, callee, lineno, regs, middle in SITES:
        mod = modules[name]
        row = mod.instructions[lineno-1]
        _callee(modules, symbols, _call(mod, row, function, callee, symbols))
        alias = _alias(name, lineno)
        require(alias not in symbols and alias not in aliases, 'Synthetic entry symbol already exists')
        aliases[alias] = row.address
        require(not any(a in entries for a in range(row.address + 1, row.address + len(row.data))),
                'Side entry into final call')
        relevant = [c for c in changes if c['module'] == name and c['call_line'] == lineno]
        for c in relevant:
            i = regs.index(c['register'][1:])
            require(c['push_line'] == lineno-len(regs)+i and
                    c['pop_line'] == lineno+(1 if middle else 0)+len(regs)-i,
                    'Changed pair line identity')
            for k in ('push_line', 'pop_line'):
                line = c[k]-1
                require(line not in mod.instructions and mod.source[line] == '; Offline preserved-register pair removed.\n',
                        'Removed instruction reappeared')
        if middle:
            following = next((r for i, r in mod.instructions.items() if i > lineno-1), None)
            require(following is not None and following.address == row.address+len(row.data) and
                    following.data.hex() == middle and following.function == function,
                    'Post-call instruction changed')
            require(not any(a in entries for a in range(following.address, following.address + len(following.data))),
                    'Side entry into final post-call instruction')
    symbols.update(aliases)
