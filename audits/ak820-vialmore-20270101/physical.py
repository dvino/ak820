#!/usr/bin/env python3
"""Compare previously supported physical actions on two exact C52 images."""
import argparse
import json
from pathlib import Path
from extra import (config, emitted, ROOT, sha, verify, setup, activate, result,
                   overrides, packet)
from focus import CONTROL


def samples(fw):
    for code in [4, 0x104, 0x1f00, 0x7c5d, 0x7c73, 0x7c79, 0x7c7a,
                 *range(0x7c10, 0x7c13), *range(0x7c53, 0x7c58), *range(0x7c70, 0x7c73),
                 *range(0x7820, 0x782e), 0x01a5, 0x11a9, 0x17d1]:
        t = setup(fw, 'direct', code)
        t.commands += fw.write('_rgb_matrix_config', [13, 96, 96, 80, 96, 255, 0, 0])
        t.map((0, 5), 80)
        t.event((0, 5), 1, 70)
        t.event((0, 5), 0, 80)
        activate(t, 'direct', 1)
        activate(t, 'direct', 0, 115)
        t.check('up', packet())
        yield result(t)
    for code in [0x104, 0x1104, 0x0700, 0x1f00, *range(0xe0, 0xe8)]:
        t = overrides.setup(fw, f'ko-{code:04x}', replacement=code, required=0, suppressed=0)
        t.event((0, 0), 1, 100)
        t.event((0, 0), 0, 130)
        t.output('released', 0, [])
        yield result(t)


def run(generator, parent, image, output):
    builds = [parent, image]
    ids = [verify(generator, b)[1] for b in builds]
    assert ids[0]['ihx_sha256'] == CONTROL and __debug__
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    rows = [list(samples(emitted.Firmware(b, sim, output / n)))
            for b, n in zip(builds, ('control', 'trial'))]
    cycles = {}
    for a, b in zip(*rows, strict=True):
        assert a['passed'] and b['passed'] and a['name'] == b['name'], a['name']
        assert a['hid_send_trace'] == b['hid_send_trace']
        left, right = [row['event_clock_samples'][-2:] for row in (a, b)]
        for label, x, y in zip(('down', 'up'), left, right, strict=True):
            assert min(x, y) > 0 and not x % 12 and not y % 12
            cycles[a['name'] + '-' + label] = [x//12, y//12]
    assert ids == [verify(generator, b)[1] for b in builds]
    slower = {k:v for k,v in cycles.items() if v[1] > v[0]}
    report = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), hardware_validated=False,
                  cycles=cycles, unit='C52 machine cycles', slower=slower, passed=not slower)
    (output / 'physical.json').write_text(json.dumps(report, indent=2) + '\n')
    print(len(cycles), sum(a>b for a,b in cycles.values()), slower)
    assert report['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'image', 'output'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
