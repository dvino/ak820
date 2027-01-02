#!/usr/bin/env python3
"""Physical dispatch TO refresh regression on the linked C52 model."""
import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('tap_emitted', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tap)


def run(build, sim, output, enabled):
    build, sim, output = map(lambda x: Path(x).resolve(), (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    results = []
    listing = (build / 'dce/ak820_tapping.rst').read_text()
    def local_address(symbol):
        match = re.search(r'^\s*([0-9A-F]{6})\s+\d+\s+_' + symbol + r':\s*$', listing, re.M)
        if not match: raise ValueError('Missing local symbol ' + symbol)
        return int(match.group(1), 16)
    source_addr = local_address('os_layer_source')
    locked_bit = local_address('os_layer_locked')
    if locked_bit >= 128: raise ValueError('Unexpected lock bit allocation')
    lock_byte, lock_mask = 0x20 + locked_bit // 8, 1 << (locked_bit % 8)
    osl, a, b = (0, 3), (0, 0), (0, 1)
    callback = fw.address('_layer_state_set_kb')

    def event(t, pos, down, ms):
        t.commands += fw.clock(ms)
        t.event(pos, down, ms & 65535)

    for source in (('physical', 'combo', 'dance') if enabled else ('physical',)):
        for state in ('none', 'pending', 'held', 'locked'):
            name = source + '-' + state
            t = tap.Trace(fw, name)
            t.commands += [f'break {callback:#x}', 'commands 2 "echo @@LAYER; dump sfr 0x82 0x82 16; fill xram 0x2201 0x2203 0x12; run"']
            t.map(osl, 0x5281)
            t.map(a, 0x5202 if source == 'physical' else (4 if source == 'combo' else 0x5700))
            t.map(b, 5)
            if source == 'combo':
                t.commands += [tap.linked.memory('rom', 0xd700 + 0x658, [4, 0, 5, 0, 0, 0, 0, 0, 2, 0x52])]
                t.commands += fw.call('_ak820_combo_reload')
            if source == 'dance':
                t.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4, list(b'\x02\x52' * 4 + b'\xc8\x00'))]
            if state != 'none':
                count = 5 if state == 'locked' else 1
                for i in range(count):
                    event(t, osl, 1, 50 + i * 10)
                    if state != 'held':
                        event(t, osl, 0, 51 + i * 10)
            t.check('setup', layer=0 if state == 'none' else 2)
            t.commands += fw.dump_symbol('oneshot_setup', '_ak820_os_layer', 1) + fw.dump('osl_source', 'xram', source_addr, 1) + fw.dump('osl_lock', 'iram', lock_byte, 1)
            t.commands += ['echo @@TO-BEGIN']
            event(t, a, 1, 150)
            if source == 'combo':
                event(t, b, 1, 151)
                event(t, a, 0, 160); event(t, b, 0, 161)
            elif source == 'dance':
                event(t, a, 0, 151)
                t.commands += fw.clock(360); t.tick(360)
            else:
                event(t, a, 0, 151)
            t.commands += ['echo @@TO-END']
            t.check('final', layer=4)
            log, stack = fw.execute(name, t.commands)
            checks = [{'label': label, 'actual': fw.extract(log, label, fw.address(sym), len(expected)), 'expected': expected} for label, sym, expected in t.expected]
            setup = fw.extract(log, 'oneshot_setup', fw.address('_ak820_os_layer'), 1)[0]
            expected_setup = 0 if state == 'none' else 2
            owner = fw.extract(log, 'osl_source', source_addr, 1)[0]
            locked = bool(fw.extract(log, 'osl_lock', lock_byte, 1)[0] & lock_mask)
            state_ok = locked == (state == 'locked') and (owner != 255) == (state == 'held')
            start, end = log.split('\n@@TO-BEGIN\n', 1)[1].split('\n@@TO-END\n', 1)
            del end
            rows = re.findall(r'@@LAYER\n0x82\s+([0-9a-f]{2}) ', start)
            values = [int(x, 16) for x in rows]
            install = f'break {callback:#x}'
            binding = 'commands 2 "echo @@LAYER; dump sfr 0x82 0x82 16; fill xram 0x2201 0x2203 0x12; run"'
            if log.count(install + '\n') != 1 or f'Breakpoint 2 at 0x{callback:06x} (cond="")' not in log or log.count(binding + '\n') != 1:
                raise ValueError('Callback breakpoint was not installed')
            if start.count('@@LAYER\n') != len(values) or start.count(f'Simulation started, PC=0x{callback:06x}') != len(values):
                raise ValueError('Callback capture incomplete')
            requested = [c for c in t.commands if re.fullmatch(r'run 0x[0-9a-f]+ 0x[0-9a-f]+', c)]
            actual = re.findall(r'^run (0x[0-9a-f]+) (0x[0-9a-f]+)$', log, re.M)
            if requested != [f'run {a} {b}' for a, b in actual] or any(f'Stop at {int(b,16):#08x}: (104) Breakpoint' not in log for _, b in actual):
                raise ValueError('Execution windows did not complete')
            ok = all(c['actual'] == c['expected'] for c in checks) and setup == expected_setup and state_ok and values == [4]
            results.append(dict(name=name, pass_=ok, checks=checks, oneshot_setup=setup, expected_oneshot_setup=expected_setup, osl_source=owner, osl_locked=locked, state_ok=state_ok, callback_dpl=values, expected_callback_dpl=[4], **stack))
    for result in results:
        result['pass'] = result.pop('pass_')
    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled), 'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(), 'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(), 's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(), 'scope': 'Linked C52 action dispatcher, simulated ROM fixtures; no device, transport, storage durability or IRQ timing', 'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--enabled', action='store_true')
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print(json.dumps({'pass': result['pass'], 'tests': [{k: t[k] for k in ('name', 'pass', 'oneshot_setup', 'callback_dpl')} for t in result['tests']]}, indent=2))
    raise SystemExit(0 if result['pass'] else 1)
