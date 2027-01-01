"""Measure one allocator against the previous generator with the same Rust pass."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile

from check import QMK, check_control, require, sha
from measure import measure
from probe import allocator_check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler', type=Path)
    parser.add_argument('baseline', type=Path, help='patched/rust from measure.py')
    parser.add_argument('output', type=Path, help='new directory below qmk-8051-ak820/.build')
    args = parser.parse_args()
    tool = args.compiler.resolve()
    out = args.output.resolve()
    baseline = args.baseline.resolve()
    qmk = shutil.which('qmk')
    require(qmk and __debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Need qmk and Python assertions')
    require(out.is_relative_to(QMK / '.build') and out != QMK / '.build', 'Expected a QMK build path')
    control = check_control(baseline)
    require(tool.name == 'allocator' and control['resources']['code_bytes'] == 43451 and
            control['optimizer_input']['compiler_sha256'] != sha(tool / 'bin/sdcc'),
            'Expected the validated generator and a separate allocator build')
    # A previous trial produced a small image but miscompiled signed promotion.
    # Exercise the actual compiler even when the standalone probe was skipped.
    with tempfile.TemporaryDirectory() as tmp:
        verified = allocator_check(tool.parent, Path(tmp))
    out.mkdir(parents=True)
    measure(out, tool, qmk, baseline)
    require(verified['forward']['allocator']['compiler_sha256'] == sha(tool / 'bin/sdcc'),
            'Allocator compiler changed since the probes')


if __name__ == '__main__':
    main()
