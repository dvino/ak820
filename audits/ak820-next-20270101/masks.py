#!/usr/bin/env python3
"""Compare all required/current modifier pairs on the linked 8051."""
import argparse
import hashlib
import json
from pathlib import Path
from focus import CONTROL, ROOT, verify, config, emitted, sha, require


def execute(fw):
    # A simulator trampoline enumerates R0 from 0 to 255 and records carry
    # after each call. Protect R0 even on the control C implementation.
    target = fw.address('_eligible')
    mods = fw.address('_current_mods')
    require(not any(0x2000 <= a <= 0x2700 for a in fw.code), 'Occupied trampoline')
    digest = hashlib.sha256()
    checked = 0
    for flags in (0, 8):
        for start in range(0, 256, 32):
            cmd = fw.initialize() + fw.write('_current_layer', [5])
            expected = []
            for mask in range(start, start + 32):
                index = mask % 8
                dest = 0x30 + mask - start
                cmd += [emitted.memory('rom', 0xde18 + 10 * index, [4, 0, 5, 0, 32, 0, mask, 0, 0, flags | 135])]
                stub = [0x78, 0, 0x90, mods >> 8, mods & 255, 0xe8, 0xf0, 0xc0, 0, 0x75, 0x82, index,
                        0x12, target >> 8, target & 255, 0xd0, 0, 0xe4, 0x33, 0x75, 0x83, dest, 0x88, 0x82,
                        0xf0, 0x08, 0xe8, 0x70, 0, 2, 0x27, 0]
                stub[-4] = (2 - (len(stub) - 3)) & 255
                cmd += [emitted.memory('rom', 0x2000, stub), 'run 0x2000 0x2700']
                for held in range(256):
                    pairs = [mask & (0x11 << n) for n in range(4)]
                    match = (not mask or bool(mask & held)) if flags else all(not pair or pair & held for pair in pairs)
                    expected.append(int(match))
            cmd += fw.dump('matches', 'xram', 0x3000, len(expected))
            log, _ = fw.execute(f'masks_{flags}_{start}', cmd)
            require(log.count('Stop at 0x002700:') >= 32, 'Interrupted calls')
            seen = fw.extract(log, 'matches', 0x3000, len(expected))
            require(seen == expected, f'Wrong modifier match {flags}/{start}')
            digest.update(bytes(seen))
            checked += len(seen)
    return dict(cases=checked, truth_table_sha256=digest.hexdigest())


def main(generator, parent, trial, output):
    builds = [parent, trial]
    ids = [verify(generator, b)[1] for b in builds]
    require(ids[0]['ihx_sha256'] == CONTROL and __debug__, 'Expected the reviewed control')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    pair = [emitted.Firmware(b, sim, output / n) for b, n in zip(builds, ('control', 'trial'))]
    old, new = [execute(fw) for fw in pair]
    require(old == new and new['cases'] == 131072, 'Changed truth table')
    require(ids == [verify(generator, b)[1] for b in builds], 'Changed images')
    result = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), hardware_validated=False,
                  per_image=new, layer=5, negative_mask=0, passed=True)
    (output / 'masks.json').write_text(json.dumps(result, indent=2) + '\n')
    print(new)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    main(**vars(parser.parse_args()))
