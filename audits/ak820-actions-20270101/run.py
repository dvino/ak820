#!/usr/bin/env python3
"""Compare offline AK820 Vial predicate implementations on the same inspected main build."""
import argparse
import hashlib
import os
from pathlib import Path

import generate
import link
import measure
from link import HERE, IMAGE, config, load_json, replay, require, sha, short

VARIANTS = ('override', 'matrix', 'ranges', 'folded', 'unit')


def sources():
    files = [*HERE.glob('*.py'), HERE / generate.UNIT, Path(replay.__file__), Path(generate.codec.__file__),
             Path(measure.linked_domains.__file__), Path(measure.domains.__file__),
             HERE.parent / 'ak820-vialplus-20270101/focus.py',
             Path(measure.rgb_usb.__file__), measure.rgb_usb.HELPER,
             measure.domains.BOARD / 'ak820_combo.c', measure.domains.BOARD / 'ak820_key_override.c',
             measure.domains.ROOT / 'quantum/vial.h',
             measure.REFERENCE / 'linked-actions.json', measure.REFERENCE / 'measurements.json',
             measure.REFERENCE / 'configuration-report.json',
             measure.REFERENCE / 'extra.py', measure.REFERENCE / 'sweep.py']
    return {str(p.relative_to(generate.ROOT)): sha(p) for p in files}


def control(main, output, tools, before):
    binary = replay.build_optimizer(output / 'cargo')
    digest = sha(binary)
    for name in ('rust', 'dead'):
        (output / name).mkdir()
    rust = replay.rust_variant(main, output / 'rust', tools, binary, before)
    parent = replay.dead_variant(main, output / 'dead', tools, binary, rust)
    require(sha(binary) == digest, 'Optimizer changed')
    return binary, digest, rust['edits'], parent


def summarize(build, report, safety, observed, reference):
    mem = report['resources']
    calls = load_json(build / 'short-calls.json')
    code = short.ihx_bytes(build / IMAGE)
    require(len(code) == mem['code_bytes'] and safety['passed'] and
            safety['identity'] == report['identity'], 'Unexpected build or safety identity')
    modules = short.modules(build / 'dce', code)
    functions = link.sizes(modules)
    digests = {name: hashlib.sha256(b''.join(r.data for r in link.rows_for(modules, name))).hexdigest()
               for name in functions}
    tables = report.get('table_bytes', {})
    require(len(code) == calls['final_occupied_bytes'] ==
            calls['baseline_occupied_bytes'] - calls['saved_bytes'], 'Inconsistent short-transfer totals')
    return dict(ihx=sha(build / IMAGE), code=len(code), functions=functions, function_sha256=digests,
                tables=tables, before_relaxation_bytes=calls['baseline_occupied_bytes'],
                validator_bytes=sum(functions.values()) + sum(tables.values()),
                free_main=mem['code_windows'][1]['trailing_free_bytes'],
                free_low=mem['code_windows'][0]['trailing_free_bytes'],
                xram=mem['xram']['bytes'], xram_capacity=mem['xram']['capacity'],
                static_iram=mem['internal_ram']['initial_sp'] + 1,
                stack_bound=safety['stack_bound'], stack_capacity=safety['stack_capacity'],
                foreground=safety['foreground_bound'], irq=safety['irq_bound'],
                startup=safety['pre_main_bound'], main_entry=safety['main_entry_frame_bound'],
                short_transfers=calls['saved_bytes'], edges=calls['verified_control_flow_edges'],
                page_measurements=measure.compare(observed, reference), contracts=observed['contracts'])


def run(main, output, full):
    require(__debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Python assertions required')
    require(not output.is_relative_to(main), 'Use a fresh output directory outside main')
    output.mkdir(parents=True)
    inputs, optimizer = sources(), replay.ex.optimizer_sources()
    tools = config.validate_tools(generate.ROOT / 'toolchains/sdcc-4.6.0')
    sim = tools / 'bin/s51'
    expected = measure.portable()
    require((HERE / generate.UNIT).read_text() ==
            ''.join(generate.standalone(generate.generate('unit')[0])), 'Stale assembly sample')
    before = replay.authenticate(main, tools)
    baseline = load_json(main / 'runtime-safety/summary.json')
    proof = config.combine_runtime_safety(load_json(main / 'runtime-stack.json'),
                                          load_json(main / 'runtime-safety/startup.json'),
                                          load_json(main / 'runtime-safety/irq/results.json'),
                                          before['identity'], before['resources']['internal_ram'],
                                          config.runtime_source_snapshot())
    require(proof['passed'] and all(baseline.get(k) == v for k, v in proof.items()),
            'Expected the original main safety proof')
    binary, digest, edits, parent = control(main, output, tools, before)
    previous = output / 'dead'
    measures = output / 'measurements'
    reference = measure.check(previous, parent['identity'], measures / 'control', sim, expected)
    original = measure.check(main, before['identity'], measures / 'beta', sim, expected)
    reports = {'beta': summarize(main, before, baseline, original, reference),
               'control': summarize(previous, parent, load_json(previous / 'safety.json'),
                                    reference, reference)}
    for name in VARIANTS:
        build = output / name
        report, safety = link.build(name, main, previous, build, tools, binary, edits)
        observed = measure.check(build, report['identity'], measures / name, sim, expected)
        row = reports[name] = summarize(build, report, safety, observed, reference)
        row.update(direct_saving=report['gross_bytes'], net_saving=report['net_bytes'])
        require(digest == sha(binary) and optimizer == replay.ex.optimizer_sources(),
                'Optimizer changed during replay')
        print(f"{name}: {row['code']} CODE, {row['free_main']} free, "
              f"{row['short_transfers']} short transfers, stack {row['stack_bound']}/"
              f"{row['stack_capacity']}, {row['ihx']}", flush=True)

    require(reports['folded']['function_sha256'] == reports['unit']['function_sha256'],
            'Moving the validators changed their machine code')
    # Count bytes only after final placement. Reject any slower exhaustive page.
    eligible = [name for name in VARIANTS if reports[name]['net_saving'] > 0
                and reports[name]['stack_bound'] <= reports['control']['stack_bound']
                and not any(p['slower'] for p in reports[name]['page_measurements'].values())]
    require(eligible, 'No improvement over the stack-layout control')
    winner = min(eligible, key=lambda n: reports[n]['code'])
    results = dict(format='ak820-vial-actions-comparison-1', variants=reports,
                   classifier={k: {field: v[field] for field in ('cases', 'accepted', 'sha256')}
                               for k, v in reference['predicates'].items()},
                   measurements={k: sha(measures / k / 'checks.json') for k in reports},
                   safety={k: sha(output / k / 'safety.json') for k in ('rust', 'dead', *VARIANTS)},
                   selected=winner, sources=inputs, optimizer=optimizer, optimizer_binary=digest,
                   sdcc=sha(tools / 'bin/sdcc'), simulator=sha(sim), hardware_validated=False,
                   physical_device_commands=0, release_approved=False,
                   page_measurement_unit='C52 machine cycles including test loop, 256 pages of 256 inputs',
                   page_measurement_reference='control', full_profile=False)
    require(inputs == sources(), 'Experiment sources changed during replay')
    (output / 'comparison.json').write_bytes(config.canonical(results))
    if full:
        from regression import regress
        results['unit_split_projection'] = link.split_projection(output / 'unit', binary)
        require(sha(binary) == digest and optimizer == replay.ex.optimizer_sources(),
                'Optimizer changed during placement projection')
        results['regression'] = regress(main, previous, output / winner, tools)
        results['regression_sha256'] = {
            path: sha(output / winner / path) for path in
            ('build-report.json', 'configuration-report.json', 'keyboard.json',
             'profile-tests/results.json', 'rgb-usb/results.json',
             'actions/results.json', 'actions/combo.json', 'actions/hold.json')}
        results['full_profile'] = True
        require(inputs == sources(), 'Experiment sources changed during regression')
        (output / 'comparison.json').write_bytes(config.canonical(results))
    print(f"Selected {winner}, {reports['beta']['code'] - reports[winner]['code']} "
          'bytes smaller than beta.1', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path, help='inspected v0.7.0-beta.1 main profile build')
    parser.add_argument('output', type=Path, help='new directory for offline evidence')
    parser.add_argument('--full', action='store_true', help='also test the best image on the main suite')
    args = parser.parse_args()
    run(args.main.resolve(), args.output.resolve(), args.full)
