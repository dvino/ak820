"""Replace only validated function bodies in a copy of the pre-relaxation assembly."""
from bisect import bisect_right
from collections import Counter
import hashlib
from pathlib import Path
import sys

from generate import MODULE, OUTPUT, OVERRIDE, UNIT, generate, lines, standalone

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'ak820-stack-layout-20270101'))
import replay
from experiment import IMAGE, config, load_json, placement, relink, runtime, sha
from optimizer import require, short, xdata

# Pin the exact SDCC input, including the calls which the new routines remove.
BODY_SHA = {
    OUTPUT: '2c95e16a734769d0801ef12be22a7dc5ebbe835bb9d1277fd3e00fdd56423015',
    OVERRIDE: '2b3eddfef948b907b67c4edc5def24a1d36eacff214e12a40ebff67d186a3908',
}


def body(module, function):
    return {i: row for i, row in module.instructions.items() if row.function == function}


def update_outline(path, removed):
    """Project the original outline manifest onto surviving call sites."""
    before = sha(path)
    manifest = load_json(path)
    changes = {}
    for i, group in enumerate(manifest['selected_exact']):
        helper = f'_ak820_outline_{i:04d}'
        sites = group['locations']
        keep = [s for s in sites if (s['module'], s['function']) != (MODULE[OVERRIDE], OVERRIDE)]
        if len(keep) == len(sites):
            continue
        require(len(keep) >= 2 and group['occurrences'] == len(sites),
                'Unexpected outline group: ' + helper)
        changes[helper] = len(sites) - len(keep)
        group.update(locations=keep, occurrences=len(keep),
                     nominal_net_bytes=(len(keep)-1)*group['body_bytes'] -
                     len(keep)*group['call_bytes_per_site'] - group['return_bytes'])
    require(changes == removed and sum(changes.values()) == 9, 'Removed outline calls differ')
    manifest['pre_generator_selection'] = manifest.pop('selection')
    manifest['pre_generator_sha256'] = before
    manifest['removed_override_calls'] = changes
    manifest['selected_nominal_net_bytes'] = sum(g['nominal_net_bytes'] for g in manifest['selected_exact'])
    path.write_bytes(config.canonical(manifest))
    return changes


def replace(source, dest, modules, assembly, separate):
    short.write_tree(source, dest, [])
    removed = Counter()
    for function, program in assembly.items():
        name = MODULE[function]
        module = modules[name]
        rows = body(module, function)
        first, stop = min(rows), max(rows) + 1
        raw = ''.join(module.source[first:stop]).encode()
        require(hashlib.sha256(raw).hexdigest() == BODY_SHA[function],
                'Unexpected original instructions: ' + function)
        removed.update(r.operand for r in rows.values() if r.opcode == 'lcall')
        # Preserve every other line number, including the earlier Rust edits.
        if separate:
            first = module.source.index('_' + function + ':\n')
            require(1 <= min(rows)-first <= 3, 'Unexpected function header')
        replacement = [] if separate else lines(program)
        require(len(replacement) <= stop-first, 'Generated text too long for the source slots')
        module.source[first:stop] = replacement + [';\n']*(stop-first-len(replacement))
        (dest / name).write_text(''.join(module.source))
    if separate:
        require(not (dest / UNIT).exists(), 'Duplicate generated object')
        (dest / UNIT).write_text(''.join(standalone(assembly)))
    return update_outline(dest / 'outlining.json', removed)


def unchanged(modules, functions, symbols):
    """Remove only the designated bodies from the relocation comparison.
    The public entry symbols still bind every external call to them.
    """
    result = dict(modules)
    if UNIT in modules:
        require(result.pop(UNIT).source == standalone(functions), 'Unexpected generated unit')
    replaced = set()
    for function in functions:
        name = UNIT if UNIT in modules else MODULE[function]
        m = modules[name]
        rows = body(m, function)
        require(rows and all(r.area == 'CSEG' for r in rows.values())
                and min(r.address for r in rows.values()) == symbols['_' + function],
                'Wrong entry or area: ' + function)
        replaced.update(r.address + i for r in rows.values() for i in range(len(r.data)))
        if name != UNIT:
            result[name] = short.Module(m.source, {k: v for k, v in m.instructions.items()
                                                   if k not in rows}, m.labels)
    entries = {symbols['_' + f] for f in functions}
    for m in result.values():
        for row in m.instructions.values():
            pc = short.edge(row)
            require(pc not in replaced or pc in entries, 'External edge into a replaced body')
    return result


def verify_data(modules, image, tables):
    combo = modules[MODULE[OUTPUT]]
    for label, data in tables.items():
        pc = combo.labels[OUTPUT, label]
        require(bytes(image[pc+i] for i in range(len(data))) == data,
                'Wrong linked table: ' + label)


def rows_for(modules, function):
    return body(modules[UNIT if UNIT in modules else MODULE[function]], function).values()


def sizes(modules):
    return {f: sum(len(v.data) for v in rows_for(modules, f)) for f in MODULE}


def split_projection(build, binary):
    """Score separate function placements with all other CSEG objects in linked order."""
    source, raw = build / 'shortcalls-input', build / 'shortcalls/baseline.ihx'
    modules = short.modules(source, short.ihx_bytes(raw))
    symbols = short.code_symbols(raw.with_suffix('.map'))
    candidates, _ = short.select(modules, symbols, include_crosspage=True)
    lengths, starts, movable = placement.segments(source, modules)
    calls = load_json(build / 'short-calls.json')
    order = calls['placement']['order'].copy()
    parts = sizes(modules)
    require(UNIT in movable and order[0] != UNIT and lengths[UNIT] == sum(parts.values())
            and starts[UNIT] == symbols['_' + OUTPUT]
            and starts[UNIT] + parts[OUTPUT] == symbols['_' + OVERRIDE], 'Unexpected unit layout')
    slot = order.index(UNIT)
    order[slot:slot+1] = [OUTPUT, OVERRIDE]
    starts.pop(UNIT)
    starts.update({name: symbols['_' + name] for name in parts})
    lengths.update(parts)
    bounds = sorted(starts.values())
    owners = {address: name for name, address in starts.items()}
    end = bounds[-1] + lengths[owners[bounds[-1]]]

    def owner(pc):
        require(pc >= bounds[0], 'Transfer outside CSEG')
        return owners[bounds[bisect_right(bounds, pc)-1]] if pc < end else None

    pairs = [(r['baseline_site'], r['baseline_target']) for r in candidates
             if r['baseline_target'] >= 0x3000]
    edges = [(p, t, owner(p), owner(t)) for p, t in pairs]

    def score(seq):
        address, shift = bounds[0], {None: 0}
        for name in seq:
            shift[name] = address - starts[name]
            address += lengths[name]
        rows = sorted((p + shift[m], t + shift[n]) for p, t, m, n in edges)
        return len(placement.solve(binary, ''.join(f'{p:04x} {t:04x}\n' for p, t in rows)))

    actual = score(order)
    require(actual == calls['saved_bytes'], 'Projection differs from the linked image')
    fixed = [n for n in order if n not in parts]
    # ASlink needs the first object to stay first. Include both relative orders.
    scores = Counter()
    for i in range(1, len(fixed)+1):
        one = fixed[:i] + [OUTPUT] + fixed[i:]
        for j in range(1, len(one)+1):
            scores[score(one[:j] + [OVERRIDE] + one[j:])] += 1
    require(scores[actual] >= 1, 'Missing the joined placement')
    return dict(layouts=sum(scores.values()), best_short_transfers=max(scores),
                joined_short_transfers=actual, ties_at_best=scores[max(scores)],
                fixed_other_objects=len(fixed), model_only=True)


def build(kind, main, control, out, tools, binary, edits):
    image = control / IMAGE
    require(sha(image) == replay.DEAD_IHX and sha(main / IMAGE) == replay.BASE_IHX,
            'Wrong main or stack-layout control')
    control_calls = load_json(control / 'short-calls.json')
    short.validate_saved(control, image, control_calls)
    source = control / 'shortcalls-input'
    baseline = control / 'shortcalls/baseline.ihx'
    data = short.ihx_bytes(baseline)
    old = short.modules(source, data)
    assembly, tables = generate(kind)
    out.mkdir()
    dest = out / 'shortcalls-input'
    removed = replace(source, dest, old, assembly, kind == 'unit')
    calls = relink(out, tools, dest, binary)
    raw = out / 'shortcalls/baseline.ihx'
    new = short.ihx_bytes(raw)
    mid = short.modules(dest, new)
    verify_data(mid, new, tables)
    sym0, sym1 = [short.code_symbols(p.with_suffix('.map')) for p in (baseline, raw)]
    relocation = short.verify(unchanged(old, assembly, sym0), unchanged(mid, assembly, sym1),
                              sym0, sym1, [])
    file = out / IMAGE
    code = short.ihx_bytes(file)
    final = short.modules(out / 'dce', code)
    verify_data(final, code, tables)
    require(xdata(source) == xdata(dest) == xdata(out / 'dce'), 'XDATA allocation changed')
    sites = {row.address for fn in assembly for row in rows_for(final, fn)}
    for edit in edits:
        row = final[edit['module']].instructions[edit['line'] - 1]
        require(row.data.hex() == edit['new'], 'Prior Rust edit changed')
        sites.add(row.address)
    for name, lineno, *_ in replay.REMOVALS:
        sites.add(final[name].instructions[lineno-1].address)
    resources = config.memory_report(code, config.linked_symbols(file.with_suffix('.map')),
                                     file.with_suffix('.mem').read_text())
    reference = load_json(HERE.parent / 'beta0701-20270101/configuration-report.json')
    require(resources['xram'] == reference['resources']['xram'] and
            resources['internal_ram']['initial_sp'] == reference['resources']['internal_ram']['initial_sp'],
            'RAM allocation changed')
    gross = sum(sizes(old).values()) - sum(sizes(mid).values()) - sum(map(len, tables.values()))
    net = len(short.ihx_bytes(image)) - len(code)
    require(gross == len(data) - len(new) and
            net == gross + calls['saved_bytes'] - control_calls['saved_bytes'],
            'Unaccounted CODE change')
    files = [file.with_suffix('.' + ext) for ext in ('ihx', 'map', 'mem')]
    identity = {p.suffix[1:] + '_sha256': sha(p) for p in files}
    report = dict(format='ak820-vial-actions-1', variant=kind, identity=identity,
                  configuration=reference['configuration'], resources=resources,
                  artifacts=[dict(path=p.name, sha256=sha(p), size=p.stat().st_size) for p in files],
                  control=sha(image), removed_calls=removed, unchanged_relocation=relocation,
                  code_by_function=sizes(final), table_bytes={k: len(v) for k, v in tables.items()},
                  gross_bytes=gross, net_bytes=net, short_calls=calls['saved_bytes'],
                  verified_control_flow_edges=calls['verified_control_flow_edges'],
                  physical_device_commands=0, hardware_validated=False, release_approved=False)
    (out / 'build-report.json').write_bytes(config.canonical(report))
    safety = runtime(out, tools, identity, resources, main, sites)
    require(safety['passed'] and all(sha(p) == identity[p.suffix[1:] + '_sha256'] for p in files),
            'Missing or stale runtime proof')
    return report, safety
