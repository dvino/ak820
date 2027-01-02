"""Replay the recorded private XSEG permutation on an authenticated copy.

This validates direct symbolic references, not arbitrary computed XDATA pointers.
It is an experiment helper, not a proof of firmware safety.
"""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'ak820-vial-selection-20270101'))
import select_actions  # establishes the experiment's dependency paths
from link import short, require, xdata
import optimizer as opt
import placement_scan as scan

MAPPING = {
    'ak820_dynamic_macro.asm': [['_dm_down', 1730, 1729, 1, 579], ['_dm_index', 1729, 1731, 1, 577], ['_dm_mods', 1731, 1730, 1, 581], ['_dm_time', 1732, 1732, 2, 583]],
    'ak820_key_override.asm': [['_current_layer', 1759, 1759, 1, 574], ['_current_mods', 1758, 1757, 1, 572], ['_trigger', 1757, 1758, 1, 570]],
    'ak820_tapping.asm': [['_oneshot_hold_time', 2188, 2192, 2, 626], ['_recent_code', 2192, 2188, 2, 630], ['_recent_time', 2190, 2190, 2, 628], ['_taps', 2187, 2187, 1, 624]],
}


def prepare(source, dest, modules, symbols, *, report=None):
    """Copy and reorder; return (expected_modules, expected_xdata, changed_loads).

    Loads identify module, one-based line, and old/new encoded bytes as hex.
    Caller must relink and independently verify the returned expectations.
    """
    source, dest = Path(source).resolve(), Path(dest).absolute()
    require(not dest.is_symlink() and not dest.resolve().is_relative_to(source.parent), 'Destination must be outside input profile')
    if report is None:
        report = json.loads(Path(__file__).with_name('scan.json').read_text())
    require(report['format'] == 'ak820-xdata-run-scan-2' and report['selected_mapping'] == MAPPING, 'Unexpected selected mapping')
    require(short.source_snapshot(source) == report['source_snapshot'], 'Source snapshot differs')
    base = source.parent
    require(report['inputs']['shortcalls/baseline.ihx'] == scan.IMAGE_SHA256, 'Unexpected input image')
    for name in ('shortcalls/baseline.ihx', 'shortcalls/baseline.map', 'shortcalls/baseline.noi', 'parameter-spills-context.json'):
        require(short.digest(base / name) == report['inputs'][name], 'Baseline identity differs: ' + name)
    actual = short.modules(source, short.ihx_bytes(base / 'shortcalls/baseline.ihx'))
    require(actual == modules and symbols == short.code_symbols(base / 'shortcalls/baseline.map'), 'Unauthenticated modules or symbols')
    labels = xdata(source)
    protected = set(json.loads((base / 'parameter-spills-context.json').read_text())['protected_modules'])
    expected = deepcopy(modules)
    expected_xdata = dict(labels)
    changed = []
    for name, entries in MAPPING.items():
        require(name not in protected and short.eligible(name), 'Protected module')
        old_order = sorted(entries, key=lambda e: e[1])
        new_order = sorted(entries, key=lambda e: e[2])
        require(all(a[1] + a[3] == b[1] and a[4] + 2 == b[4] for a, b in zip(old_order, old_order[1:])), 'Noncontiguous old run')
        require(all(a[2] + a[3] == b[2] for a, b in zip(new_order, new_order[1:])) and old_order[0][1] == new_order[0][2] and old_order[-1][1] + old_order[-1][3] == new_order[-1][2] + new_order[-1][3], 'Invalid new run')
        pairs = scan.candidates(name, modules[name], labels, protected)
        require(all(any(p['first'] == a[0] and p['second'] == b[0] for p in pairs) for a, b in zip(old_order, old_order[1:])), 'Unvalidated declaration run')
        run_addresses = set(range(old_order[0][1], old_order[-1][1] + old_order[-1][3]))
        for sym, old, new, size, line in entries:
            require(labels.get((name, sym)) == old and sum(s == sym for _, s in labels) == 1, 'Ambiguous XDATA symbol')
            require(not any((owner, other) != (name, sym) and address in range(old, old + size) for (owner, other), address in labels.items()), 'XDATA alias')
            pattern = re.compile(r'(?<!\w)' + re.escape(sym) + r'(?!\w)')
            require(not any(pattern.search(text.split(';', 1)[0]) for other, mod in modules.items() if other != name for text in mod.source), 'Cross-module symbol reference')
            expected_xdata[name, sym] = new
            for key, address in list(expected[name].labels.items()):
                if key[1] == sym:
                    require(address == old, 'Declaration label address differs')
                    expected[name].labels[key] = new
        # Reject visible numeric DPTR aliases and unsupported local symbolic uses.
        for other, mod in modules.items():
            for i, ins in mod.instructions.items():
                if ins.opcode == 'mov' and ins.data[:1] == b'\x90' and int.from_bytes(ins.data[1:], 'big') in run_addresses:
                    match = opt.LOAD.fullmatch(ins.operand)
                    entry = next((e for e in entries if match and (match[1] or match[2]) == e[0] and other == name), None)
                    require(entry is not None and opt.data_load(other, ins, labels), 'Numeric or unsupported XDATA alias')
                    require(not any(r.function == ins.function and (r.opcode == 'jmp' or 'pc' in r.operand.lower()) for r in mod.instructions.values()), 'Unreviewed PC-relative function')
                    value = int.from_bytes(ins.data[1:], 'big') + entry[2] - entry[1]
                    if value != int.from_bytes(ins.data[1:], 'big'):
                        data = b'\x90' + value.to_bytes(2, 'big')
                        expected[other].instructions[i] = replace(ins, data=data)
                        changed.append(dict(module=other, line=i + 1, old=ins.data.hex(), new=data.hex()))
        chunks = {e[0]: modules[name].source[e[4]-1:e[4]+1] for e in entries}
        start = old_order[0][4] - 1
        expected[name].source[start:start + 2 * len(entries)] = [line for e in new_order for line in chunks[e[0]]]
    short.write_tree(source, dest, [])
    for name in MAPPING:
        (dest / name).write_text(''.join(expected[name].source))
    return expected, expected_xdata, changed
