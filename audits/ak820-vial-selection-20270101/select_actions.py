#!/usr/bin/env python3
"""Compare actual AK820 Vial implementations and legal CSEG placements offline."""
import argparse
import os
from pathlib import Path
import subprocess

import choices
import link
import measure
import probes
import regression
import relax
import run as previous
from choices import HERE, PARENT, UNIT
from generate import ROOT
from link import IMAGE, config, load_json, replay, require, sha, short

REFERENCE = PARENT / 'comparison.json'
CONTROL = '45da8b0f96110de38864b0764741be88a2ae12dcb43cfae82f8176c1f725ef1e'


def inputs():
    ref = load_json(REFERENCE)
    require(previous.sources() == ref['sources'] and replay.ex.optimizer_sources() == ref['optimizer']
            and ref['full_profile'] and ref['variants']['unit']['ihx'] == CONTROL,
            'Unexpected input experiment or optimizer')
    files = [*HERE.glob('*.py'), HERE / 'search.rs', REFERENCE, Path(short.__file__),
             Path(config.__file__), Path(measure.rgb_usb.emitted.__file__)]
    return {str(p.relative_to(ROOT)): sha(p) for p in files}


def baseline(main, output, tools):
    before = replay.authenticate(main, tools)
    safety = load_json(main / 'runtime-safety/summary.json')
    proof = config.combine_runtime_safety(load_json(main / 'runtime-stack.json'),
                                          load_json(main / 'runtime-safety/startup.json'),
                                          load_json(main / 'runtime-safety/irq/results.json'),
                                          before['identity'], before['resources']['internal_ram'],
                                          config.runtime_source_snapshot())
    require(proof['passed'] and all(safety.get(k) == v for k, v in proof.items()),
            'Missing beta.1 safety evidence')
    binary, digest, edits, _ = previous.control(main, output, tools, before)
    unit = output / 'unit'
    report, bound = link.build('unit', main, output / 'dead', unit, tools, binary, edits)
    require(sha(unit / IMAGE) == CONTROL and sha(binary) == digest, 'Unreproducible control')
    # The existing full-suite runner reads the replay report of its control.
    (unit / 'replay.json').write_bytes(config.canonical(report))
    return binary, edits, report, bound


def delta(before, after):
    require(before.keys() == after.keys(), 'Different C52 case groups')
    diff = [(k, i, y-x) for k in before for i, (x, y) in
            enumerate(zip(before[k], after[k], strict=True))]
    require(diff, 'Missing timing samples')
    return dict(cases=len(diff), faster=sum(t < 0 for _, _, t in diff),
                equal=sum(t == 0 for _, _, t in diff),
                slower=[[k, i, t] for k, i, t in diff if t > 0],
                min_cycles=min(t for _, _, t in diff), max_cycles=max(t for _, _, t in diff))


def check(build, report, safety, sim, oracle, reference=None):
    observed = measure.check(build, report['identity'], build / 'measurements', sim, oracle)
    fw = measure.rgb_usb.emitted.Firmware(build, sim, build / 'probes')
    cases = probes.collect(fw)
    reads = regression.reads(fw)
    (build / 'probes/results.json').write_bytes(config.canonical(dict(
        ihx=sha(build / IMAGE), cases=cases, vial_reads=reads, simulator=sha(sim))))
    measure.verify(build, report['identity'])
    ref, samples, packets = reference or (observed, cases, reads)
    result = previous.summarize(build, report, safety, observed, ref)
    result['probes'] = delta(samples, cases)
    result['reads'] = delta({k: [v] for k, v in packets.items()}, {k: [v] for k, v in reads.items()})
    result['read_cycles'] = sum(reads.values())
    result['sweep_cycles'] = sum(d['cycles'] for d in result['page_measurements'].values())
    result['witnesses'] = {name: sha(build / name) for name in
                           ('short-calls.json', 'safety.json', 'measurements/checks.json',
                            'probes/results.json', 'build-report.json', 'dce/' + UNIT)}
    # Full detail stays with the simulator logs. The report carries the common
    # input counts, hashes, per-image timings and any single-case slowdowns.
    result.pop('contracts')
    result.pop('tables')
    return result, (observed, cases, reads)


def eligible(row, control):
    return (row['code'] < control['code'] and row['stack_bound'] <= control['stack_bound']
            and not row['probes']['slower'] and not row['reads']['slower']
            and not any(p['slower'] for p in row['page_measurements'].values()))


def select(rows, control):
    # Stable ties retain the earlier implementation. The generator lists stock first.
    ranked = [name for name, row in rows.items() if eligible(row, control)]
    return min(ranked, default='unit', key=lambda n: (
        rows[n]['code'], rows[n]['read_cycles'], rows[n]['sweep_cycles']))


def original(unit, assembly):
    raw = unit / 'shortcalls/baseline.ihx'
    data = short.ihx_bytes(raw)
    modules = short.modules(unit / 'shortcalls-input', data)
    symbols = short.code_symbols(raw.with_suffix('.map'))
    return link.unchanged(modules, assembly, symbols), symbols


def search_orders(output, unit, variants, baseline_order, original_code, tools, solver, binary):
    """Reuse a score only for identical unrelaxed geometry and identical edges."""
    trials, plans = {}, {}
    pool = [baseline_order]
    for name, assembly in variants.items():
        build = output / name
        graph, proof = relax.stage(build, unit, assembly, original_code, tools, baseline_order)
        if graph.key not in plans:
            plan = graph.search(solver, binary, build)
            order = plan.pop('order')
            if order not in pool:
                pool.append(order)
            plans[graph.key] = dict(plan, representative=name, order_index=pool.index(order))
            print(f"Search {name}: {plan['layouts']} orders, {plan['transfers']} short transfers",
                  flush=True)
        trials[name] = (graph, proof)
    return trials, plans, pool


def compare(main, output, full):
    require(__debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Python assertions required')
    require(not output.is_relative_to(main), 'Use a fresh output directory outside main')
    output.mkdir(parents=True)
    sources = inputs()
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    sim = tools / 'bin/s51'
    oracle = measure.portable()
    solver = relax.compile_search(output)
    binary, edits, control_report, control_bound = baseline(main, output, tools)
    unit = output / 'unit'
    binaries = {p.name: sha(p) for p in (binary, solver, sim, tools / 'bin/sdcc', tools / 'bin/sdas8051')}
    control, reference = check(unit, control_report, control_bound, sim, oracle)
    ref = load_json(REFERENCE)
    require(sha(unit / 'measurements/checks.json') == ref['measurements']['unit']
            and reference[2] == {k: v[1] for k, v in ref['regression']['rgb_usb']['vial_reads'].items()},
            'Control timing or outputs differ from the prior experiment')
    variants = dict(choices.variants())
    original_code = original(unit, variants['stock-stock'])
    seed = load_json(unit / 'short-calls.json')['placement']['order']
    trials, plans, pool = search_orders(output, unit, variants, seed, original_code, tools, solver, binary)
    rows = {}
    for name, (graph, proof) in trials.items():
        build = output / name
        # Give every encoding the best order found by every other encoding.
        scores = [len(graph.score(binary, order)) for order in pool]
        idx = scores.index(max(scores))
        calls = relax.finish(build, graph, pool[idx], binary, tools)
        require(calls['saved_bytes'] == scores[idx], 'Projected and linked savings differ')
        report, safety = relax.qualify(name, build, unit, main, tools, edits, calls, proof)
        row, _ = check(build, report, safety, sim, oracle, reference)
        row.update(graph=graph.key, order_scores=scores, order_index=idx,
                   direct_saving=report['gross_bytes'], net_saving=report['net_bytes'],
                   eligible=eligible(row, control))
        rows[name] = row
        print(f"{name}: CODE {row['code']}, direct {row['direct_saving']}, "
              f"transfers {row['short_transfers']}, slower probes {len(row['probes']['slower'])}, "
              f"eligible {row['eligible']}", flush=True)

    require(control['function_sha256'] == rows['stock-stock']['function_sha256'],
            'Reordering changed the original predicate bytes')
    winner = select(rows, control)
    result = dict(format='ak820-vial-selection-1', sources=sources, binaries=binaries,
                  rustc=subprocess.check_output(['rustc', '--version'], text=True).strip(),
                  compiler=subprocess.check_output([tools / 'bin/sdcc', '-v'], text=True).splitlines()[0],
                  beta=ref['variants']['beta']['ihx'], reference='unit', control=control, variants=rows,
                  graphs=plans, orders=pool, selected=winner, full_profile=False,
                  cycles='C52 machine cycles, including each fixture. Probe indices are zero-based.',
                  selection='Strictly smaller, stack and timings no worse. Order by CODE, read cycles, sweep cycles.',
                  hardware_validated=False, physical_device_commands=0, release_approved=False)
    if winner != 'unit':
        chosen, repeat = output / winner, output / 'repeat'
        selected = rows[winner]
        graph, proof = relax.stage(repeat, unit, variants[winner], original_code, tools, seed)
        require(graph.key == selected['graph'], 'Transfer graph changed')
        calls = relax.finish(repeat, graph, pool[selected['order_index']], binary, tools)
        require(sha(repeat / IMAGE) == selected['ihx'] == sha(chosen / IMAGE), 'Repeat link differs')
        report, safety = relax.qualify(winner, repeat, unit, main, tools, edits, calls, proof)
        repeated, _ = check(repeat, report, safety, sim, oracle, reference)
        require(all(repeated[k] == selected[k] for k in repeated if k != 'witnesses')
                and repeated['witnesses']['probes/results.json'] == selected['witnesses']['probes/results.json']
                and repeated['witnesses']['measurements/checks.json'] ==
                selected['witnesses']['measurements/checks.json'], 'Repeat measurements differ')
        result['repeat'] = dict(ihx=repeated['ihx'], witnesses=repeated['witnesses'])
    print(f'Selected {winner}', flush=True)

    def save():
        require(inputs() == sources and all(binaries[p.name] == sha(p) for p in
                (binary, solver, sim, tools / 'bin/sdcc', tools / 'bin/sdas8051')),
                'Source or tool changed during experiment')
        (output / 'selection.json').write_bytes(config.canonical(result))

    save()
    if full and winner != 'unit':
        result['regression'] = regression.regress(main, unit, chosen, tools)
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
    parser.add_argument('output', type=Path)
    parser.add_argument('--full', action='store_true', help='run main regressions on the selected link')
    args = parser.parse_args()
    compare(args.main.resolve(), args.output.resolve(), args.full)
