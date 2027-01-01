#!/usr/bin/env python3
"""Relink an inspected AK820 main build offline. Never produces an update package."""
import argparse
from collections import Counter
import os
from pathlib import Path
import shutil
import subprocess
import sys

import placement

from optimizer import GUARDS, HERE, QMK, OPS, apply, blocks, plan, require, short, xdata

ROOT = QMK.parent
sys.path.insert(0, str(ROOT / 'tools'))
import ak820_parameter_spills as spills
import configure_firmware as config
from configure_firmware import canonical, load_json, sha

IMAGE = 'ajazz_ak820_vial.ihx'
SOURCES = ('src/main.rs', 'src/pages.rs', 'Cargo.toml', 'Cargo.lock', 'optimizer.py',
           'experiment.py', 'placement.py', 'compare.py', 'test_optimizer.py')


def optimizer_sources():
    return {name: sha(HERE / name) for name in SOURCES}


def relink(out, tools, source, binary):
    def link(tree, image, label, limit, order=None):
        for asm in sorted(tree.rglob('*.asm')):
            subprocess.run([tools / 'bin/sdas8051', '-plosgffw', asm.with_suffix('.rel'), asm],
                           check=True, cwd=QMK, timeout=60, env=config.build_environment(os.environ))
        cmd = [tools / 'bin/sdcc', '-mmcs51', '--model-large', '--iram-size', '0x100',
               '--xram-loc', '0x440', '--xram-size', '0xbc0', '--code-loc', '0x3027',
               '--code-size', limit, '--opt-code-size', '-Wl-j', '-Wl-bAK820LOW=0x28a0',
               *placement.objects(tree, order), '-o', image]
        run = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             cwd=QMK, timeout=60, env=config.build_environment(os.environ))
        (out / (label + '.log')).write_text(run.stdout)
        require(not run.stdout.strip() and not run.returncode,
                f'Link failed or produced diagnostics in {label}')

    original = short.source_snapshot(source)
    image = out / 'shortcalls/baseline.ihx'
    image.parent.mkdir()
    link(source, image, 'pre-relaxation', '0x10000')
    data = short.ihx_bytes(image)
    modules = short.modules(source, data)
    candidates, excluded = short.select(modules, short.code_symbols(image.with_suffix('.map')),
                                        include_crosspage=True)
    # All sites move in CSEG. Fixed low-window targets cannot share a
    # page with any CSEG site and are outside the solver's address model.
    by_pc = {c['baseline_site']: c for c in candidates}
    require(len(by_pc) == len(candidates), 'Duplicate transfer site')
    sites, order = placement.place(source, modules, by_pc, binary, out)
    layout = dict(candidates=[by_pc[pc] for pc in sites], excluded=excluded,
                  selector='ak820-opt-pages-v2', placement=order, baseline_image_sha256=sha(image),
                  baseline_occupied_bytes=len(data), input_sources_sha256=original)
    dest = out / 'dce'
    short.write_tree(source, dest, layout['candidates'])
    link(dest, out / IMAGE, 'link', '0xd700', order)
    return short.finish(source, dest, out / 'shortcalls/baseline.ihx', out / IMAGE,
                        layout, out / 'short-calls.json')


def runtime(out, tools, identity, resources, base, sites):
    sources = config.runtime_source_snapshot()
    config.run_runtime_analysis(out, identity)
    stack = load_json(out / 'runtime-stack.json')
    guards = stack['private_guard_objects']
    require(len(guards) == len(GUARDS) and
            all(any(cell['symbol'].startswith(g) for cell in guards.values()) for g in GUARDS)
            and Counter(r[0] for r in stack['private_guard_reads'].values()) ==
            Counter(map(int, guards))
            and Counter(map(tuple, stack['private_guard_writes'].values())) ==
            Counter((int(cell), state) for cell in guards for state in (True, False)),
            'Incomplete private guard reads or writes')
    irq_pcs = {pc for root in spills.IRQ_ROOTS for pc in stack['roots'][root]['reachable']}
    require(not irq_pcs.intersection(sites), 'Changed instruction is IRQ reachable')
    spills.postlink_audit(QMK, out, base / 'parameter-spills-context.json',
                          out / 'parameter-spills.json', load_json(base / 'parameter-spills.json'),
                          out / 'runtime-stack.json')
    for test, options in [
            ('ak820_startup/stack_contract.py', ['--output', out / 'startup.json']),
            ('ak820_irq/run.py', ['--s51', tools / 'bin/s51', '--output-dir', out / 'irq'])]:
        subprocess.run([sys.executable, '-I', QMK / 'tests' / test, '--build-dir', out, *options],
                       cwd=QMK, check=True, stdout=subprocess.DEVNULL)
    require(sources == config.runtime_source_snapshot(), 'Runtime sources changed')
    proof = config.combine_runtime_safety(stack, load_json(out / 'startup.json'),
                                         load_json(out / 'irq/results.json'), identity,
                                         resources['internal_ram'], sources)
    (out / 'safety.json').write_bytes(canonical(proof))
    require(proof['passed'], 'Incomplete whole-program stack proof')
    return proof


def experiment(base, out, tools):
    tools = config.validate_tools(tools)
    before = config.inspect(base, tools)
    optimize_inspected(base, out, tools, before)


def optimize_inspected(base, out, tools, before, *, reference=None):
    """Relink offline only. A compiler trial may supply its own matched timing control."""
    require(before['configuration'] == config.profiles.configuration('main'), 'Expected main profile')
    require(out.is_relative_to(QMK / '.build') and not out.is_relative_to(base),
            'Use a fresh, separate output under qmk-8051-ak820/.build')
    out.mkdir(parents=True, exist_ok=False)
    hashes = optimizer_sources()
    versions = {name: subprocess.check_output([name, '--version'], text=True, cwd=HERE).strip()
                for name in ('rustc', 'cargo')}
    versions['python'] = sys.version.split()[0]
    subprocess.run(['cargo', 'build', '--locked', '--offline', '--release', '--target-dir', out / 'cargo'],
                   cwd=HERE, check=True)
    binary = out / 'cargo/release/ak820-opt'
    binary_sha = sha(binary)
    source = base / 'shortcalls-input'
    old = base / 'shortcalls/baseline.ihx'
    data = short.ihx_bytes(old)
    symbols = short.code_symbols(old.with_suffix('.map'))
    modules = short.modules(source, data)
    protected = load_json(base / 'parameter-spills-context.json')['protected_modules']
    labels = xdata(source)
    groups = blocks(modules, symbols, protected, labels)
    edits = plan(groups, binary, out)
    saved = sum(len(bytes.fromhex(e['old'])) - len(bytes.fromhex(e['new'])) for e in edits)
    print(f'{len(edits)} edits, {saved} bytes before page relaxation', flush=True)
    dest = out / 'shortcalls-input'
    expected = apply(source, dest, modules, edits)
    calls = relink(out, tools, dest, binary)
    # Verify both transformations separately: only Rust edits may differ in
    # the first link. The existing short-call verifier checks the second.
    intermediate = out / 'shortcalls/baseline.ihx'
    adjusted = short.ihx_bytes(intermediate)
    require(len(data) - len(adjusted) == saved, 'Unexpected CODE delta')
    evidence = short.verify(expected, short.modules(dest, adjusted), symbols,
                            short.code_symbols(intermediate.with_suffix('.map')), [])
    image = out / IMAGE
    code = short.ihx_bytes(image)
    final = short.modules(out / 'dce', code)
    require(xdata(dest) == xdata(out / 'dce') == labels, 'XDATA allocation changed')
    for e in edits:
        row = final[e['module']].instructions[e['line'] - 1]
        require(row.data.hex() == e['new'], 'Final encoding differs')
        e['final_pc'] = row.address
    resources = config.memory_report(code, config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    require(resources['xram'] == before['resources']['xram'] and
            resources['internal_ram']['initial_sp'] == before['resources']['internal_ram']['initial_sp'],
            'RAM allocation changed')
    net = before['resources']['code_bytes'] - len(code)
    require(net > 0 and net == saved + calls['saved_bytes'] - before['short_calls']['saved_bytes'],
            'Inconsistent or unprofitable optimization')
    files = [image.with_suffix(ext) for ext in ('.ihx', '.map', '.mem')]
    identity = {p.suffix[1:] + '_sha256': sha(p) for p in files}
    report = dict(format='ak820-opt-experiment-1', configuration=before['configuration'],
                  baseline=before['identity'], optimizer=hashes, identity=identity, resources=resources,
                  optimizer_binary_sha256=binary_sha, versions=versions,
                  artifacts=[dict(path=p.relative_to(QMK).as_posix(), sha256=sha(p),
                                  size=p.stat().st_size) for p in files],
                  edits=edits, by_instruction=Counter(OPS[e['new']] for e in edits),
                  relocation=evidence, gross_bytes=saved, net_bytes=net,
                  short_calls_before=before['short_calls']['saved_bytes'],
                  short_calls_after=calls['saved_bytes'], short_calls_sha256=sha(out / 'short-calls.json'),
                  hardware_validated=False, physical_device_commands=0, release_approved=False)
    if reference is not None:
        require(reference['configuration'] == before['configuration'], 'Different control profile')
        report.update(optimizer_input=before['identity'], optimizer_saved_bytes=net,
                      baseline=reference['identity'], baseline_code_bytes=reference['resources']['code_bytes'],
                      net_bytes=reference['resources']['code_bytes'] - len(code))
    (out / 'build-report.json').write_bytes(canonical(report))
    safety = runtime(out, tools, identity, resources, base, {e['final_pc'] for e in edits})
    require(all(sha(p) == identity[p.suffix[1:] + '_sha256'] for p in files)
            and hashes == optimizer_sources() and binary_sha == sha(binary), 'Image or optimizer changed')
    # The unmodified pre-outline listings let the independent integrity test
    # check every helper body and call count against the original inputs.
    shutil.copytree(base / 'dce-input', out / 'dce-input')
    definition = Path('obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h')
    (out / definition).parent.mkdir(parents=True)
    shutil.copyfile(base / definition, out / definition)
    print(f"CODE {len(code)} (delta {-report['net_bytes']:+d}), stack {safety['stack_bound']}/{safety['stack_capacity']}, "
          f"XRAM {resources['xram']['bytes']}, IHX {identity['ihx_sha256']}", flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--toolchain', type=Path, default=ROOT / 'toolchains/sdcc-4.6.0')
    args = parser.parse_args()
    experiment(args.baseline.resolve(), args.output.resolve(), args.toolchain.resolve())
