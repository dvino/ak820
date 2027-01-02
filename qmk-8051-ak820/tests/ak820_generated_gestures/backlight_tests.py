#!/usr/bin/env python3
"""Offline linked C52 backlight and RGB action regressions; no device access."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('physical_model', ROOT / 'tests/ak820_classic_input/run.py')
physical_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical_model)
tap = physical_model.emitted
physical_model.VALID = {tuple(k['matrix']) for k in json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())['layouts']['LAYOUT']['layout']}

# Pinned AK820 effect order: solid, breathing, cycle all, cycle left/right,
# Vial direct, reactive simple. The image under test must use this profile.
LAST_MODE = 6

def changed(cfg, code, shift=False):
    cfg = list(cfg)
    if code == 0x7800: cfg[0] |= 1
    elif code == 0x7801: cfg[0] &= ~1
    elif code in (0x7802, 0x7820): cfg[0] ^= 1
    elif code == 0x7803: cfg[3] = max(0, cfg[3] - 16)
    elif code == 0x7804: cfg[3] = min(160, cfg[3] + 16)
    elif code in (0x7805, 0x7806):
        mode = cfg[0] >> 2
        mode = (1 if mode == LAST_MODE else mode + 1) if code == 0x7805 else (1 if mode == 2 else 2)
        cfg[0] = (cfg[0] & 3) | mode << 2
    elif 0x7821 <= code <= 0x782a:
        action = (code - 0x7821) ^ int(shift)
        if action < 2:
            mode = cfg[0] >> 2
            mode = (LAST_MODE if mode == 1 else mode - 1) if action else (1 if mode == LAST_MODE else mode + 1)
            cfg[0] = (cfg[0] & 3) | mode << 2
        else:
            i = action // 2
            delta = (8 if action < 4 else 16) * (-1 if action & 1 else 1)
            cfg[i] = (cfg[i] + delta) % 256 if i == 1 else max(0, min(160 if i == 3 else 255, cfg[i] + delta))
    elif 0x782b <= code <= 0x782d:
        cfg[0] = (cfg[0] & 3) | (code - 0x782a) << 2 if code != 0x782d else (cfg[0] & 3) | 4 << 2
    return cfg

def breathing_cases():
    return [(0x7806, on, mode, 80) for on in (0, 1) for mode in (1, 2, 4)]

def run(build, sim, output, enabled=True):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()): raise ValueError('Choose an empty output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code): raise ValueError('Image overlaps simulator fixture')
    a, b, dance, direct, shift_key = sorted(physical_model.VALID)[:5]
    results = []
    def fixture(name, code):
        t = physical_model.Physical(fw, name)
        for pos, value in ((a, 4), (b, 5), (dance, 0x5700), (direct, code), (shift_key, 0xe1)): t.map(pos, value)
        rows = bytearray(80); rows[:10] = bytes((4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8))
        t.commands += [tap.linked.memory('rom', 0xdd58, rows)] + fw.call('_ak820_combo_reload')
        t.commands += [tap.linked.memory('rom', 0xddc4, b''.join(x.to_bytes(2, 'little') for x in (code, code, code, code, 20)))]
        return t
    def event(t, pos, down, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.event(pos, down, ms)
    def tick(t, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.tick(ms)
    def edge(t, route, down, ms, code):
        if route == 'matrix': event(t, direct, down, ms)
        elif route == 'combo':
            if down: event(t, a, 1, ms-1); event(t, b, 1, ms)
            else: event(t, a, 0, ms-1); event(t, b, 0, ms)
        elif route == 'dance':
            if down: event(t, dance, 1, ms-21); tick(t, ms)
            else: event(t, dance, 0, ms)
        else:
            row = int(route)
            if down: t.encoder(row, code)
            event(t, (row, 0), down, ms)
    def check(t, label, cfg, shifted):
        t.check_memory(label, '_rgb_matrix_config', 0, cfg)
        t.check(label, tap.packet(2 if shifted else 0))
    def case(route, code, on, mode, value, shifted):
        name = f'{route}-{code:04x}-on{on}-mode{mode}-v{value}-shift{int(shifted)}'
        t = fixture(name, code)
        cfg = [on | mode << 2, 73, 125, value, 96, 255, 0, 0]
        if shifted: event(t, shift_key, 1, 30)
        t.commands += fw.write('_rgb_matrix_config', cfg)
        check(t, 'before', cfg, shifted)
        edge(t, route, True, 100, code)
        press = changed(cfg, code, shifted) if code < 0x7820 else cfg
        check(t, 'press', press, shifted)
        edge(t, route, False, 120, code)
        release = press if code < 0x7820 else changed(cfg, code, shifted)
        check(t, 'release', release, shifted)
        if shifted: event(t, shift_key, 0, 130)
        result = t.run()
        expected = [tap.packet(2), tap.packet()] if shifted else []
        result['expected_hid_send_trace'] = expected
        result['pass_'] &= result['hid_send_trace'] == expected
        result['pass'] = result.pop('pass_'); results.append(result)
    routes = ('matrix', '253', '252', 'combo', 'dance') if enabled else ('matrix', '253', '252')
    cases = [(code, on, 3, 80) for code in (0x7800, 0x7801, 0x7802) for on in (0, 1)]
    cases += [(code, 1, 3, value) for code in (0x7803, 0x7804) for value in (0, 8, 80, 152, 160)]
    cases += [(0x7805, 1, mode, 80) for mode in (1, LAST_MODE)]
    cases += breathing_cases()
    # Existing RGB controls, both shifted and unshifted, retain release semantics.
    cases += [(code, 1, 3, 80) for code in range(0x7820, 0x782e)]
    for route in routes:
        for code, on, mode, value in cases:
            for shifted in (False, True): case(route, code, on, mode, value, shifted)
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled), 'breathing': True,
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Offline linked C52 dispatcher with simulator ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence', 'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', type=Path, required=True); p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True); p.add_argument('--enabled', action='store_true')
    args = p.parse_args(); result = run(args.build, args.sim, args.output, args.enabled)
    print(json.dumps({'pass': result['pass'], 'cases': len(result['tests']), 'failed': [r['name'] for r in result['tests'] if not r['pass']]}))
    raise SystemExit(not result['pass'])
