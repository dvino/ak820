#!/usr/bin/env python3
"""C52 linked Key Override QK_MODS prefix regressions, simulator only."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('existing_override_tests', Path(__file__).absolute().parent / 'override_tests.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
ko, linked = base.ko, base.tap.linked
CODES = list(range(0xa5, 0xc3)) + list(range(0xcd, 0xe0))
PREFIXES = list(range(1, 16)) + list(range(0x11, 0x20))


def run(build, sim, output, enabled=True):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    fw = linked.Firmware(build, sim, output)
    if max(fw.code) >= 0xd700:
        raise ValueError('Image overlaps fixture ROM')
    results = []

    def done(t, ordering_mod=None):
        r = t.run()
        if ordering_mod is not None:
            log = (output / (t.name + ".log")).read_text()
            before = log.split("@@EXTRA\n", 1)[0]
            count = before.splitlines().count("@@HID")
            prior = r["hid_send_trace"][count - 1] if count and "@@EXTRA\n" in log else []
            r["modifier_report_before_usage"] = prior
            r["pass_"] &= bool(prior) and prior[0] == ordering_mod
        r['pass'] = r.pop('pass_')
        results.append(r)

    def keyboard_probe(t):
        t.map((4, 0), 4)
        t.event((4, 0), 1, 2000)
        t.event((4, 0), 0, 2001)

    # Full matrix checks actual ABI validation, including deliberately invalid
    # high bytes. False means the old image rejects all prefixed replacements.
    for high in PREFIXES + [0x10, 0x20]:
        t = ko.Trace(fw, f'domain-{high:02x}')
        for code in CODES:
            data = ko.row(6, high * 256 + code, 2, 2, 0xa7)
            t.commands += [linked.memory('rom', 0xde18, data), linked.memory('xram', 0x2400, [0xa5] * 10)]
            t.commands += fw.write('_dynamic_keymap_get_key_override_PARM_2', [0, 0x24, 0])
            t.commands += fw.call('_dynamic_keymap_get_key_override', 0)
            expected = data if enabled and high in PREFIXES else [0] * 10
            ko.memory_check(t, f'row-{high:02x}-{code:02x}', 0x2400, expected)
        keyboard_probe(t)
        done(t)

    if enabled:
        # Single-bit and multi-bit left/right prefixes on every target usage.
        for high, mod in ((1, 1), (2, 2), (4, 4), (8, 8), (15, 15),
                          (0x11, 0x10), (0x12, 0x20), (0x14, 0x40),
                          (0x18, 0x80), (0x1f, 0xf0)):
            for code in CODES:
                t = ko.Trace(fw, f'usage-{high:02x}-{code:02x}')
                # Reuse the validated secondary-breakpoint parser for mouse
                # assertion entry; this only aliases the symbol in the fixture.
                extra_address = fw.symbols['_send_extra']
                if code >= 0xcd:
                    fw.symbols['_send_extra'] = fw.address('_mousekey_on')
                t.capture_extra()
                t.commands += [linked.memory('rom', 0xde18, ko.row(6, high * 256 + code, 2, 2, 0xa7))]
                t.commands += fw.call('_ak820_key_override_reload')
                t.map((0, 0), 6); t.map((0, 1), 0xe1); t.map((0, 2), code)
                symbol, offset = ('_usage_refs', code - 0xa5) if code < 0xcd else ('_mouse_refs', code - 0xcd)
                t.event((0, 1), 1, 90); t.event((0, 0), 1, 100)
                t.output('active-mods', mod, [])
                t.check_memory('active-usage', symbol, offset, [1])
                t.event((0, 2), 1, 110)
                t.check_memory('two-owners', symbol, offset, [2])
                t.event((0, 0), 0, 120)
                t.output('physical-survives', 2, [])
                t.check_memory('physical-usage', symbol, offset, [1])
                t.event((0, 2), 0, 130); t.event((0, 1), 0, 140)
                t.output('clean', 0, [])
                t.check_memory('released', symbol, offset, [0])
                keyboard_probe(t)
                try:
                    done(t, mod)
                finally:
                    fw.symbols['_send_extra'] = extra_address
        # Layer switch and a fresh trigger activation after release.
        for code in (0xa5, 0xa8, 0xcd, 0xd1, 0xd9):
            t = ko.Trace(fw, f'layer-and-repress-{code:02x}')
            data = ko.row(6, 0x01 * 256 + code, 2, 2, 0xa7); data[4] = 1
            t.commands += [linked.memory('rom', 0xde18, data)] + fw.call('_ak820_key_override_reload')
            t.map((0, 0), 6); t.map((0, 1), 0xe1)
            symbol, offset = ('_usage_refs', code - 0xa5) if code < 0xcd else ('_mouse_refs', code - 0xcd)
            t.event((0, 1), 1, 90); t.event((0, 0), 1, 100)
            t.output('active', 1, []); t.check_memory('active-usage', symbol, offset, [1])
            t.commands += fw.call('_layer_hold_on', 1) + fw.call('_send_keyboard_report')
            t.output('layer', 2, [6]); t.check_memory('layer-clean', symbol, offset, [0])
            t.commands += fw.call('_layer_hold_off', 1) + fw.call('_send_keyboard_report')
            t.event((0, 0), 0, 110); t.event((0, 0), 1, 120)
            t.output('repress', 1, []); t.check_memory('repress-usage', symbol, offset, [1])
            t.event((0, 0), 0, 130); t.event((0, 1), 0, 140)
            t.output('clean', 0, []); t.check_memory('clean-usage', symbol, offset, [0])
            keyboard_probe(t); done(t)

    payload = {'pass': all(r['pass'] for r in results), 'enabled': bool(enabled),
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 simulator with ROM fixtures; no device, durable storage or IRQ timing',
               'tests': results}
    (output / 'results.json').write_text(json.dumps(payload, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--enabled', action='store_true')
    a = p.parse_args()
    result = run(a.build, a.sim, a.output, a.enabled)
    print('PASS' if result['pass'] else 'FAIL', len(result['tests']), 'cases')
    raise SystemExit(0 if result['pass'] else 1)
