#!/usr/bin/env python3
"""Characterize a repeated input with the first USB IN still outstanding."""
import argparse
import json
from pathlib import Path
import re

from rgb_usb import ROOT, config, emitted, require, sha, verify, HELPER


def observe(fw, ep, prolonged):
    name = f'ep{ep}-' + ('timeout' if prolonged else 'drain')
    if ep == 1:
        down, up = fw.call('_register_code', 4), fw.call('_unregister_code', 4)
        press, release = [0, 0, 4, 0, 0, 0, 0, 0], [0] * 8
    else:
        down, up = fw.call('_host_consumer_send', 0xe9), fw.call('_host_consumer_send', 0)
        press, release = [4, 0xe9, 0], [4, 0, 0]
    ctrl = 0x2200 + ep
    fifo = 0x1000 + 64 * ep
    ready = [emitted.memory('xram', ctrl, [0x12])]
    post = fw.call('_protocol_post_task')
    cmd = fw.initialize() + fw.clock(100)
    expected = {}

    def record(label, data):
        cmd.extend(fw.dump(label, 'xram', fifo, len(data)))
        cmd.extend(fw.dump(label + '_ctrl', 'xram', ctrl, 1))
        cmd.extend(fw.dump(label + '_len', 'xram', ctrl + 8, 1))
        expected[label] = data

    cmd += down
    record('first', press)
    cmd += up
    record('waiting', press)
    if not prolonged:
        cmd += ready + post
        record('intermediate', release)
    cmd += ['echo @@start'] + down + ['echo @@end']
    record('held', press if prolonged else release)
    cmd += ready + post
    record('second', press)
    cmd += ready + up
    record('last', release)
    log, _ = fw.execute(name, cmd)
    for label, data in expected.items():
        require(fw.extract(log, label, fifo, len(data)) == data
                and fw.extract(log, label + '_ctrl', ctrl, 1) == [0x10]
                and fw.extract(log, label + '_len', ctrl + 8, 1) == [len(data)], name + ' ' + label)
    require(log.count('\n@@start\n') == log.count('\n@@end\n') == 1, 'Missing timing boundary')
    segment = log.split('\n@@start\n')[1].split('\n@@end\n')[0]
    ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', segment)
    require(segment.count('Stop at 0x002700:') == 1 and len(ticks) == 1 and int(ticks[0]) > 0
            and int(ticks[0]) % 12 == 0, 'Incomplete second press')
    return expected, int(ticks[0]) // 12


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('control', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    identities = verify(args.control, args.trial)
    simulator = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    args.output.mkdir(parents=True)
    pair = [emitted.Firmware(getattr(args, side), simulator, args.output / side)
            for side in ('control', 'trial')]
    cases = {}
    for ep in (1, 2):
        for prolonged in (False, True):
            (old, before), (new, after) = [observe(fw, ep, prolonged) for fw in pair]
            require(old == new and after <= before, 'Changed USB sequence or increased latency')
            cases[f'ep{ep}-' + ('timeout' if prolonged else 'drain')] = dict(
                second_press_cycles=[before, after], fifo_snapshots=old,
                intermediate_release_submitted='intermediate' in old)
    result = dict(format='ak820-backlog-1', runner_sha256=sha(Path(__file__)), helper_sha256=sha(HELPER),
                  simulator_sha256=sha(simulator), identities=identities, hardware_validated=False,
                  physical_device_commands=0, columns=['control', 'trial'], unit='C52 machine cycles',
                  scope='Synthetic repeat via register_code or host_consumer_send and simulated IN completions.',
                  limitation='After timeout the second press replaces a pending release on both images.',
                  cases=cases)
    require(verify(args.control, args.trial) == identities, 'Changed images')
    (args.output / 'backlog.json').write_text(json.dumps(result, indent=2) + '\n')
    print({k: v['second_press_cycles'] for k, v in cases.items()})


if __name__ == '__main__':
    main()
