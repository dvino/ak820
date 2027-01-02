#!/usr/bin/env python3
"""Measure register preservation and XSEG ordering separately and together."""
import argparse
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
XDATA = HERE.parent / 'ak820-xdata-20270101'
SELECTION = HERE.parent / 'ak820-vial-selection-20270101'
sys.path[:0] = [str(SELECTION), str(XDATA)]
import select_actions as selector
import choices
import entry_guard
import link
import measure
import optimizer
import preserved
import regression
import relax
import relocate_xdata
import trace_xdata
from generate import ROOT
from link import IMAGE, config, load_json, replay, require, sha, short, xdata

WINNER = 'bit-borrow'
REFERENCE = SELECTION / 'selection.json'
SCAN = XDATA / 'scan.json'


def sources():
    tests = ROOT / 'qmk-8051-ak820/tests'
    files = [*HERE.glob('*.py'), *XDATA.glob('*.py'), REFERENCE, SCAN,
             tests / 'ak820_stack/analyze.py', *(Path(mod.__file__) for mod in
             (trace_xdata.dm, trace_xdata.ko, trace_xdata.tap))]
    return {str(p.relative_to(ROOT)): sha(p) for p in files}


def authenticate(main, selection, tools):
    """Use a fully checked control and verify the link and stack again."""
    before = replay.authenticate(main, tools)
    expected, actual = map(load_json, (REFERENCE, selection / 'selection.json'))
    parent = selection / WINNER
    require(actual['full_profile'] and expected['full_profile']
            and actual['selected'] == expected['selected'] == WINNER
            and actual['sources'] == expected['sources'] == selector.inputs()
            and actual['beta'] == before['identity']['ihx_sha256'] == replay.BASE_IHX,
            'Wrong control experiment')
    summary = actual['variants'][WINNER]
    frozen = expected['variants'][WINNER]
    require(all(summary[k] == v for k, v in frozen.items() if k != 'witnesses')
            and summary['witnesses'].keys() == frozen['witnesses'].keys(), 'Changed control metrics')
    require(summary['ihx'] == frozen['ihx'] == sha(parent / IMAGE)
            and summary['ihx'] == actual['repeat']['ihx'], 'Wrong control image')
    require(actual['regression_sha256'].keys() == expected['regression_sha256'].keys(),
            'Incomplete prior full regression')
    for name, digest in {**summary['witnesses'], **actual['regression_sha256']}.items():
        require(sha(parent / name) == digest, 'Changed control evidence: ' + name)
    for name in ('measurements/checks.json', 'probes/results.json', 'dce/' + choices.UNIT):
        require(summary['witnesses'][name] == frozen['witnesses'][name], 'Unexpected control: ' + name)
    calls = load_json(parent / 'short-calls.json')
    short.validate_saved(parent, parent / IMAGE, calls)
    report = load_json(parent / 'build-report.json')
    measure.verify(parent, report['identity'])
    require(report['configuration'] == before['configuration']
            and calls['placement']['order'] == expected['orders'][frozen['order_index']],
            'Unexpected configuration or order')
    return parent, summary, report, calls, actual['regression_sha256']


def raw(build):
    path = build / 'shortcalls/baseline.ihx'
    data = short.ihx_bytes(path)
    modules = short.modules(build / 'shortcalls-input', data)
    symbols = short.code_symbols(path.with_suffix('.map'))
    return data, modules, symbols


def assemble(build, tools, labels):
    path = build / 'shortcalls/baseline.ihx'
    path.parent.mkdir()
    relax.assemble(build / 'shortcalls-input', path, tools)
    require(xdata(build / 'shortcalls-input') == labels, 'Unplanned XDATA relocation')
    return raw(build)


def load_edits(main, binary, output, modules, symbols, labels):
    protected = load_json(main / 'parameter-spills-context.json')['protected_modules']
    groups = optimizer.blocks(modules, symbols, protected, labels)
    edits = optimizer.plan(groups, binary, output)
    return edits, sum(len(bytes.fromhex(r['old'])) - len(bytes.fromhex(r['new'])) for r in edits)


def relocate(main, output, tools, binary):
    """Replay the pre-existing edits from scratch on the changed data layout."""
    scan = relocate_xdata.scan.project(main, binary)
    recorded = load_json(SCAN)
    # Maps, NoICE records and the generated object's path include the build root.
    # Authenticate those against this run. Compare all semantic inputs and results.
    require(scan.keys() == recorded.keys() and
            all(scan[k] == v for k, v in recorded.items() if k not in ('inputs', 'source_snapshot')),
            'XDATA scan differs')
    (output / 'scan.json').write_bytes(config.canonical(scan))
    source = main / 'shortcalls-input'
    old, modules, syms = raw(main)
    moved, rust, dead, trial = (output / name for name in ('moved', 'rust', 'dead', 'xdata'))
    for build in (moved, rust, dead, trial):
        build.mkdir()
    expected, labels, refs = relocate_xdata.prepare(source, moved / 'shortcalls-input', modules, syms,
                                                   report=scan)
    data, mid, middle = assemble(moved, tools, labels)
    require(len(data) == len(old), 'Data permutation changed CODE size')
    proofs = dict(xdata=short.verify(expected, mid, syms, middle, []))
    edits, saved = load_edits(main, binary, rust, mid, middle, labels)
    require(saved == scan['combined_optimizer_bytes'], 'XDATA projection did not replay')
    expected = optimizer.apply(moved / 'shortcalls-input', rust / 'shortcalls-input', mid, edits)
    updated, modules, syms = assemble(rust, tools, labels)
    require(len(data) - len(updated) == saved, 'Unexpected new optimizer delta')
    proofs['rust'] = short.verify(expected, modules, middle, syms, [])
    dropped = replay.remove_redundant_pairs(rust / 'shortcalls-input', dead / 'shortcalls-input',
                                           modules, syms)
    data, mid, middle = assemble(dead, tools, labels)
    require(len(updated) - len(data) == len(dropped) * 4, 'Earlier dead restores changed')
    proofs['dead'] = short.verify(modules, mid, syms, middle, [])
    assembly = dict(choices.variants())[WINNER]
    link.replace(dead / 'shortcalls-input', trial / 'shortcalls-input', mid, assembly, True)
    adjusted, new, symbols = assemble(trial, tools, labels)
    proofs['generated'] = short.verify(link.unchanged(mid, assembly, middle),
                                        link.unchanged(new, assembly, symbols), middle, symbols, [])
    report = dict(verified=proofs, edits=edits, changed_loads=refs, selected=scan['selected_mapping'],
                  bytes_before_relaxation=len(adjusted), optimizer_bytes=saved)
    (output / 'relocation.json').write_bytes(config.canonical(report))
    return edits, refs, proofs


def remove_pairs(parent, build, tools):
    build.mkdir()
    data, modules, symbols = raw(parent)
    source = parent / 'shortcalls-input'
    changes = preserved.remove(source, build / 'shortcalls-input', modules, symbols, code=data)
    code, new, moved = assemble(build, tools, xdata(source))
    require(len(data) - len(code) == len(changes) * 4, 'Wrong register pair savings')
    preserved.verify_final(new, moved, changes, code=code)
    proof = short.verify(modules, new, symbols, moved, [])
    return changes, proof


def qualify(build, main, tools, parent, calls, changes, edits, refs, proofs):
    image = build / IMAGE
    code = short.ihx_bytes(image)
    modules = short.modules(build / 'dce', code)
    symbols = short.code_symbols(image.with_suffix('.map'))
    if changes:
        preserved.verify_final(modules, symbols, changes, code=code)
    require(link.sizes(modules) == parent['code_by_function'], 'Action code sizes changed')
    sites = {row.address for fn in parent['code_by_function'] for row in link.rows_for(modules, fn)}
    for edit in edits:
        row = modules[edit['module']].instructions[edit['line'] - 1]
        require(row.data.hex() == edit['new'], 'Rust edit differs')
        sites.add(row.address)
    for name, lineno, *_ in replay.REMOVALS:
        sites.add(modules[name].instructions[lineno-1].address)
    for change in changes:
        sites.add(modules[change['module']].instructions[change['call_line']-1].address)
    for ref in refs:
        sites.add(modules[ref['module']].instructions[ref['line']-1].address)
    resources = config.memory_report(code, config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    require(resources['xram'] == parent['resources']['xram'] and
            resources['internal_ram']['initial_sp'] == parent['resources']['internal_ram']['initial_sp'],
            'Changed RAM footprint')
    files = [image.with_suffix('.'+ext) for ext in ('ihx', 'map', 'mem')]
    identity = {p.suffix[1:] + '_sha256': sha(p) for p in files}
    report = dict(format='ak820-preserved-1', configuration=parent['configuration'], resources=resources,
                  identity=identity, control=parent['identity']['ihx_sha256'],
                  code_by_function=link.sizes(modules), changed_loads=refs, pairs=changes,
                  verified=proofs, short_transfers=calls['saved_bytes'],
                  artifacts=[dict(path=p.name, sha256=sha(p), size=p.stat().st_size) for p in files],
                  hardware_validated=False, physical_device_commands=0, release_approved=False)
    (build / 'build-report.json').write_bytes(config.canonical(report))
    safety = link.runtime(build, tools, identity, resources, main, sites)
    measure.verify(build, identity)
    return report, safety


def copy_control(parent, output):
    """The full-suite runner needs a private replay.json for its A/B control."""
    control = output / 'reference'
    control.mkdir()
    stack = load_json(parent / 'runtime-stack.json')
    names = [str(Path(IMAGE).with_suffix('.'+ext)) for ext in ('ihx', 'map', 'mem')]
    names += ['runtime-stack.json', 'startup.json', 'irq/results.json', 'safety.json',
              *stack['identity']['listing_sha256']]
    for name in names:
        require((parent / name).resolve().is_relative_to(parent)
                and (control / name).resolve().is_relative_to(control), 'Invalid control path')
        (control / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(parent / name, control / name)
    shutil.copyfile(parent / 'build-report.json', control / 'replay.json')
    measure.verify(control, load_json(control / 'replay.json')['identity'])
    return control


def score(builds, seed, binary, solver):
    graphs, plans, pool = {}, {}, [seed]
    for name, build in builds.items():
        _, modules, symbols = raw(build)
        graph = relax.Graph(build / 'shortcalls-input', modules, symbols, seed)
        plan = graph.search(solver, binary, build)
        order = plan.pop('order')
        if order not in pool:
            pool.append(order)
        graphs[name] = graph
        plans[name] = dict(plan, best_index=pool.index(order), graph=graph.key)
        print(f"{name}: {plan['layouts']} orders, {plan['transfers']} short transfers", flush=True)
    for name, graph in graphs.items():
        values = [len(graph.score(binary, order)) for order in pool]
        plans[name].update(scores=values, order_index=values.index(max(values)))
    return graphs, plans, pool


def read_timings(parent, sim):
    samples = load_json(parent / 'probes/results.json')
    require(samples['simulator'] == sha(sim) and samples['ihx'] == sha(parent / IMAGE),
            'Wrong control timings')
    return load_json(parent / 'measurements/checks.json'), samples['cases'], samples['vial_reads']


def account(result, control, changes, refs):
    gross = len(changes)*4 + (load_json(SCAN)['combined_net_bytes'] if refs else 0)
    saved = control['code'] - result['code']
    more = result['short_transfers'] - control['short_transfers']
    require(result['function_sha256'] == control['function_sha256']
            and gross == control['before_relaxation_bytes'] - result['before_relaxation_bytes']
            and saved == gross + more, 'Bad CODE accounting')
    result.update(direct_saving=gross, additional_short_transfers=more,
                  net_saving=saved, eligible=selector.eligible(result, control))


def check_files(base, digests):
    for path, digest in digests.items():
        file = (base / path).resolve()
        require(file.is_relative_to(base) and sha(file) == digest, 'Artifact differs: ' + path)


def verify_results(output, result, parent):
    """Bind the final report to the same files after every regression has exited."""
    check_files(output, {'scan.json': result['scan_sha256'],
                         'relocation.json': result['relocation_sha256']})
    check_files(parent, result['control_regression_sha256'])
    for name, row in {**result['variants'], 'repeat': result['repeat']}.items():
        build = output / name
        check_files(build, {IMAGE: row['ihx'], **row['witnesses']})
        check_files(build, row.get('runtime_files', {}))
        if 'xdata_trace' in row:
            path = f'trace-{name}/results.json'
            check_files(output, {path: row['xdata_trace_sha256']})
            require(load_json(output / path)['summary'] == row['xdata_trace'], 'Trace summary changed')
        if 'rgb_usb_sha256' in row:
            check_files(build, {'rgb-usb/results.json': row['rgb_usb_sha256']})
    if result['full_profile']:
        check_files(output / result['selected'], result['regression_sha256'])


def compare(main, selection, output, full):
    require(__debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Python assertions required')
    require(not any(output.is_relative_to(path) for path in (main, selection)),
            'Use a fresh output directory outside both inputs')
    output.mkdir(parents=True, exist_ok=False)
    inputs = sources()
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    sim = tools / 'bin/s51'
    parent, control, before, previous, prior_regression = authenticate(main, selection, tools)
    control_entries = entry_guard.check(parent, False)
    reference = copy_control(parent, output)
    timings = read_timings(parent, sim)
    seed = previous['placement']['order']
    oracle = measure.portable()
    binary, solver = replay.build_optimizer(output / 'cargo'), relax.compile_search(output)
    binaries = {p.name: sha(p) for p in (binary, solver, sim, tools / 'bin/sdcc', tools / 'bin/sdas8051')}
    _, modules, symbols = raw(main)
    old, saved = load_edits(main, binary, output, modules, symbols, xdata(main / 'shortcalls-input'))
    scan = load_json(SCAN)
    require(saved == scan['baseline_optimizer_bytes'], 'Wrong optimizer control')
    builds = {name: output / name for name in ('xdata', 'preserved', 'combined')}
    edits, refs, proofs = relocate(main, output, tools, binary)
    added, lost = relocate_xdata.scan.proposal_changes(old, edits)
    require(added == scan['combined_proposals_added'] and lost == scan['combined_proposals_removed'],
            'Changed optimizer proposals')
    pairs, proof = remove_pairs(parent, builds['preserved'], tools)
    combined, both = remove_pairs(builds['xdata'], builds['combined'], tools)
    require(pairs == combined, 'Layouts disagree about preserved registers')
    params = {'preserved': (pairs, old, [], dict(preserved=proof)),
              'xdata': ([], edits, refs, proofs),
              'combined': (pairs, edits, refs, dict(proofs, preserved=both))}
    graphs, plans, pool = score(builds, seed, binary, solver)
    rows = {}

    def link_and_check(name, build, graph):
        plan = plans[name]
        calls = relax.finish(build, graph, pool[plan['order_index']], binary, tools)
        require(calls['saved_bytes'] == max(plan['scores']), 'Wrong page selection')
        report, safety = qualify(build, main, tools, before, calls, *params[name])
        entries = entry_guard.check(build, bool(report['pairs']))
        row, _ = selector.check(build, report, safety, sim, oracle, timings)
        row['entry_check'] = {k: v for k, v in entries.items() if not k.endswith('_sha256')}
        row['runtime_files'] = {path: sha(build / path) for path in
                                ('runtime-stack.json', 'startup.json', 'irq/results.json')}
        if report['changed_loads']:
            directory = output / ('trace-' + build.name)
            trace = trace_xdata.check(parent, build, sim, directory)
            expected = [{entry[0]: entry[i] for run in scan['selected_mapping'].values()
                         for entry in run} for i in (1, 2)]
            require(trace['passed'] and trace['addresses'] == expected
                    and trace['images'] == [control['ihx'], row['ihx']], 'Wrong XDATA witnesses')
            row['xdata_trace'] = trace
            row['xdata_trace_sha256'] = sha(directory / 'results.json')
            measure.verify(build, report['identity'])
        account(row, control, report['pairs'], report['changed_loads'])
        print(f"{build.name}: CODE {row['code']}, stack {row['stack_bound']}, "
              f"short transfers {row['short_transfers']}, eligible {row['eligible']}", flush=True)
        return row

    for name, build in builds.items():
        rows[name] = link_and_check(name, build, graphs[name])
    winner = selector.select(rows, control)
    require(winner in builds, 'No eligible improvement')
    chosen, repeat = builds[winner], output / 'repeat'
    selected = rows[winner]
    repeat.mkdir()
    short.write_tree(chosen / 'shortcalls-input', repeat / 'shortcalls-input', [])
    _, modules, symbols = assemble(repeat, tools, xdata(chosen / 'shortcalls-input'))
    graph = relax.Graph(repeat / 'shortcalls-input', modules, symbols, seed)
    require(graph.key == graphs[winner].key, 'Repeat graph changed')
    repeated = link_and_check(winner, repeat, graph)
    require(all(repeated[k] == selected[k] for k in repeated if k not in ('witnesses', 'runtime_files'))
            and all(repeated['witnesses'][p] == selected['witnesses'][p] for p in
                    ('probes/results.json', 'measurements/checks.json')), 'Repeat result differs')
    result = dict(format='ak820-preserved-1', sources=inputs, binaries=binaries, selected=winner,
                  scan_sha256=sha(output / 'scan.json'),
                  control=control, control_entries=control_entries, reference=WINNER,
                  control_regression_sha256=prior_regression,
                  variants=rows, plans=plans, orders=pool,
                  pairs=pairs, relocated_loads=refs, relocation_sha256=sha(output / 'relocation.json'),
                  repeat=repeated,
                  full_profile=False, hardware_validated=False, physical_device_commands=0,
                  release_approved=False)

    def save():
        require(inputs == sources() and selector.inputs() == load_json(REFERENCE)['sources']
                and all(binaries[p.name] == sha(p) for p in
                        (binary, solver, sim, tools / 'bin/sdcc', tools / 'bin/sdas8051')),
                'Source or tool changed')
        check_files(parent, {IMAGE: control['ihx'], **control['witnesses'],
                             'runtime-stack.json': control_entries['stack_sha256'],
                             'startup.json': control_entries['startup_sha256']})
        verify_results(output, result, parent)
        (output / 'results.json').write_bytes(config.canonical(result))

    save()
    if full:
        for name, build in builds.items():
            if name != winner:
                row = regression.timing(reference, build, sim)
                rows[name]['rgb_usb'] = row
                rows[name]['rgb_usb_sha256'] = sha(build / 'rgb-usb/results.json')
                print(f"{name}: RGB, USB, keyboard and encoder comparisons passed", flush=True)
        result['regression'] = regression.regress(main, reference, chosen, tools)
        result['regression_sha256'] = {
            path: sha(chosen / path) for path in
            ('configuration-report.json', 'keyboard.json', 'profile-tests/results.json',
             'rgb-usb/results.json', 'actions/results.json', 'actions/combo.json', 'actions/hold.json')}
        result['full_profile'] = True
        save()
        print('Full offline suites passed', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path)
    parser.add_argument('selection', type=Path, help='completed Vial selector output, with --full')
    parser.add_argument('output', type=Path)
    parser.add_argument('--full', action='store_true', help='run main regressions on the selected link')
    args = parser.parse_args()
    compare(args.main.resolve(), args.selection.resolve(), args.output.resolve(), args.full)
