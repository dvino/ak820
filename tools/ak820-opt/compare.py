"""Measure both linked images and run the offline main-profile tests after the stack gate."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from experiment import ROOT, QMK, HERE, IMAGE, config, sha, canonical, load_json, require, optimizer_sources

MODELS = ROOT / 'audits/beta7-classic-20261227'
FIELDS = ('keys', 'encoder', 'factory_volume', 'loops', 'rgb_frame_loops',
          'led_handler_rows', 'direct_led_handler_rows', 'busy_ep1', 'usb_ea_masked')


def differences(left, right, path):
    if isinstance(left, dict):
        require(isinstance(right, dict) and left and left.keys() == right.keys(), path)
        for key in sorted(left):
            yield from differences(left[key], right[key], path + '.' + key)
    elif isinstance(left, list):
        require(isinstance(right, list) and left and len(left) == len(right), path)
        for i, (a, b) in enumerate(zip(left, right)):
            yield from differences(a, b, f'{path}[{i}]')
    else:
        require(type(left) is int and type(right) is int and min(left, right) > 0, path)
        yield path, left, right


def check_image(build, identity):
    for suffix in ('ihx', 'map', 'mem'):
        require(sha((build / IMAGE).with_suffix('.' + suffix)) == identity[suffix + '_sha256'],
                'Changed image or map in ' + str(build))


def compare(base, out, tools):
    tools = config.validate_tools(tools)
    require(__debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Python assertions required')
    report = load_json(out / 'build-report.json')
    safety = load_json(out / 'safety.json')
    require(report['format'] == 'ak820-opt-experiment-1' and report['optimizer'] == optimizer_sources()
            and report['optimizer_binary_sha256'] == sha(out / 'cargo/release/ak820-opt')
            and report['configuration'] == config.profiles.configuration('main'),
            'Wrong experiment, profile or optimizer')
    proof = config.combine_runtime_safety(load_json(out / 'runtime-stack.json'),
                                          load_json(out / 'startup.json'), load_json(out / 'irq/results.json'),
                                          report['identity'], report['resources']['internal_ram'],
                                          config.runtime_source_snapshot())
    require(safety == proof and proof['passed'] is True,
            'Missing or stale exact-image safety proof')
    report_sha = sha(out / 'build-report.json')
    paths = [(base, report['baseline']), (out, report['identity'])]
    for build, identity in paths:
        check_image(build, identity)
    out_tests = out / 'profile-tests'
    out_tests.mkdir()
    results = dict(format='ak820-opt-tests-1', baseline=report['baseline'], identity=report['identity'],
                   simulator_sha256=sha(tools / 'bin/s51'), build_report_sha256=report_sha,
                   versions=report['versions'], hardware_validated=False,
                   physical_device_commands=0, passed=False, tests={})
    env = dict(os.environ, AK820_SDCC_BIN=str(tools / 'bin'), AK820_ASSEMBLER=str(tools / 'bin/sdas8051'))

    def run(name, cwd, command):
        log = out_tests / (name + '.log')
        with log.open('wb') as stream:
            result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
        check_image(out, report['identity'])
        results['tests'][name] = dict(exit_code=result.returncode, log_sha256=sha(log))
        (out_tests / 'results.json').write_bytes(canonical(results))
        require(not result.returncode, f'{name} failed, see {log}')

    def model(test, build, directory, *extra):
        run(directory, ROOT, [sys.executable, MODELS / (test + '.py'), '--qmk', QMK,
                              '--build', build, '--s51', tools / 'bin/s51',
                              '--output', out_tests / directory, *extra])
        return load_json(out_tests / directory / (test + '.json'))

    run('rust', HERE, ['cargo', 'test', '--offline', '--locked', '--target-dir', out / 'cargo'])
    run('checker', HERE, [sys.executable, '-B', 'test_optimizer.py'])
    old, new = [model('latency', build, folder, '--nvm', '0xd700')
                for (build, _), folder in zip(paths, ('baseline', 'optimized'))]
    for (_, identity), data in zip(paths, (old, new)):
        require(all(data[key] == identity[key] for key in ('ihx_sha256', 'map_sha256')),
                'Latency evidence for another image')
    require(all(old[k] == new[k] for k in ('format', 'unit', 'scope', 'profile', 'nvm_base',
                                            'auto_shift', 'simulator_sha256', 'runner_sha256',
                                            'helper_sha256')), 'Incompatible timing models')
    results['cycles'] = {name: [a, b] for k in FIELDS for name, a, b in differences(old[k], new[k], k)}
    slow = [k for k, (a, b) in results['cycles'].items() if b > a]
    (out_tests / 'results.json').write_bytes(canonical(results))
    require(not slow, f'Slower modeled paths: {slow}')
    print(f"{len(results['cycles'])} timing samples, none slower", flush=True)
    stream = model('stream', out, 'stream')
    require(stream['ihx_sha256'] == report['identity']['ihx_sha256'], 'Wrong stream image')
    sources = config.test_source_snapshot()
    for name, cwd, command in config.profile_test_plan('main', out, tools):
        run(name, cwd, command)
    require(sources == config.test_source_snapshot() and report['optimizer'] == optimizer_sources()
            and sha(out / 'build-report.json') == report_sha, 'Regression sources or report changed')
    for build, identity in paths:
        check_image(build, identity)
    results['passed'] = True
    (out_tests / 'results.json').write_bytes(canonical(results))
    print(f"{len(results['tests'])} offline checks passed")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--toolchain', type=Path, default=ROOT / 'toolchains/sdcc-4.6.0')
    args = parser.parse_args()
    compare(args.baseline.resolve(), args.output.resolve(), args.toolchain.resolve())
