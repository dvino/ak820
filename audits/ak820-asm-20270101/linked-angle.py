#!/usr/bin/env python3
"""Exhaust the two real linked pulse routines with identical phase and register inputs."""
from pathlib import Path
import argparse
import json
from angle import config, ROOT, emitted, sha, require, timing, verify


def run(generator, before, after, out):
    ids = [verify(generator, b)[1] for b in (before, after)]
    s51 = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    out.mkdir(parents=True)
    results = []
    for label, build in [('previous', before), ('compact', after)]:
        fw = emitted.Firmware(build, s51, out / label)
        require(not any(0x2000 <= a <= 0x2700 for a in fw.code), 'Scratch overlaps image')
        results.append(timing(fw, label, fw.address('_gui_pulse_angle'), []))
    a, b = results
    result = dict(format='ak820-linked-angle-1', runner_sha256=sha(Path(__file__)),
                  helper_sha256=sha(Path(__file__).with_name('angle.py')), simulator_sha256=sha(s51),
                  identities=ids, hardware_validated=False, physical_device_commands=0,
                  unit='C52 machine cycles including the same trampoline and observation stores',
                  previous=a, compact=b, phases=len(a), preserved='R0..R7',
                  faster=sum(y < x for x, y in zip(a, b, strict=True)))
    require(result['faster'] == 2000, 'Phase did not improve')
    (out / 'linked-angle.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result['faster'], min(a), max(a), min(b), max(b))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'previous', 'compact', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.generator.resolve(), args.previous.resolve(), args.compact.resolve(), args.output.resolve())
