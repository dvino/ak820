#!/usr/bin/env python3
"""Repeat the pinned tail pass with a different, independently surveyed parent."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from survey import ROOT, sha, load_json, require
from roots import validate

HERE = Path(__file__).resolve().parent


def compact(generator, previous, build, output, *, final=False):
    # The pass only accepts the image named in its sibling asm.json.
    # Keep both versions of that input and the original pass reproducible.
    inventory = HERE / ('copy.json' if final else 'light.json')
    parent = load_json(inventory)
    require(load_json(previous / 'build-report.json')['identity']['ihx_sha256'] ==
            load_json(HERE / 'ledger.json')['identity']['ihx_sha256'], 'Unexpected previous main')
    require(load_json(build / 'build-report.json')['identity']['ihx_sha256'] ==
            parent['identity']['ihx_sha256'], 'Unexpected linker input')
    with tempfile.TemporaryDirectory(dir=ROOT / 'audits') as tmp:
        tmp = Path(tmp)
        for script in ('survey.py', 'tails.py'):
            shutil.copyfile(HERE / script, tmp / script)
        shutil.copyfile(inventory, tmp / 'asm.json')
        subprocess.run([sys.executable, '-B', tmp / 'tails.py', build, output], check=True)
    details = load_json(output / 'build-report.json')['tail_jumps']
    require(details['runner_sha256'] == sha(HERE / 'tails.py') and
            details['survey_sha256'] == sha(HERE / 'survey.py'), 'Changed tail pass')
    # This profile-specific trial may only be used with the reviewed CRT
    # members and the direct USB transport. Require the exact final image.
    result = validate(generator, previous, output, final=final)
    expected = load_json(HERE / 'roots.json')
    for key in ('sources', 'libraries', 'additional_removed', 'driver_references'):
        require(result[key] == expected[key], 'Changed compact assumptions in ' + key)
    print('Verified direct dispatch and CRT on', result['identities'][1]['ihx_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('generator', type=Path)
    parser.add_argument('previous', type=Path)
    parser.add_argument('assembly', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--final', action='store_true')
    args = parser.parse_args()
    compact(args.generator.resolve(), args.previous.resolve(), args.assembly.resolve(), args.output.resolve(), final=args.final)
