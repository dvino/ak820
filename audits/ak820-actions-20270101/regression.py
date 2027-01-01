"""Repeat the existing main suites and exercise generated actions on the selected IHX."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from link import IMAGE, config, load_json, replay, require, sha
from generate import ROOT
from measure import REFERENCE, rgb_usb, verify
from focus import cycles
import extra
import sweep


def fixture_configuration(main, build, tools):
    """Bind the RGB and Combo fixtures to this link without importing release approval."""
    base = load_json(main / 'configuration-report.json')
    report = load_json(build / 'build-report.json')
    selected = report['configuration']
    identity = report['identity']
    verify(build, identity)
    digest = hashlib.sha256(config.canonical(selected)).hexdigest()
    require(selected == base['configuration'] == config.profiles.configuration('main')
            and base['identity']['configuration_sha256'] == digest
            and base['identity']['compiler_sha256'] == sha(tools / 'bin/sdcc')
            and base['identity']['ihx_sha256'] == replay.BASE_IHX,
            'Fixture profile differs from authenticated main')
    binding = dict(identity, build_report_sha256=sha(build / 'build-report.json'),
                   configuration_sha256=digest, compiler_sha256=base['identity']['compiler_sha256'],
                   profile='main', nvm_schema=selected['nvm_schema'])
    fixture = dict(format=config.FORMAT, configuration=selected, identity=binding,
                   experiment=report['format'], resources=report['resources'],
                   release_approved=False, offline_tests_passed=False, hardware_validated=False,
                   physical_device_commands=0, release_blockers=['Experimental link for offline tests only'])
    path = build / 'configuration-report.json'
    path.write_bytes(config.canonical(fixture))
    return sha(path)


def profile(main, build, tools, identity):
    # The release inspector requires the stock transform chain. For experiments
    # use the same test plan, binding each test to the experimental link instead.
    verify(build, identity)
    shutil.copytree(main / 'dce-input', build / 'dce-input')
    header = Path('obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h')
    (build / header).parent.mkdir(parents=True)
    shutil.copyfile(main / header, build / header)
    output = build / 'profile-tests'
    output.mkdir()
    report = dict(format='ak820-profile-tests-1', profile='main', identity=identity, tests=[],
                  source_files=config.test_source_snapshot(), hardware_validated=False,
                  physical_device_commands=0, passed=False, release_approved=False)
    env = dict(os.environ, AK820_SDCC_BIN=str(tools / 'bin'),
               AK820_ASSEMBLER=str(tools / 'bin/sdas8051'))
    for name, cwd, command in config.profile_test_plan('main', build, tools):
        verify(build, identity)
        log = output / (name + '.log')
        with log.open('wb') as stream:
            run = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
        verify(build, identity)
        report['tests'].append(dict(id=name, cwd=str(cwd), command=command, exit_code=run.returncode,
                                    log_sha256=sha(log), build_before=identity, build_after=identity))
        (output / 'results.json').write_bytes(config.canonical(report))
        require(run.returncode == 0, f'Suite failed: {log}')
    report['passed'] = True
    config.validate_profile_tests(report, 'main', identity, build, tools)
    (output / 'results.json').write_bytes(config.canonical(report))
    return len(report['tests'])


def reads(fw):
    """Read each Vial slot through RAW HID. The last two rows per type are invalid."""
    cases = {
        'tap_dance': (1, 0xddc4, [
            [0]*5, [4, 5, 0, 0, 200], [0x7c10, 0x7c53, 0x7c70, 0x7c7b, 200],
            [0x0170, 0x0144, 0x01a5, 0x1fdf, 200], [0x5200, 0x5221, 0x5243, 0x5265, 180],
            [0x7820, 0x7700, 0x7014, 0x7000, 200], [0x5700, 4, 0, 0, 200], [4, 5, 6, 0x10a5, 200]]),
        'combo': (3, 0xdd58, [
            [0]*5, [4, 5, 0, 0, 6], [4, 5, 6, 7, 0x7c79], [4, 5, 0, 0, 0x1fdf],
            [4, 5, 0, 0, 0x7820], [4, 5, 0, 0, 0x7000], [4, 5, 0, 0, 0x10df], [4, 4, 0, 0, 0x7000]]),
        'key_override': (5, 0xde18, [
            [0]*5, [4, 5, 63, 1, 0x8700], [4, 0x1fe7, 63, 1, 0x8700],
            [0, 0x0100, 0xffff, 0x5500, 0xbf00], [0xa4, 0x1004, 63, 1, 0x8700],
            [4, 0x0104, 63, 1, 0x8700], [4, 0x10e0, 63, 1, 0x8700], [4, 5, 63, 1, 0xc700]])
    }
    memory = rgb_usb.emitted.memory
    commands = fw.initialize()
    expected = {}
    for _, address, rows in cases.values():
        commands.append(memory('rom', address, b''.join(struct.pack('<5H', *row) for row in rows)))
    commands += fw.call('_eeprom_driver_init') + fw.write('_vial_unlocked', [1])
    for kind, (op, _, rows) in cases.items():
        for i, row in enumerate(rows):
            name = f'{kind}_{i}'
            commands.append(memory('xram', 0x2203, [0x12]))
            commands += fw.write('_raw_buffer', [0xfe, 13, op, i] + [0]*28) + fw.write('_raw_state', [2])
            commands += ['echo @@begin_' + name] + fw.call('_ak820_usb_raw_task') + ['echo @@end_' + name]
            commands += fw.dump(name, 'xram', 0x10c0, 32) + fw.dump(name + '_ack', 'xram', 0x2203, 1)
            commands += fw.dump(name + '_length', 'xram', 0x220b, 1)
            expected[name] = bytes(1) + (struct.pack('<5H', *row) if i < 6 else bytes(10)) + bytes(21)
    log, _ = fw.execute('vial_read', commands)
    for name, packet in expected.items():
        require(bytes(fw.extract(log, name, 0x10c0, 32)) == packet and
                fw.extract(log, name + '_ack', 0x2203, 1) == [0x10] and
                fw.extract(log, name + '_length', 0x220b, 1) == [32], 'Wrong Vial reply: ' + name)
    return {name: cycles(log, name) for name in expected}


def timing(control, build, sim):
    """Compare the stack-layout control to the selected variant in both orders."""
    baseline = load_json(REFERENCE / 'measurements.json')
    require(baseline['simulator'] == sha(sim) and baseline['ihx'][-1] == replay.BASE_IHX,
            'Mismatched beta timing evidence')
    results = dict(images=[sha(p / IMAGE) for p in (control, build)], unit=baseline['unit'],
                   simulator=sha(sim), faster=0, equal=0, slower=[], frames=0, cases={})
    machines = [rgb_usb.emitted.Firmware(b, sim, build / 'rgb-usb' / name)
                for b, name in [(control, 'control'), (build, 'candidate')]]
    left, right = map(reads, machines)
    require((right, left) == tuple(map(reads, reversed(machines))), 'Unstable Vial read timing')
    require(all(right[k] <= v for k, v in left.items()), 'Slower Vial read')
    results['vial_reads'] = {k: [v, right[k]] for k, v in left.items()}
    for mode in rgb_usb.MODES:
        for action in rgb_usb.INPUTS:
            name = mode + '-' + action
            pair = {}
            for i in (0, 1, 1, 0):
                data = rgb_usb.sample(machines[i], mode, action)
                require(pair.setdefault(i, data) == data, 'Unstable model: ' + name)
            (left, frames, _), (right, other, _) = pair.values()
            digest = hashlib.sha256(b''.join(frames.values())).hexdigest()
            require(left.keys() == right.keys() and frames == other and
                    digest == baseline['scenarios'][name]['dma'], 'Changed RGB/USB data: ' + name)
            results['frames'] += len(frames)
            results['cases'][name] = dict(dma=digest, cycles={k: [v, right[k]] for k, v in left.items()})
            for k, v in left.items():
                if right[k] > v:
                    results['slower'].append([name, k, v, right[k]])
                else:
                    results['equal' if v == right[k] else 'faster'] += 1
    (build / 'rgb-usb/results.json').write_bytes(config.canonical(results))
    require(not results['slower'], 'RGB/USB timing regression')
    return {k: results[k] for k in ('frames', 'faster', 'equal', 'slower', 'vial_reads')}


def actions(build, sim):
    fw = rgb_usb.emitted.Firmware(build, sim, build / 'actions')
    groups = {}
    for test in (extra.wrapped, extra.replacements, extra.rgb, extra.controls,
                 extra.autoshift, extra.layer_lock, extra.overlap):
        cases = list(test(fw))
        require(cases and all(c['passed'] for c in cases), 'Action test failed: ' + test.__name__)
        groups[test.__name__] = cases
    groups['oneshot'] = list(extra.oneshot(build, sim, fw.output))
    require(len(groups['oneshot']) == 24 and all(c['passed'] for c in groups['oneshot']),
            'One Shot checks failed')
    writes = extra.storage(build, sim, fw.output)
    require(writes['passed'] and writes['image_sha256'] == sha(build / IMAGE), 'Storage test failed')
    (fw.output / 'results.json').write_bytes(config.canonical(
        dict(ihx=sha(build / IMAGE), groups=groups, storage=writes, hardware_validated=False)))
    counts = {k: len(v) for k, v in groups.items()}
    for route in ('combo', 'hold'):
        machine = rgb_usb.emitted.Firmware(build, sim, fw.output / route)
        observations = [sweep.exercise(machine, route, p, k) for p in sweep.MASKS for k in sweep.LOW]
        require(len({o[0] for o in observations}) == 1470, 'Gesture sweep incomplete')
        (fw.output / (route + '.json')).write_bytes(config.canonical(observations))
        counts[route + '_sweep'] = len(observations)
    counts['accepted_edits'] = len(writes['checks'])
    counts['rejected_edits'] = sum(len(c['rejected']) for c in writes['checks'])
    return counts


def regress(main, control, build, tools):
    sim = tools / 'bin/s51'
    identity = load_json(build / 'build-report.json')['identity']
    verify(control, load_json(control / 'replay.json')['identity'])
    binding = fixture_configuration(main, build, tools)
    tests = dict(rgb_usb=timing(control, build, sim))
    print('RGB, USB, keyboard and encoder comparisons passed', flush=True)
    keyboard = build / 'keyboard.json'
    with (build / 'keyboard.log').open('wb') as log:
        subprocess.run([sys.executable, ROOT / 'tools/test_keyboard.py', '--host', '--require-toolchain',
                        '--toolchain', tools, '--build-dir', build, '--iap-fault-profile', 'guarded-erase',
                        '--output', keyboard], cwd=ROOT, check=True, stdout=log, stderr=subprocess.STDOUT)
    checks = config.validate_tests(keyboard, identity)
    tests.update(keyboard_suites=checks['suites'], unit_tests=checks['unit_tests'])
    print(f"{checks['suites']} keyboard suites passed", flush=True)
    tests['profile_suites'] = profile(main, build, tools, identity)
    print(f"{tests['profile_suites']} main suites passed", flush=True)
    tests['actions'] = actions(build, sim)
    verify(build, identity)
    require(binding == sha(build / 'configuration-report.json'), 'Changed test configuration')
    return tests
