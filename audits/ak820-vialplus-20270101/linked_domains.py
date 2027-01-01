#!/usr/bin/env python3
"""Exhaust the two 16-bit action domains on the exact linked C52 images."""
import argparse
import hashlib
import json
from pathlib import Path
from focus import CONTROL, ROOT, verify, config, emitted, sha, require
from domains import release


def collect(fw, override):
    symbol = '_ak820_key_override_valid' if override else '_ak820_output_valid'
    target = fw.address(symbol)
    require(not any(0x2000 <= a <= 0x2700 for a in fw.code), 'Occupied trampoline')
    truth = bytearray()
    for start in range(0, 256, 32):
        commands = fw.initialize()
        for high in range(start, start+32):
            # One page per high byte. R0 counts low bytes. For Key Override,
            # pass DPTR to a zero row with just replacement set at offset 2.
            stub = [0x78, 0]
            if override:
                commands.append(emitted.memory('xram', 0x2800, [0, 0, 0, high] + [0]*6))
                stub += [0x90, 0x28, 2, 0xe8, 0xf0, 0x75, 0x82, 0]
            else:
                stub += [0x88, 0x82, 0x75, 0x83, high]
            # Save R0 across the call. RLC A captures the predicate in carry.
            stub += [0xc0, 0, 0x12, target >> 8, target & 255, 0xd0, 0, 0xe4, 0x33,
                     0x75, 0x83, 0x30 + high-start, 0x88, 0x82, 0xf0, 8, 0xe8, 0x70, 0, 2, 0x27, 0]
            stub[-4] = (2 - (len(stub) - 3)) & 255
            commands += [emitted.memory('rom', 0x2000, stub), 'run 0x2000 0x2700']
        commands += fw.dump('domain', 'xram', 0x3000, 8192)
        log, _ = fw.execute(f'domain_{int(override)}_{start}', commands)
        require(log.count('Stop at 0x002700:') >= 32, 'Interrupted calls')
        truth.extend(fw.extract(log, 'domain', 0x3000, 8192))
    require(len(truth) == 65536 and max(truth) == 1, 'Invalid predicate result')
    return truth


def main(generator, parent, trial, output):
    builds = [parent, trial]
    ids = [verify(generator, b)[1] for b in builds]
    require(ids[0]['ihx_sha256'] == CONTROL and __debug__, 'Expected the reviewed control')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    pair = [emitted.Firmware(b, sim, output / n) for b, n in zip(builds, ('control', 'trial'))]
    portable = Path(__file__).with_name('domains.json')
    reference = json.loads(portable.read_text())
    rows = {}
    for kind, name in enumerate(('combo_and_tap_dance', 'override_replacement')):
        before, after = [collect(fw, kind) for fw in pair]
        old = {i for i in range(65536) if (release.output_valid(i, False) if kind else release.generated_output_valid(i))}
        new = old | {int(v, 16) for v in reference[name]['added']}
        for data, expected in [(before, old), (after, new)]:
            observed = {i for i, bit in enumerate(data) if bit}
            require(observed == expected, f'{name} mismatch {sorted(observed ^ expected)[:16]}')
        rows[name] = dict(cases_per_image=len(before), accepted=[sum(before), sum(after)],
                          sha256=[hashlib.sha256(data).hexdigest() for data in (before, after)])
    require(ids == [verify(generator, b)[1] for b in builds], 'Changed images')
    result = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), hardware_validated=False,
                  reference_sha256=sha(portable), tests=rows, passed=True)
    (output / 'linked-domains.json').write_text(json.dumps(result, indent=2) + '\n')
    print(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    main(**vars(parser.parse_args()))
