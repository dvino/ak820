"""Compare matching SDCC mcs51-large groups after regress.sh, including slowdowns."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROW = re.compile(r'\(f:\s*(\d+), t:\s*(\d+), c:\s*(\d+), b:\s*(\d+), T:\s*(\d+)\)')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(directory, tools):
    rows = {}
    for path in sorted((directory / 'mcs51-large').glob('*.log')):
        fields = ROW.findall(path.read_text())
        if len(fields) != 1:
            raise ValueError(f'Expected one result in {path}')
        rows[path.stem] = list(map(int, fields[0]))
    totals = [sum(column) for column in zip(*rows.values())]
    if len(rows) != 2015 or totals[:3] != [0, 30222, 6369]:
        raise ValueError(f'Failed or incomplete regression in {directory}')
    summary = directory / 'mcs51-large.sum'
    expected = ("Summary for 'mcs51-large': %d failures, %d tests, %d test cases, "
                "%d bytes, %d ticks" % tuple(totals))
    if summary.read_text().strip() != expected:
        raise ValueError(f'Inconsistent totals in {summary}')
    return rows, dict(compiler_sha256=sha(tools / 'bin/sdcc'), s51_sha256=sha(tools / 'bin/s51'),
                      summary_sha256=sha(summary), totals=totals)


def compare(stock, patched):
    left, before = stock
    right, after = patched
    if before['s51_sha256'] != after['s51_sha256'] or before['compiler_sha256'] == after['compiler_sha256']:
        raise ValueError('Expected different compilers and a shared simulator')
    if left.keys() != right.keys() or any(left[k][:3] != right[k][:3] for k in left):
        raise ValueError('Different test coverage')
    rows = {k: left[k] + right[k][3:] for k in left}
    return dict(format='ak820-sdcc-groups-1', stock=before, patched=after,
                totals_columns=['failures', 'tests', 'cases', 'bytes', 'ticks'],
                group_columns=['failures', 'tests', 'cases', 'stock_bytes', 'stock_ticks',
                               'patched_bytes', 'patched_ticks'],
                faster=sum(row[6] < row[4] for row in rows.values()),
                same=sum(row[6] == row[4] for row in rows.values()),
                slower=[k for k, row in rows.items() if row[6] > row[4]], groups=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compilers', type=Path)
    parser.add_argument('--allocator', action='store_true')
    args = parser.parse_args()
    home = args.compilers.resolve()
    root = home / 'sdcc-4.6.0/support/regression'
    names = ('patched', 'allocator') if args.allocator else ('stock', 'patched')
    report = compare(*(read(root / ('results-' + name), home / name) for name in names))
    if args.allocator:
        report['format'] = 'ak820-allocator-groups-1'
        report['generator'] = report.pop('stock')
        report['allocator'] = report.pop('patched')
        report['group_columns'][3:] = ['generator_bytes', 'generator_ticks', 'allocator_bytes', 'allocator_ticks']
    print(json.dumps(report, indent=2))
