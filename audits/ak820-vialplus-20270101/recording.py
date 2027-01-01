#!/usr/bin/env python3
"""Compare recording and replay at the original 16-tap boundary on linked C52 images."""
import argparse
import json
from pathlib import Path
from features import dm, emitted, config, ROOT, verify, sha, packet
from focus import CONTROL


def recording(fw, slot, held):
    t = dm.Trace(fw, f'capture-{slot}-{held}')
    t.ctl(0x7c53 + slot)
    if held:
        t.press((0, 0))
    for _ in range(16 - int(bool(held))):
        t.tap((0, 1))
    if held == 1:
        t.release((0, 0))
    t.ctl(0x7c55)
    if held == 2:
        t.release((0, 0))
    length = 16 if held != 2 else 15
    t.memory('length', '_dm_lengths', [0, length] if slot else [length, 0])
    t.ctl(0x7c56 + slot)
    for i in range(length):
        t.step()
        t.check(f'down{i}', packet(0, 4 if held == 1 and not i else 5))
        t.step()
        t.check(f'up{i}', packet())
    t.step()
    t.memory('idle', '_dm_play', [0])
    r = t.run()
    assert r['pass_'] and len(r['event_clock_samples']) == t.event_index
    return r['hid_send_trace'], [v // 12 for v in r['event_clock_samples']]


def run(generator, parent, trial, output):
    builds = [parent, trial]
    ids = [verify(generator, b)[1] for b in builds]
    assert ids[0]['ihx_sha256'] == CONTROL and __debug__
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    pair = [emitted.Firmware(b, sim, output / n) for b, n in zip(builds, ('control', 'trial'))]
    rows = {}
    for slot in (0, 1):
        for held in (0, 1, 2):
            (events, a), (after, b) = [recording(fw, slot, held) for fw in pair]
            assert events == after
            diffs = [y-x for x, y in zip(a, b, strict=True)]
            key = f'slot{slot+1}-' + ['sequential', 'rolling', 'unfinished'][held]
            rows[key] = dict(total=[sum(a), sum(b)], peak=[max(a), max(b)], max_delta=max(diffs),
                             slower=sum(d > 0 for d in diffs), cycles=list(zip(a, b)), reports=events)
            print(key, rows[key]['total'], rows[key]['peak'], max(diffs), rows[key]['slower'])
    assert ids == [verify(generator, b)[1] for b in builds]
    result = dict(identities=ids, simulator=sha(sim), hardware_validated=False,
                  runner=sha(Path(__file__)), tests=rows, passed=all(not r['slower'] for r in rows.values()),
                  unit='C52 machine cycles')
    (output / 'recording.json').write_text(json.dumps(result, indent=2) + '\n')
    assert result['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
