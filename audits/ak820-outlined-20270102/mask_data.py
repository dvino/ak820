"""Exact offline CONST coalescing for the authenticated outline control.

The caller authenticates modules against the image and runs short.verify after
relink. The caller uses mask_bounds for the guard and consumer proof.
"""
import re
from dataclasses import replace
import preserved  # installs the audit import paths
from link import short, require

MASK = bytes.fromhex('01 02 04 08 10 20 40 80')
MOUSE = 'keyboards/ajazz/ak820/ak820_mousekey.asm'
TABLES = {
    '_dm_masks': ('ak820_dynamic_macro.asm', (674, 1447)),
    '_ak820_leader_process_masks_10001_660': ('ak820_leader.asm', (775,)),
    '_pin_to_pinmask': ('lib/ch555/gpio.asm', ()),
}
ALL = (*TABLES, '_mouse_masks')
MOUSE_DATA = bytes.fromhex('01 02 04 08 01 02 04 08 10 20 40 80 10 20 40 80 01 02 04')


def _address(module, symbol):
    values = {v for (_, n), v in module.labels.items() if n == symbol}
    require(len(values) == 1, 'Missing or ambiguous label: ' + symbol)
    return values.pop()


def _bytes(code, addr, data):
    require(all(code.get(addr+i) == v for i, v in enumerate(data)), 'Unexpected linked CONST bytes')


def _locate(module, symbol, data):
    target = symbol + ':\n'
    require(module.source.count(target) == 1, 'Unexpected table declaration: ' + symbol)
    i = module.source.index(target)
    require(i >= 2 and module.source[i-2:i] == ['\t.area CONST   (CODE)\n'] * 2,
            'Unexpected table area: ' + symbol)
    lines = [f'\t.db #0x{x:02x}\t; {x}\n' for x in data]
    require(module.source[i+1:i+1+len(lines)] == lines and
            module.source[i+1+len(lines)] == '\t.area CSEG    (CODE)\n',
            'Unexpected table preimage: ' + symbol)
    return i


def _references(modules, addresses, rewritten=False):
    found = {name: [] for name in ALL}
    ranges = {a + i for name, a in addresses.items()
              for i in range(len(MOUSE_DATA) if name == '_mouse_masks' else len(MASK))}
    literal = re.compile(r'(?<![\w$])(?:0x[\da-f]{4}|\d{5})(?![\w$])', re.I)
    allowed = {s: {(mod, n) for n in lines} for s, (mod, lines) in TABLES.items()}
    allowed['_mouse_masks'] = {(MOUSE, 862)}
    for modname, mod in modules.items():
        for i, line in enumerate(mod.source):
            text = line.split(';', 1)[0].strip()
            for token in literal.findall(text):
                value = int(token, 16 if token.lower().startswith('0x') else 10)
                require(value not in ranges, 'Literal mask address in assembly')
            for name in ALL:
                if not re.search(r'(?<![\w$])' + re.escape(name) + r'(?![\w$])', text):
                    continue
                if text in (name + ':', '.globl ' + name):
                    continue
                require((modname, i+1) in allowed[name] and
                        re.fullmatch(r'mov\s+dptr\s*,\s*#' + re.escape(name), text, re.I),
                        'Unknown source reference: ' + name)
                found[name].append((modname, i+1))
        for i, row in mod.instructions.items():
            if row.opcode == 'mov' and row.operand.startswith('dptr,#') and len(row.data) == 3 and row.data[0] == 0x90:
                value = int.from_bytes(row.data[1:], 'big')
                for name, addr in addresses.items():
                    if addr <= value < addr + (len(MOUSE_DATA) if name == '_mouse_masks' else 8):
                        # Coalesced tables overlap mouse+4 in the relink.
                        if rewritten and name == '_mouse_masks' and value == addr+4:
                            continue
                        require(any(value == a and (modname, i+1) in allowed[n]
                                    for n, a in addresses.items()),
                                'Unknown direct pointer into mask table')
    for name in ALL:
        require(set(found[name]) == allowed[name] and len(found[name]) == len(allowed[name]),
                'Unexpected mask reference inventory: ' + name)
        for modname, line in found[name]:
            row = modules[modname].instructions.get(line-1)
            require(row is not None and row.opcode == 'mov' and row.operand == 'dptr,#'+name and
                    row.area == 'CSEG' and row.data == bytes((0x90, addresses[name] >> 8, addresses[name] & 255)),
                    'Mask reference encoding mismatch: ' + name)
    return found


def apply(modules, symbols, code):
    require(all(n in modules for n, _ in TABLES.values()) and MOUSE in modules, 'Missing module')
    addresses = {s: _address(modules[m], s) for s, (m, _) in TABLES.items()}
    addresses['_mouse_masks'] = _address(modules[MOUSE], '_mouse_masks')
    require(symbols.get('_pin_to_pinmask') == addresses['_pin_to_pinmask'], 'Global mask identity mismatch')
    require(all(s not in symbols for s in ('_dm_masks', '_ak820_leader_process_masks_10001_660', '_mouse_masks')), 'Unexpected global mask')
    indices = {s: _locate(modules[m], s, MASK) for s, (m, _) in TABLES.items()}
    mi = _locate(modules[MOUSE], '_mouse_masks', MOUSE_DATA)
    require(modules[MOUSE].source[mi-5:mi-3] == [';\tkeyboards/ajazz/ak820/ak820_mousekey.c:689: }\n', ';\tnaked function: no epilogue.\n'], 'Unexpected mouse prefix')
    for s, addr in addresses.items():
        _bytes(code, addr, MOUSE_DATA if s == '_mouse_masks' else MASK)
    spans = [range(a, a + (len(MOUSE_DATA) if s == '_mouse_masks' else len(MASK)))
             for s, a in addresses.items()]
    require(len(set().union(*spans)) == sum(map(len, spans)), 'Overlapping original tables')
    refs = _references(modules, addresses)
    for s, (name, _) in TABLES.items():
        m, i = modules[name], indices[s]
        m.source[i] = '\t.globl ' + s + '\n'
        m.source[i+1:i+9] = ['; coalesced mask data\n'] * 8
    m = modules[MOUSE]
    m.source[mi-5:mi-3] = ['\t.globl ' + s + '\n' for s in list(TABLES)[:2]]
    m.source[mi-2] = '\t.globl _pin_to_pinmask\n'
    m.source[mi+1:mi+5] = ['\t.db #0x01,#0x02,#0x04,#0x08\n'] + [s + ':\n' for s in TABLES]
    leader = modules['ak820_leader.asm']
    old = leader.instructions[773]
    require(old.data == b'\xe0' and leader.source[773] == '\tmovx\ta,@dptr\n', 'Changed column reload')
    leader.source[773] = '\tmov\ta,r1\n'
    leader.instructions[773] = replace(old, opcode='mov', operand='a,r1', data=b'\xe9')
    return {'version': 2, 'checked_column_register': 1, 'original_addresses': addresses, 'references': {s: [list(x) for x in v] for s, v in refs.items()}, 'saved_bytes': 24}


def verify(modules, symbols, code, manifest):
    require(manifest.get('version') == 2 and manifest.get('checked_column_register') == 1 and manifest.get('saved_bytes') == 24 and
            set(manifest.get('original_addresses', {})) == set(ALL), 'Unexpected manifest')
    mouse = _address(modules[MOUSE], '_mouse_masks')
    _bytes(code, mouse, MOUSE_DATA)
    addresses = {'_mouse_masks': mouse}
    for s in TABLES:
        require(symbols.get(s) == mouse+4 and _address(modules[MOUSE], s) == mouse+4,
                'Missing or incorrect exported alias: ' + s)
        _bytes(code, symbols[s], MASK)
        addresses[s] = symbols[s]
    refs = _references(modules, addresses, rewritten=True)
    require({s: [list(x) for x in v] for s, v in refs.items()} == manifest.get('references'), 'Reference manifest mismatch')
    return {modules[name].instructions[line-1].address for values in refs.values() for name, line in values}
