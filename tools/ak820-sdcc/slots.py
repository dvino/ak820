"""Reconcile removed XDATA allocations with linked memory use after Rust optimization."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from check import check_control, check_image, load_json, require
from optimizer import xdata


def changes(control, trial):
    before = check_control(control)
    after = load_json(trial / 'build-report.json')
    check_image(trial, after['identity'])
    require(after['baseline'] == before['identity'] and after['configuration'] == before['configuration'],
            'Different control or profile')
    old, new = (xdata(folder / 'dce') for folder in (control, trial))
    require(new.keys() <= old.keys(), 'Unexpected new XDATA labels')
    removed = []
    for module, label in sorted(old.keys() - new.keys()):
        text = (control / 'dce' / module).read_text()
        match = re.findall(r'^' + re.escape(label) + r'::?\n[ \t]+\.ds[ \t]+([12])$', text, re.M)
        require(len(match) == 1, 'Expected one byte or word allocation for ' + label)
        removed.append(dict(module=module, symbol=label, address=old[module, label], size=int(match[0])))
    x, y = (r['resources']['xram'] for r in (before, after))
    saved = sum(item['size'] for item in removed)
    require(saved == x['bytes'] - y['bytes'] and x['capacity'] == y['capacity'],
            'Removed slots do not explain the change in XRAM')
    return dict(control=before['identity'], trial=after['identity'], saved_bytes=saved,
                counts=Counter(item['size'] for item in removed), removed=removed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('control', type=Path)
    parser.add_argument('trial', type=Path)
    args = parser.parse_args()
    print(json.dumps(changes(args.control.resolve(), args.trial.resolve()), indent=2))
