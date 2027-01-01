#!/usr/bin/env python3
"""Check all nonempty modifier prefixes through both gesture engines after replay."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'more-tests'))
from extra import (ROOT, CONSUMER, capture, activate, config, emitted, packet,
                   result, setup, sha, verify)

LOW = [*range(165, 195), *range(205, 224)]
MASKS = {**{i: i for i in range(1, 16)}, **{16+i: 16*i for i in range(1, 16)}}


def mouse(low):
    for start, end, symbol, base in [(205, 208, '_directions', 1), (209, 216, '_buttons', 1),
                                     (217, 220, '_directions', 16), (221, 223, '_acceleration', 1)]:
        if start <= low <= end:
            return symbol, base << (low-start)
    raise ValueError(low)


def exercise(fw, route, prefix, low):
    t = setup(fw, route, 256*prefix + low)
    capture(t)
    extra = []
    order = ['@@HID']
    if low < 205:
        report = 3 if low < 168 else 4
        usage = low-165+129 if low < 168 else CONSUMER[low-168]
        extra = [[report, usage % 256, usage // 256], [report, 0, 0]]
        order.append('@@EXTRA')
    activate(t, route, 1)
    held = packet(MASKS[prefix])
    t.check('held', held)
    if low >= 205:
        symbol, bit = mouse(low)
        t.check_memory('mouse-held', symbol, 0, [bit])
    activate(t, route, 0, 330)
    t.check('up', packet())
    if low >= 205:
        t.check_memory('mouse-up', symbol, 0, [0])
    row = result(t, [held, packet()], extra)
    log = (fw.output / (row['name']+'.log')).read_text()
    callbacks = [line for line in log.splitlines() if line in ('@@HID', '@@EXTRA')]
    assert row['passed'] and callbacks == order + order[::-1], (row['name'], row['checks'], callbacks)
    return [256*prefix + low, row['peak_sp'], row['hid_send_trace'], row['extra_callback_trace'], row['checks']]


def run(generator, image, output, jobs):
    assert __debug__ and 1 <= jobs <= 16
    identity = verify(generator, image)[1]
    assert identity['ihx_sha256'] == '6c6a173aeb64a9dd7126a7e81b1100a8578ece11a637bc7eabe01e51a34636a0'
    sim = config.validate_tools(ROOT/'toolchains/sdcc-4.6.0')/'bin/s51'
    output.mkdir(parents=True)
    reference = json.loads((HERE/'domains.json').read_text())
    old = json.loads((HERE.parent/'more-tests/prior.json').read_text())
    key = 'combo_and_tap_dance'
    added = {int(v, 16) for v in set(reference[key]['added'])-set(old[key]['added'])}
    codes = {256*p + k for p in MASKS for k in LOW}
    assert len(codes) == 1470 and codes == {v for v in added if v < 0x2000}

    def batch(item):
        route, prefix = item
        name = f'{route}-{prefix:02x}'
        fw = emitted.Firmware(image, sim, output/name)
        rows = [exercise(fw, route, prefix, low) for low in LOW]
        assert len(rows) == 49 and {r[0] for r in rows} == {v for v in codes if v//256 == prefix}
        data = json.dumps(rows, separators=(',', ':')).encode()
        (output/name/'observed.json').write_bytes(data)
        return name, dict(actions=len(rows), peak_sp=max(r[1] for r in rows),
                          sha256=hashlib.sha256(data).hexdigest())

    with ThreadPoolExecutor(jobs) as pool:
        batches = dict(pool.map(batch, [(r, p) for r in ('combo', 'hold') for p in MASKS]))
    total = sum(v['actions'] for v in batches.values())
    assert total == 2940 and identity == verify(generator, image)[1]
    report = dict(identity=identity, runner=sha(Path(__file__)), simulator=sha(sim), hardware_validated=False,
                  batches=batches, count=total, prefixes=MASKS, low_bytes=LOW, passed=True)
    (output/'sweep.json').write_text(json.dumps(report, indent=2)+'\n')
    print(total, 'modifier and usage combinations verified across both engines')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator','image','output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--jobs', type=int, default=5)
    run(**vars(parser.parse_args()))
