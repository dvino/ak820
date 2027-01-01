#!/usr/bin/env python3
"""Compare interleaved RGB, matrix scan, HID and RAW paths on two linked main images."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/ak820-sdcc'))
from check import QMK, check_control, check_image, config, load_json, optimizer_sources, require, sha

HELPER = QMK / 'tests/ak820_emitted/run.py'
spec = importlib.util.spec_from_file_location('emitted', HELPER)
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)
MODES = ('solid', 'breathing', 'cycle', 'horizontal', 'direct', 'reactive', 'upload')
INPUTS = ('key', 'cw', 'ccw')
CAPS = [8, 0x45, 65, 68, 1, 3, 82, 1, 1, 160, 7, 8, 232, 3] + [0] * 18


def sample(fw, mode, action):
    upload = mode == 'upload'
    effect = 5 if upload else MODES.index(mode) + 1
    key = action == 'key'
    ep = 1 if key else 2
    press = [0, 0, 4, 0, 0, 0, 0, 0] if key else [4, 0xe9 if action == 'cw' else 0xea, 0]
    release = [0] * 8 if key else [4, 0, 0]
    name = mode + '-' + action
    poll, house = fw.call('_protocol_task'), fw.call('_housekeeping_task')
    require(poll[-1] == 'run 0x2600 0x2700', 'Unexpected call fixture')
    slots = [fw.code[fw.address('_ak820_rgb_slots') + i] for i in range(82)]
    require(len(set(slots)) == 82 and max(slots) < 128 and 11 in slots and
            {71, 79}.isdisjoint(slots), 'Unexpected LED mapping')
    defaults = [fw.code[fw.address('_encoder_map') + i] for i in (1, 0, 3, 2)]
    require(defaults == [0, 0xa9, 0, 0xaa], 'Unexpected factory volume mapping')
    checks, measures, frames = {}, {}, []
    cmd = fw.initialize()

    def pins(state):
        cmd.append(emitted.memory('sfr', 0xf1, [0xc3 | ((state & 1) << 5) | ((state & 2) << 3)]))

    def observe(label, where, expected):
        if isinstance(where, str):
            cmd.extend(fw.dump_symbol(label, where, len(expected)))
            where = fw.address(where)
        else:
            cmd.extend(fw.dump(label, 'xram', where, len(expected)))
        checks[label] = where, expected

    def timed(label, commands, runs=1, writes=0):
        measures[label] = runs, writes
        cmd.extend(['echo @@start_' + label] + commands + ['echo @@end_' + label])

    def packet(label, number, expected):
        observe(label + '_ctrl', 0x2200 + number, [0x10])
        observe(label + '_len', 0x2208 + number, [len(expected)])
        observe(label + '_data', 0x1000 + number * 64, expected)

    def complete(label):
        cmd.append(emitted.memory('xram', 0x2203, [0x12]))
        timed(label + '_complete', fw.call('_raw_complete'))
        observe(label + '_idle', '_raw_state', [0])

    def raw(label, request, response=None, defer=False):
        # Supply the completed OUT buffer and IN completion event. Run the
        # linked RAW classifier, reply, endpoint staging and completion code.
        request += [0] * (32 - len(request))
        cmd.extend(fw.write('_raw_buffer', request) + fw.write('_raw_state', [2]))
        timed(label, fw.call('_ak820_usb_raw_task'))
        packet(label, 3, response if response else request[:2] + [0] + request[3:])
        observe(label + '_wait', '_raw_state', [5])
        if not defer:
            complete(label)

    def dma(label):
        cmd.extend(fw.dump_symbol(label, '_ak820_led_dma', 512))
        frames.append(label)

    def retry():
        packet('held', ep, press)
        packet('caps_held', 3, CAPS)
        cmd.append(emitted.memory('xram', 0x2200 + ep, [0x12]))
        timed('retry', fw.call('_protocol_post_task'))
        packet('released', ep, release)
        packet('caps_after_retry', 3, CAPS)
        observe('caps_still_waiting', '_raw_state', [5])
        complete('caps')

    def scan(label, down=False, publishing=False):
        rows = [0] * 16
        rows[1] = 8 if down else 0
        cmd.append(emitted.memory('sfr', 0xa6, [15]))
        observe(label + '_initial', '_ak820_scan_ready', [0])
        for i, bits in enumerate(rows):
            cmd.append(emitted.memory('sfr', 0xc0, [255 ^ bits]))
            timed(f'{label}_{i}', fw.call('_ak820_led_irq'))
            if publishing:
                dma(f'row_{i}')
                observe(f'state_{i}', '_ak820_direct_state', [4 if i < 15 else 5])
                if i == 7:
                    retry()
            if i == 14:
                observe(label + '_incomplete', '_ak820_scan_ready', [0])
        observe(label + '_rows', '_ak820_scan_rows', rows)
        observe(label + '_ready', '_ak820_scan_ready', [1])

    pins(0)
    cmd += fw.call('_encoder_init') + fw.call('_ak820_combo_reload') + fw.call('_ak820_key_override_reload')
    cmd += [emitted.memory('rom', 0xd700 + 0x640, defaults)]
    cmd += fw.write('_rgb_matrix_config', [5, 85, 255, 80, 96, 255, 0, 0])
    cmd += fw.clock(100) + (poll + house) * 12
    dma('old')
    cmd += fw.write('_rgb_matrix_config', [1 | (effect << 2), 0, 255, 130, 96, 255, 0, 0])
    cmd += fw.write('_phase', [0, 112])
    if upload:
        raw('begin', [7, 0x43, 1, 82, 17, 0, 0, 0, 0, 0])
        for first in range(0, 82, 8):
            count = min(8, 82 - first)
            raw(f'chunk_{first}', [7, 0x44, 17, 0, first, count] + [0, 255, 80] * count)
        raw('commit', [7, 0x45, 17, 0])
        observe('render', '_ak820_direct_state', [2])
    elif effect == 5:
        cmd += fw.write('_g_direct_mode_colors', [v for i in range(82) for v in (3 * i, 255, 130)])
    scan('first', down=key)
    for i, clock in enumerate((120, 124, 125, 126, 130, 131, 132, 133, 134, 135, 135)):
        cmd += fw.clock(clock)
        if i in (1, 2) and not key:
            pins(3 if i == 2 else (1 if action == 'cw' else 2))
        if i == 2:
            observe('before', 0x2200 + ep, [0x12])
            trigger = ['break 0x2700', f'break xram w 0x220{ep}'] + poll[:-1] + ['run 0x2600']
            timed('to_usb', trigger, writes=1)
            packet('down', ep, press)
            timed('return', ['run', 'delete'])
        else:
            timed(f'poll_{i}', poll)
        timed(f'house_{i}', house)
        observe(f'cursor_{i}', '_led_index', [min(8 * (i + 1), 82)])
        dma(f'frame_{i}')
        if i == 2:
            scan('second')
        if i == 5:
            packet('pending', ep, press)
            raw('caps', [8, 0x45], CAPS, defer=True)
            if not upload:
                retry()
    if upload:
        observe('queued', '_ak820_direct_state', [3])
        scan('publish', publishing=True)
    elif effect == 6:
        # A was scanned after its slot had already been rendered.
        cmd += fw.clock(152)
        for i in range(11):
            timed(f'reactive_{i}', poll + house, runs=2)
        dma('next')
    packet('final', ep, release)
    log, stack = fw.execute(name, cmd)
    for label, (address, expected) in checks.items():
        seen = fw.extract(log, label, address, len(expected))
        require(seen == expected, f'{name} {label} expected {expected}, got {seen}')
    times = {}
    for label, (runs, writes) in measures.items():
        start, stop = f'\n@@start_{label}\n', f'\n@@end_{label}\n'
        require(log.count(start) == log.count(stop) == 1, label)
        block = log.split(start)[1].split(stop)[0]
        ticks = [int(x) for x in re.findall(r'(?m)^Simulated (\d+) ticks ', block)]
        require(len(ticks) == runs and all(t and t % 12 == 0 for t in ticks)
                and block.count(f"Event `write' at xram[0x220{ep}]") == writes
                and block.count('Stop at 0x002700:') == runs - writes, 'Unexpected stop ' + label)
        times[label] = sum(ticks) // 12
    trace = {label: bytes(fw.extract(log, label, fw.address('_ak820_led_dma'), 512)) for label in frames}
    old = trace['old']
    for label, data in trace.items():
        for slot in range(128):
            start = slot * 4
            pixel = data[start:start + 4]
            if slot in slots:
                require(pixel[0] == (255 if any(pixel[1:]) else 0), f'{name} {label} {slot} {pixel}')
            else:
                require(pixel == old[start:start + 4], f'{name} unmapped slot {slot} changed')
    if upload:
        require(all(trace[f'frame_{i}'] == old for i in range(11)), 'Early publication')
        require(all(old[s*4:s*4+4] != bytes([255, 18, 0, 0]) for s in slots), 'Indistinguishable frames')
        expected = bytearray(old)
        for row in range(16):
            for slot in slots:
                if slot // 8 == row:
                    expected[slot * 4:slot * 4 + 4] = bytes([255, 18, 0, 0])
            require(trace[f'row_{row}'] == expected, f'Wrong publication row {row}')
    else:
        final = trace[frames[-1]]
        lit = {slot for slot in slots if final[slot * 4]}
        expected = set(slots) if effect != 6 else ({11} if key else set())
        require(lit == expected and final != old, f'{name} wrong lit slots {lit}')
    return times, trace, stack['tested_stack_bytes']


def verify(control, trial):
    base = check_control(control)
    report = load_json(trial / 'build-report.json')
    check_image(trial, report['identity'])
    require(base['resources']['code_bytes'] == 43451 and report['configuration'] == base['configuration']
            and report['optimizer'] == optimizer_sources()
            and report['baseline'] == base['identity'], 'Wrong trial or reference')
    proof = config.combine_runtime_safety(load_json(trial / 'runtime-stack.json'),
                                          load_json(trial / 'startup.json'), load_json(trial / 'irq/results.json'),
                                          report['identity'], report['resources']['internal_ram'],
                                          config.runtime_source_snapshot())
    require(proof['passed'] and proof == load_json(trial / 'safety.json'), 'Unverified trial')
    return [base['identity'], report['identity']]


def check_rgb(build, output, simulator, identity):
    # The RGB fixture reads "configuration-report.json" for the exact IHX
    # digest and Direct switch. Expose the experimental report only here.
    runner = QMK / 'tests/ak820_rgb/emitted.py'
    with tempfile.TemporaryDirectory() as temp:
        fixture = Path(temp)
        for name in ('dce', 'ajazz_ak820_vial.ihx', 'ajazz_ak820_vial.map', 'ajazz_ak820_vial.mem'):
            (fixture / name).symlink_to((build / name).resolve())
        (fixture / 'configuration-report.json').symlink_to((build / 'build-report.json').resolve())
        subprocess.run([sys.executable, '-I', runner, '--build-dir', fixture,
                        '--s51', simulator, '--output-dir', output], check=True, stdout=subprocess.DEVNULL)
    report = load_json(output / 'results.json')
    require(report['pass'] and report['linked_image_sha256'] == identity['ihx_sha256'],
            'Wrong RGB result')
    return dict(runner_sha256=sha(runner), results_sha256=sha(output / 'results.json'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('control', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    require(__debug__, 'Python assertions required')
    simulator = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    identities = verify(args.control, args.trial)
    firmware = []
    args.output.mkdir(parents=True)
    for side in ('control', 'trial'):
        directory = args.output / side
        directory.mkdir(parents=True)
        firmware.append(emitted.Firmware(getattr(args, side), simulator, directory))
    results = dict(format='ak820-rgb-usb-1', runner_sha256=sha(Path(__file__)), helper_sha256=sha(HELPER),
                   simulator_sha256=sha(simulator), identities=identities, hardware_validated=False,
                   physical_device_commands=0,
                   rgb=check_rgb(args.trial, args.output / 'rgb', simulator, identities[1]),
                   unit='C52 machine cycles', columns=['control', 'trial'], scenarios={},
                   faster=0, equal=0, slower=[], dma_pairs=0)
    for mode in MODES:
        for action in INPUTS:
            name = mode + '-' + action
            (left, first, peak1), (right, second, peak2) = [sample(fw, mode, action) for fw in firmware]
            require(first == second and left.keys() == right.keys(), name + ' differential mismatch')
            results['dma_pairs'] += len(first)
            for label, old in left.items():
                if right[label] > old:
                    results['slower'].append([name, label, old, right[label]])
                else:
                    results['equal' if right[label] == old else 'faster'] += 1
            results['scenarios'][name] = dict(dma_sha256=hashlib.sha256(b''.join(first.values())).hexdigest(),
                                               peak_bytes=[peak1, peak2],
                                               cycles={k: [v, right[k]] for k, v in left.items()})
    require(verify(args.control, args.trial) == identities, 'Changed input')
    results['passed'] = not results['slower']
    (args.output / 'rgb-usb.json').write_text(json.dumps(results, indent=2) + '\n')
    print({k: v for k, v in results.items() if k in ('faster', 'equal', 'slower', 'dma_pairs')})
    require(results['passed'], 'Regressed timings')


if __name__ == '__main__':
    main()
