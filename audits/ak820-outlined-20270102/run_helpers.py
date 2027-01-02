#!/usr/bin/env python3
"""Measure sharing, tail jumps and helper pointer increments on exact AK820 links."""
from argparse import ArgumentParser
from copy import deepcopy
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'ak820-preserved-20270101'
sys.path.insert(0, str(PARENT))
import run_layout as previous
import entry_guard
import helper_dptr
import mask_data
import mask_bounds
import measure
import preimages
import preserved
import regression
import relax
import select_actions as selector
import suffix
import tail_calls
from generate import ROOT
from link import IMAGE, config, load_json, replay, require, sha, short, xdata

CONTROL = 'f4ebae6f594387d2b0833f97af6c49a74cf2e46adca3c5d39825458c74baea2c'
# M means shared constant data. T means tail jumps. P means pointer changes.
# S means whole-helper suffix aliases.
VARIANTS = {'masks': 'M', 'tails': 'T', 'increments': 'P', 'together': 'MTP', 'shared': 'MTPS'}
REGRESSION_FILES = ('configuration-report.json', 'keyboard.json', 'profile-tests/results.json',
                    'rgb-usb/results.json', 'actions/results.json', 'actions/combo.json', 'actions/hold.json')


def sources():
    files = [*HERE.glob('*.py'), PARENT / 'results.json', PARENT / 'scout/opportunities.json',
             Path(preimages.outline.__file__), Path(preimages.outline.outlining.__file__)]
    inventory = {str(p.relative_to(ROOT)): sha(p) for p in files}
    for path in replay.ex.SOURCES:
        p = replay.ex.HERE / path
        inventory[str(p.relative_to(ROOT))] = sha(p)
    for group in (previous.sources(), selector.inputs(), selector.previous.sources(),
                  config.runtime_source_snapshot(), config.test_source_snapshot()):
        inventory.update(group)
    return dict(sorted(inventory.items()))


def frozen_control(record, frozen):
    require(record == frozen, 'Control metrics, evidence or input digests differ')
    return frozen['variants']['combined']


def authenticate(main, parent, tools):
    control = parent / 'combined'
    record = load_json(parent / 'results.json')
    frozen = load_json(PARENT / 'results.json')
    ref = frozen_control(record, frozen)
    replay.authenticate(main, tools)
    require(record['selected'] == 'combined' and record['full_profile']
            and record['sources'] == previous.sources()
            and record['repeat']['ihx'] == ref['ihx'] == sha(control / IMAGE) == CONTROL,
            'Different control experiment')
    require(set(record['regression_sha256']) == set(REGRESSION_FILES), 'Missing control regression')
    previous.check_files(control, {**ref['witnesses'], **ref['runtime_files'], **record['regression_sha256']})
    previous.check_files(parent, {'relocation.json': record['relocation_sha256']})
    report = load_json(control / 'build-report.json')
    calls = load_json(control / 'short-calls.json')
    short.validate_saved(control, control / IMAGE, calls)
    measure.verify(control, report['identity'])
    entry_guard.check(control, True)
    require(report['pairs'] == record['pairs'] and calls['placement']['order'] ==
            record['orders'][record['plans']['combined']['order_index']], 'Wrong control manifest')
    return control, ref, report, calls, record


def changes(main, control, fixture, tools, modules, symbols, data):
    tree = control / 'shortcalls-input'
    entries = preserved._entries(modules, symbols, data)
    plan = helper_dptr.apply(deepcopy(modules), entries, xdata(tree))
    return preimages.stage(main, fixture, tools, modules, tree / 'outlining.json', plan)


def prepare(control, build, flags, raw, pointer_manifest):
    tree = control / 'shortcalls-input'
    data, original, symbols = raw
    modules = deepcopy(original)
    entries = preserved._entries(original, symbols, data)
    manifest = load_json(tree / 'outlining.json')
    if 'M' in flags:
        mask_bounds.check_exports(tree, False)
        mask_bounds.check(original, symbols, data, entries, cached=False)
    masks = mask_data.apply(modules, symbols, data) if 'M' in flags else {}
    tails = tail_calls.apply(modules, symbols, entries) if 'T' in flags else []
    pointers = helper_dptr.apply(modules, entries, xdata(tree)) if 'P' in flags else []
    folds = suffix.apply(modules, symbols, entries) if 'S' in flags else []
    outline = preimages.project(manifest, original, tails, pointer_manifest if pointers else None)
    if not pointers:
        outline['original_outline_sha256'] = sha(tree / 'outlining.json')
    expected = len(tails) + 2*len(pointers) + sum(r['bytes'] for r in folds) + masks.get('saved_bytes', 0)
    actions = dict(tail=tails, pointer=pointers, constants=masks, folds=folds, gross=expected)
    target = build / 'shortcalls-input'
    short.write_tree(tree, target, [])
    for name, mod in modules.items():
        if mod.source != original[name].source:
            (target / name).write_text(''.join(mod.source))
    (target / 'outlining.json').write_bytes(config.canonical(outline))
    (build / 'transforms.json').write_bytes(config.canonical(actions))
    return modules, actions


def check_edits(linked, labels, actions):
    code, modules, symbols = linked
    entries = preserved._entries(modules, symbols, code)
    sites = set()
    if actions['folds']:
        sites.update(suffix.verify(modules, symbols, entries, actions['folds']))
    if actions['tail']:
        folded = {e['helper']: e['retained'] for e in actions['folds']}
        sites.update(tail_calls.verify(modules, symbols, entries, actions['tail'], folded))
    if actions['pointer']:
        sites.update(helper_dptr.verify(modules, entries, labels, actions['pointer']))
    if actions['constants']:
        sites.update(mask_data.verify(modules, symbols, code, actions['constants']))
        sites.update(mask_bounds.check(modules, symbols, code, entries, cached=True))
    return sites


def assemble(control, build, flags, raw, pointer_manifest, tools):
    build.mkdir()
    expected, actions = prepare(control, build, flags, raw, pointer_manifest)
    labels = xdata(control / 'shortcalls-input')
    linked = previous.assemble(build, tools, labels)
    data, modules, symbols = linked
    check_edits(linked, labels, actions)
    mask_bounds.check_exports(build / 'shortcalls-input', bool(actions['constants']))
    require(len(raw[0])-len(data) == actions['gross'], 'Wrong unrelaxed size')
    proof = short.verify(expected, modules, raw[2], symbols, [])
    return actions, proof


def hash_artifacts(build, row):
    files = ('runtime-stack.json', 'startup.json', 'irq/results.json', 'dce/outlining.json',
             'transforms.json', 'parameter-spills.json', 'shortcalls/baseline.ihx')
    row['extra'] = {name: sha(build / name) for name in files}


def verify(build, row):
    previous.check_files(build, {**row['witnesses'], **row['extra'], IMAGE: row['ihx']})
    measure.verify(build, load_json(build / 'build-report.json')['identity'])
    short.validate_saved(build, build / IMAGE, load_json(build / 'short-calls.json'))
    entry_guard.check(build, True)


def compare(main, parent, out, full, selected):
    require(__debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Python assertions required')
    require(out.is_relative_to(replay.ex.QMK / '.build') and not any(
        out.is_relative_to(path) for path in (main, parent)), 'Use a fresh output in .build')
    out.mkdir(parents=True, exist_ok=False)
    initial = sources()
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    sim = tools / 'bin/s51'
    control, ref, report, calls, record = authenticate(main, parent, tools)
    base = previous.raw(control)
    reference = previous.copy_control(control, out)
    binary, solver = replay.build_optimizer(out / 'cargo'), relax.compile_search(out)
    binaries = [binary, solver, sim, tools / 'bin/sdcc', tools / 'bin/sdas8051']
    tool_hashes = {p.name: sha(p) for p in binaries}
    timings = previous.read_timings(control, sim)
    oracle = measure.portable()
    fixture = out / 'inline'
    inline = changes(main, control, fixture, tools, base[1], base[2], base[0])
    edits = load_json(parent / 'relocation.json')['edits']
    builds = {name: out / name for name in selected}
    inputs = {}
    for name, build in builds.items():
        inputs[name] = assemble(control, build, VARIANTS[name], base, inline, tools)
        print(f"{name}: {inputs[name][0]['gross']} direct bytes", flush=True)
    seed = calls['placement']['order']
    graphs, plans, pool = previous.score(builds, seed, binary, solver)

    def evaluate(name, build, graph, inputs):
        plan = plans[name]
        actions, proof = inputs
        linked = relax.finish(build, graph, pool[plan['order_index']], binary, tools)
        require(linked['saved_bytes'] == max(plan['scores']), 'Wrong final order')
        ihx = build / IMAGE
        code = short.ihx_bytes(ihx)
        modules = short.modules(build / 'dce', code)
        symbols = short.code_symbols(ihx.with_suffix('.map'))
        sites = check_edits((code, modules, symbols), xdata(build / 'dce'), actions)
        mask_bounds.check_exports(build / 'dce', bool(actions['constants']))
        parent_report, safety = previous.qualify(build, main, tools, report, linked, report['pairs'],
                                                 edits, report['changed_loads'], dict(helpers=proof))
        entries = entry_guard.check(build, True)
        stack, boot = [load_json(build / name) for name in ('runtime-stack.json', 'startup.json')]
        roots = stack['roots']
        require(sites <= set(roots['_main']['reachable']) and not sites.intersection(boot['reachable'])
                and not any(sites.intersection(v['reachable']) for k, v in roots.items() if k != '_main'),
                'Edited instructions outside the foreground')
        integrity = preimages.prove(build, fixture if actions['pointer'] else control,
                                     sim, control, actions)
        row, _ = selector.check(build, parent_report, safety, sim, oracle, timings)
        delta = row['short_transfers'] - ref['short_transfers']
        require(row['function_sha256'] == ref['function_sha256']
                and ref['before_relaxation_bytes']-row['before_relaxation_bytes'] == actions['gross']
                and ref['code']-row['code'] == actions['gross']+delta, 'Wrong linked accounting')
        row.update(direct=actions['gross'], additional_short=delta, net=ref['code']-row['code'],
                   eligible=selector.eligible(row, ref), inline=integrity,
                   protected_pcs=sorted(sites), unlisted_runtime=entries['unlisted_runtime'])
        hash_artifacts(build, row)
        print(f"{build.name}: CODE {row['code']}, stack {row['stack_bound']}, "
              f"transfers {row['short_transfers']}, eligible {row['eligible']}", flush=True)
        return row

    rows = {name: evaluate(name, b, graphs[name], inputs[name]) for name, b in builds.items()}
    winner = selector.select(rows, ref)
    require(winner in builds, 'No improvement')
    repeat = out / 'repeat'
    other = assemble(control, repeat, VARIANTS[winner], base, inline, tools)
    require(other == inputs[winner], 'Different transformation')
    _, modules, symbols = previous.raw(repeat)
    graph = relax.Graph(repeat / 'shortcalls-input', modules, symbols, seed)
    require(graph.key == graphs[winner].key, 'Repeat graph changed')
    duplicate = evaluate(winner, repeat, graph, other)
    row = rows[winner]
    require(all(v == row[k] for k, v in duplicate.items() if k not in ('witnesses', 'extra'))
            and all(duplicate['witnesses'][k] == row['witnesses'][k] for k in
                    ('probes/results.json', 'measurements/checks.json')), 'Repeat result differs')
    result = dict(format='ak820-helpers-1', variants=rows, selected=winner, repeat=duplicate,
                  control=ref, plans=plans, orders=pool, binaries=tool_hashes, sources=initial,
                  transforms=inputs[winner][0], hardware_validated=False, physical_device_commands=0,
                  full_profile=False, release_approved=False)

    def save():
        require(initial == sources() and record['sources'] == previous.sources()
                and all(tool_hashes[p.name] == sha(p) for p in binaries), 'Changed tools or inputs')
        verify(repeat, duplicate)
        for key, summary in rows.items():
            verify(builds[key], summary)
        previous.check_files(control, {**ref['witnesses'], **ref['runtime_files'],
                                       **record['regression_sha256']})
        previous.check_files(parent, {'results.json': sha(PARENT / 'results.json'),
                                      'relocation.json': record['relocation_sha256']})
        if result['full_profile']:
            previous.check_files(builds[winner], result['regression_sha256'])
        (out / 'results.json').write_bytes(config.canonical(result))

    save()
    if full:
        chosen = builds[winner]
        check = fixture if inputs[winner][0]['pointer'] else main
        for name, build in builds.items():
            if name != winner:
                rows[name]['rgb_usb'] = regression.timing(reference, build, sim)
                rows[name]['extra']['rgb-usb/results.json'] = sha(build / 'rgb-usb/results.json')
        result['regression'] = regression.regress(check, reference, chosen, tools)
        result['regression_sha256'] = {name: sha(chosen / name) for name in REGRESSION_FILES}
        result['full_profile'] = True
        save()
        print('Full offline suites passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('main', 'layout', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--variants', nargs='+', choices=VARIANTS, default=list(VARIANTS))
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    compare(args.main.resolve(), args.layout.resolve(), args.output.resolve(), args.full, args.variants)
