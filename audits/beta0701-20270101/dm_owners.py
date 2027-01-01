#!/usr/bin/env python3
"""Replay duplicate usages at the shared recording limit on the linked C52."""
import argparse
import json
from pathlib import Path

from extra import ROOT, config, emitted, module, sha, verify

dm = module('ak820_dynamic_macro/linked.py')


def cases(fw):
    for slot in (0, 1):
        for first in (0, 3):
            for complete in (False, True):
                name = f"dm-full-slot{slot + 1}-release{first}-finish{int(complete)}"
                t = dm.Trace(fw, name)
                t.map((0, 3), 4)
                t.ctl(0x7c53 + slot)
                for _ in range(254):
                    t.tap((0, 1))
                t.press((0, 0))
                t.memory("last entry open", "_dm_open", [1])
                t.press((0, 3))
                t.release((0, first))
                t.check("remaining owner", dm.packet(0, 4))
                t.memory("still open", "_dm_open", [1])
                if complete:
                    t.release((0, 3 - first))
                    t.memory("final release", "_dm_open", [0])
                t.ctl(0x7c55)
                lengths = [0, 0]
                lengths[slot] = 254 + int(complete)
                t.memory("retained", "_dm_lengths", lengths)
                last = lengths[slot] - 1
                offset = 2 * (254 - last if slot else last)
                t.check_memory("last tap", "_dm_taps", offset, [4 if complete else 5, 0])
                if not complete:
                    t.release((0, 3 - first))
                    t.memory("late release", "_dm_lengths", lengths)
                t.check("all up", dm.packet())
                yield t.result()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image, output = args.image.resolve(), args.output.resolve()
    identity = verify(image)
    sim = config.validate_tools(ROOT / "toolchains/sdcc-4.6.0") / "bin/s51"
    output.mkdir(parents=True)
    tests = list(cases(emitted.Firmware(image, sim, output)))
    report = dict(identity, hardware_validated=False, runner=sha(Path(__file__)), tests=tests,
                  passed=all(t["pass"] for t in tests))
    (output / "dm_owners.json").write_text(json.dumps(report, indent=2) + "\n")
    for test in tests:
        print(test['name'], test['pass'])
    raise SystemExit(not report['passed'])


if __name__ == "__main__":
    main()
