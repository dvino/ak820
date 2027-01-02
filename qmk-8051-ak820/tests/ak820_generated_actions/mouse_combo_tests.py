#!/usr/bin/env python3
"""Linked C52 Combo mouse-input traces, simulator only."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('combo_emitted', ROOT / 'tests/ak820_combo/emitted.py')
combo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(combo)


def run(build, sim, output, enabled=True):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    fw = combo.linked.Firmware(build, sim, output, auto_shift=True)
    if max(fw.code) >= 0xd700:
        raise ValueError('Image overlaps fixture ROM')
    results = []
    def finish(t, trace):
        r = combo.finish(t, trace)
        r['pass'] = r.pop('pass_') and not r['extra_callback_trace']
        results.append(r)
    def fixture(name, code):
        t = combo.tapping.Trace(fw, name)
        t.capture_extra()
        t.commands += fw.write('_as_flags', [0])
        t.commands += [combo.linked.memory('rom', combo.BASE, combo.entry(b=code))] + fw.call('_ak820_combo_reload')
        t.map((0, 0), 4); t.map((0, 1), code); t.map((0, 2), 7)
        return t
    def clean(t, label, code, count=0):
        t.check_memory(label + '-refs', '_mouse_refs', code - 0xcd, [count])
        if count == 0:
            for symbol in ('_buttons', '_directions', '_acceleration'):
                t.check_memory(label + symbol, symbol, 0, [0])
    for code in range(0xcd, 0xe0):
        for first in (0, 1):
            t = fixture(f'match-{code:02x}-{first}', code)
            t.event((0, first), 1, 100); t.event((0, 1-first), 1, 101)
            t.check('matched', combo.report(False, 0, 6) if enabled else combo.report(False, 0, 4))
            if enabled: clean(t, 'suppressed', code)
            t.event((0, first), 0, 110)
            if enabled: t.check('held', combo.report(False, 0, 6))
            t.event((0, 1-first), 0, 111)
            t.check('released', combo.report()); clean(t, 'released', code)
            finish(t, [combo.report(False, 0, 6), combo.report()] if enabled else [combo.report(False, 0, 4), combo.report()])
        if enabled:
            for mismatch in (False, True):
                t = fixture(f'replay-{code:02x}-{int(mismatch)}', code)
                t.event((0, 1), 1, 100); clean(t, 'pending', code)
                if mismatch: t.event((0, 2), 1, 110)
                else: t.tick(140)
                clean(t, 'replayed', code, 1)
                t.event((0, 1), 0, 150)
                if mismatch: t.event((0, 2), 0, 151)
                clean(t, 'released', code)
                finish(t, [combo.report(False, 0, 7), combo.report()] if mismatch else [])
    digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    payload = {'pass': all(r['pass'] for r in results), 'enabled': enabled,
               'image_sha256': digest(fw.image), 'map_sha256': digest(build / 'ajazz_ak820_vial.map'),
               's51_sha256': digest(sim), 'scope': 'linked C52 simulator; no device, transport or interrupt timing', 'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for name in ('build', 'sim', 'output'): p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--enabled', action='store_true')
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
