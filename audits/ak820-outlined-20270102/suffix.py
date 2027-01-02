"""Share only reviewed, whole, position-independent register and MOVX sequences."""
from collections import defaultdict
import re
import preserved
from link import short, require

# Dropped entry, remaining body, displacement, exact suffix through RET, other entry.
# 0013 is also s_CSEG and cannot move without changing the segment start symbol.
SITES = (
    (167, 67, 12, '8e82 8d83 22', None),
    (66, 65, 3, 'e0 fe a3 e0 ff 22', '_ak820_xtail_00018'),
    (92, 48, 15, '8e82 8f83 e0 22', None),
    (144, 137, 1, '8c82 8d83 22', None),
    (138, 59, 13, '8b82 8c83 22', None),
    (28, 10, 4, 'f0 ee a3 f0 ef a3 f0 22', None),
    (139, 101, 4, 'f0 e4 a3 f0 22', None),
    (203, 160, 5, '8c82 8b83 22', '_ak820_xtail_00021'),
)
REMOVED = '; Shared outline suffix.\n'


def helper(i):
    return f'_ak820_outline_{i:04d}'


def rules():
    return [dict(helper=helper(a), retained=helper(b), offset=offset, encoding=raw,
                 bytes=len(bytes.fromhex(raw)), names=[helper(a)]+([alias] if alias else []))
            for a, b, offset, raw, alias in SITES]


def block(index, pc, entries, function, code):
    rows = []
    for token in code.split():
        name, line, row = index[pc]
        require(row.function == function[1:] and row.area == 'CSEG'
                and row.data.hex() == token and short.edge(row) is None
                and '#' not in row.operand, 'Unexpected suffix instruction')
        require(not entries.intersection(range(pc+1, pc+len(row.data))),
                'Entry inside suffix instruction')
        rows.append((name, line, row))
        pc += len(row.data)
    return rows


def references(modules, symbols, wanted, *, folded):
    pattern = re.compile(r'(?<![\w$])(' + '|'.join(map(re.escape, sorted(wanted))) + r')(?![\w$])')
    refs = defaultdict(list)
    for name, mod in modules.items():
        for i, line in enumerate(mod.source):
            text = line.split(';', 1)[0].strip()
            for symbol in pattern.findall(text):
                if text in ('.globl ' + symbol, symbol + ':', symbol + ' = .'):
                    continue
                if folded and text == wanted[symbol]:
                    continue
                row = mod.instructions.get(i)
                require(row is not None and row.operand == symbol
                        and row.opcode in ('acall', 'lcall', 'ajmp', 'ljmp')
                        and short.edge(row) == short.resolve(mod, row.function, symbol, symbols)
                        == symbols[symbol], 'Non-callable reference to ' + symbol)
                refs[symbol].append([name, i+1, row.function])
    require(set(refs) == set(wanted), 'Missing symbolic reference')
    return {k: sorted(v) for k, v in refs.items()}


def aliases(edits):
    return {symbol: f"{symbol} = {r['retained']} + {r['offset']}"
            for r in edits for symbol in r['names']}


def apply(modules, symbols, entries):
    index = preserved._index(modules)
    edits = rules()
    declarations = aliases(edits)
    refs = references(modules, symbols, declarations, folded=False)
    direct = defaultdict(list)
    for _, _, row in index.values():
        direct[short.edge(row)].append(row)
    for r in edits:
        old, keep = symbols[r['helper']], symbols[r['retained']] + r['offset']
        body = block(index, old, entries, r['helper'], r['encoding'])
        dest = block(index, keep, entries, r['retained'], r['encoding'])
        require({n for n, pos in symbols.items() if old <= pos < old+r['bytes']} == set(r['names'])
                and all(symbols[s] == old for s in r['names'])
                and not entries.intersection(range(old+1, old+r['bytes']))
                and all(row.operand in r['names'] for row in direct[old]), 'Hidden suffix entry')
        before = next((row for _, _, row in index.values() if row.address+len(row.data) == old), None)
        require(before and before.opcode in ('ret', 'reti', 'ljmp', 'ajmp', 'sjmp'),
                'Unproved fallthrough to removed helper')
        name, line, _ = body[0]
        mod = modules[name]
        decl = mod.source.index(r['helper'] + ':\n')
        end = body[-1][1]
        allowed = {name + ':' for name in r['names']} | {name + ' = .' for name in r['names']}
        allowed.update('.globl ' + name for name in r['names'])
        require(decl < line and all(own == name for own, _, _ in body) and
                all(i in mod.instructions or mod.source[i].strip() in allowed
                    for i in range(decl, end+1)), 'Unexpected helper directive')
        r.update(owner=name, target=dest[0][0], first=decl+1, last=end+1,
                 references={s: refs[s] for s in r['names']})
    for r in edits:
        mod = modules[r['owner']]
        for i in range(r['first']-1, r['last']):
            mod.instructions.pop(i, None)
            mod.source[i] = REMOVED
        target = modules[r['target']]
        for i, symbol in enumerate(r['names']):
            mod.source[r['first']-1+i] = '\t.globl ' + symbol + '\n'
            target.source.extend(['\t.globl ' + symbol + '\n', declarations[symbol] + '\n'])
    return edits


def verify(modules, symbols, entries, edits):
    expected = rules()
    require(len(edits) == len(expected) and
            all(all(r[k] == v for k, v in spec.items()) for r, spec in zip(edits, expected)),
            'Changed fold manifest')
    refs = references(modules, symbols, aliases(edits), folded=True)
    index = preserved._index(modules)
    sites = set()
    for r in edits:
        pc = symbols[r['retained']] + r['offset']
        require(all(symbols[s] == pc and refs[s] == r['references'][s] for s in r['names']),
                'Incorrect exported suffix or incoming edges')
        rows = block(index, pc, entries, r['retained'], r['encoding'])
        require(all(name == r['target'] for name, _, _ in rows)
                and not set(range(r['first']-1, r['last'])).intersection(modules[r['owner']].instructions),
                'Unexpected suffix placement')
        sites.update(row.address for _, _, row in rows)
        sites.update(modules[name].instructions[line-1].address
                     for symbol in r['names'] for name, line, _ in refs[symbol])
    return sites
