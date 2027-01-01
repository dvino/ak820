#!/usr/bin/env python3
"""Compare the released experiment's parent with the next linked image in C52."""
import argparse
import json
import sys
from focus import CONTROL, ROOT, Path, verify, config, emitted, sha, require

sys.path.insert(0, str(ROOT / 'audits/ak820-asm-20270101'))
import paths


def uploads(fw):
    # Every valid starting LED and count, both new data and exact retries.
    # Check clamping on either side of the brightness limit.
    base = fw.address('_ak820_direct_stage')
    for count in range(1, 9):
        for first in range(83-count):
            colors = [v for i in range(count) for v in [first+i, 190, (159, 160, 161, 255)[(first+i) % 4]]]
            clamped = [min(160, c) if i % 3 == 2 else c for i, c in enumerate(colors)]
            request = [7, 0x44, 17, 0, first, count] + colors
            for retry in (0, 1):
                setup = fw.write('_ak820_direct_state', [1]) + fw.write('_direct_id', [17, 0])
                setup += fw.write('_direct_coverage', [first + count * retry])
                setup += fw.write('_raw_buffer', request + [0] * (32 - len(request)))
                if not retry:
                    setup += [emitted.memory('xram', base + 3*first, [0xff] * len(colors))]
                checks = [('status', fw.address('_raw_buffer')+2, [0]), ('coverage', '_direct_coverage', [first+count]),
                          ('colors', base + 3*first, clamped), ('state', '_ak820_direct_state', [1])]
                yield f'c{count}_{first}_{retry}', setup, fw.call('_ak820_direct_request'), checks


def main(generator, parent, trial, output):
    builds = [parent, trial]
    ids = [verify(generator, b)[1] for b in builds]
    require(ids[0]['ihx_sha256'] == CONTROL and __debug__, 'Expected the reviewed control')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    pair = [emitted.Firmware(b, sim, output / n) for b, n in zip(builds, ('control', 'trial'))]
    result = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), hardware_validated=False,
                  fixture=sha(Path(paths.__file__)), unit='C52 machine cycles', tests={})
    for case in (uploads, paths.leader, paths.copies, paths.staging):
        before, after = [paths.run(fw, case.__name__, case(fw)) for fw in pair]
        require(before.keys() == after.keys(), 'Mismatched scenarios')
        pairs = {k: [v, after[k]] for k, v in before.items()}
        summary = dict(total=len(pairs), faster=sum(b < a for a, b in pairs.values()),
                       slower=[k for k, (a, b) in pairs.items() if b > a])
        print(case.__name__, summary, flush=True)
        result['tests'][case.__name__] = dict(summary, cycles=pairs)
    require(ids == [verify(generator, b)[1] for b in builds], 'Changed images')
    result['passed'] = all(not v['slower'] for v in result['tests'].values())
    (output / 'paths.json').write_text(json.dumps(result, indent=2) + '\n')
    require(result['passed'], 'Slower path')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    main(**vars(parser.parse_args()))
