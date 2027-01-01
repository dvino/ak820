#!/usr/bin/env python3
"""Compare the second column of two reports using the same generator control."""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'ak820-next-20270101/final'


def load(path):
    return json.loads(path.read_bytes())


def compare(a, b):
    assert a.keys() == b.keys() and a
    assert all(a[k][0] == b[k][0] and min(a[k] + b[k]) > 0 for k in a)
    pairs = {k: [a[k][1], b[k][1]] for k in a}
    return dict(total=len(pairs), faster=sum(x > y for x, y in pairs.values()),
                equal=sum(x == y for x, y in pairs.values()), slower=[k for k, (x, y) in pairs.items() if y > x],
                cycles=pairs)


def run(tests, mixed, backlog, out):
    if not __debug__:
        raise RuntimeError('Assertions required')
    left, right = load(PARENT / 'tests.json'), load(tests)
    assert left['baseline'] == right['baseline'] and left['tests'].keys() == right['tests'].keys()
    assert left['simulator_sha256'] == right['simulator_sha256']
    ids = [r['identity'] for r in (left, right)]
    assert [i['ihx_sha256'] for i in ids] == [
        '9fd8fb374ed5ba33bcc044d14e54ae9f036e1ada996bed57fce8ca0831103365',
        'b783d63e1aa90b15598f4071be77895f7a3610fea2ce7768e575735118ed5c1d']
    assert all(r['passed'] and len(r['tests']) == 79 and not any(t['exit_code'] for t in r['tests'].values())
               for r in (left, right))
    result = dict(identities=ids, columns=['42705', '43658'], hardware_validated=False,
                  unit='C52 machine cycles', profile=compare(left['cycles'], right['cycles']),
                  runner=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    for name, file, key in [('mixed', mixed, 'scenarios'), ('backlog', backlog, 'cases')]:
        a, b = load(PARENT / file.name), load(file)
        for i, report in enumerate((a, b)):
            assert report['identities'] == [left['baseline'], ids[i]] and (name == 'backlog' or report['passed'])
            for field in ('simulator_sha256', 'runner_sha256', 'helper_sha256', 'unit'):
                assert a[field] == b[field]
        assert a[key].keys() == b[key].keys()
        if name == 'mixed':
            assert all(v['dma_sha256'] == b[key][k]['dma_sha256'] for k, v in a[key].items())
            assert a['dma_pairs'] == b['dma_pairs'] == 303
            result['dma_pairs'] = a['dma_pairs']
            def rows(r):
                return {k + '/' + sub: val for k, v in r[key].items() for sub, val in v['cycles'].items()}
        else:
            assert all(v['fifo_snapshots'] == b[key][k]['fifo_snapshots'] and
                       v['intermediate_release_submitted'] == b[key][k]['intermediate_release_submitted']
                       for k, v in a[key].items())
            def rows(r):
                return {k: v['second_press_cycles'] for k, v in r[key].items()}
        result[name] = compare(rows(a), rows(b))
    result['passed'] = all(not result[k]['slower'] and result[k]['total'] == count
                           for k, count in [('profile', 135), ('mixed', 1377), ('backlog', 4)])
    out.write_text(json.dumps(result, indent=2) + '\n')
    print({k: result[k]['faster'] for k in ('profile', 'mixed', 'backlog')})
    assert result['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('tests', 'mixed', 'backlog', 'out'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
