"""Experimental compiler lane. Never modifies release pins, builds a package or accesses USB."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'ak820-opt'))
from experiment import (QMK, ROOT, IMAGE, config, load_json, optimize_inspected, sha,
                        require, short, spills, optimizer_sources)
from compare import check_image

PREVIOUS = ROOT / 'audits/ak820-opt-20270101/build-report.json'


def inspect_trial(build, toolchain, pinned):
    report = load_json(build / 'build-report.json')
    main = config.profiles.configuration('main')
    require(report['configuration'] == main and report['keyboard'] == 'ajazz/ak820'
            and report['keymap'] == 'vial' and report['code_window'] == [0x3027, 0xd700]
            and report['xram_window'] == [0x440, 0x1000]
            and report['builder_sha256'] == sha(QMK / 'util/build_ak820.py')
            and report['compiler_input_contract'] == config.CANONICAL_POLICY
            and not report['hardware_validated'] and not report['packed_device_update'],
            'Expected an unpackaged canonical main build')
    config.check_feature_defines(report, build, main, toolchain=toolchain)
    tools = spills.tool_hashes(toolchain)
    standard = spills.tool_hashes(pinned)
    require(report['compiler_sha256'] == tools['bin/sdcc']
            and tools == {**standard, 'bin/sdcc': tools['bin/sdcc']}
            and all(sha(pinned / entry['path']) == entry['sha256']
                    for entry in report['sources'] if entry['origin'] == 'toolchain'
                    and entry['path'] != 'bin/sdcc'), 'Only the compiler may differ')
    context = load_json(build / 'parameter-spills-context.json')
    require(context['tools'] == tools, 'Wrong bootstrap tools')
    identity = {s + '_sha256': sha(config.artifact(report, build, s))
                for s in ('ihx', 'map', 'mem')}
    identity.update(compiler_sha256=tools['bin/sdcc'], compiler_version=report['compiler_version'],
                    build_report_sha256=sha(build / 'build-report.json'))
    image = build / IMAGE
    summary = config.check_short_calls(report, build, image)
    code = short.ihx_bytes(image)
    resources = config.memory_report(code, config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    require(resources['code_bytes'] == report['code_bytes'] and summary, 'Invalid pre-Rust size')
    return dict(identity=identity, configuration=main, resources=resources, short_calls=summary)


def check_control(folder):
    report = load_json(folder / 'build-report.json')
    previous = load_json(PREVIOUS)
    if 'optimizer_input' in report:
        previous = load_json(ROOT / 'audits/ak820-sdcc-20270101/build-report.json')
        require(report['optimizer_input']['ihx_sha256'] == previous['optimizer_input']['ihx_sha256'],
                'Unexpected compiler-only control image')
    check_image(folder, report['identity'])
    require(report['optimizer'] == optimizer_sources()
            and report['identity']['ihx_sha256'] == previous['identity']['ihx_sha256']
            and report['baseline']['ihx_sha256'] == previous['baseline']['ihx_sha256']
            and report['resources'] == previous['resources'], 'Control did not reproduce both exact images')
    proof = config.combine_runtime_safety(load_json(folder / 'runtime-stack.json'),
                                          load_json(folder / 'startup.json'), load_json(folder / 'irq/results.json'),
                                          report['identity'], report['resources']['internal_ram'],
                                          config.runtime_source_snapshot())
    require(proof['passed'] and proof == load_json(folder / 'safety.json'), 'Unverified control')
    return report


def run(build, out, compiler, control=None):
    pinned = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    before = inspect_trial(build, compiler, pinned)
    reference = check_control(control) if control else None
    optimize_inspected(build, out, pinned, before, reference=reference)
    require(before == inspect_trial(build, compiler, pinned), 'Changed compiler inputs')
    if not control:
        check_control(out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'out', 'compiler'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--control', type=Path)
    args = parser.parse_args()
    run(args.build.resolve(), args.out.resolve(), args.compiler.resolve(),
        args.control.resolve() if args.control else None)
