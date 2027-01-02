#!/usr/bin/env python3
"""Offline generated persistent-default-layer regression against a linked C52 image."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import traceback

ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('iap_model', ROOT / 'tests/ak820_iap/run.py')
iap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iap)
mem = iap.emitted.memory
BASE = 0xd700
HEADER = [0xe6, 0xfe, 0, 1, 0x21, 0x94] + [0] * 31 + [4, 0x20, 8] + [0] * 24


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def event(f, row, down, ms, tick=False):
    f.console.command(f.fw.clock(ms) + ['fill xram 0x2201 0x2203 0x12'])
    f.write('_action_exec_PARM_1', [2, row, ms & 255, ms >> 8, 0 if tick else 1, int(down)])
    f.call('_action_exec')


def fixture(f, route, code, initial):
    header = HEADER.copy(); header[3] = initial
    f.console.command(mem('rom', BASE, header))
    f.call('_eeprom_driver_init')
    f.call('_default_layer_set', initial)
    f.call('_eeconfig_read_default_layer')  # prime the header-page cache
    assert f.read('sfr', 0x82, 1) == [initial]
    for row, key in ((1, 4), (2, 5), (3, code if route == 'physical' else 0x5700)):
        for layer in (0, 1):
            f.console.command(mem('rom', BASE + 64 + layer * 256 + (row * 8 + 2) * 2, [key >> 8, key & 255]))
    if route == 'combo':
        f.console.command(mem('rom', 0xdd58, struct.pack('<5H', 4, 5, 0, 0, code)))
        f.call('_ak820_combo_reload')
    elif route == 'dance':
        f.console.command(mem('rom', 0xddc4, struct.pack('<5H', code, code, code, code, 20)))
    assert f.read('rom', BASE, 64) == header and not f.operations
    return header


def check(f, route, layer, mode):
    mask = 1 << layer
    code = 0x52e0 + layer
    initial = 2 if layer == 0 else 1
    header = fixture(f, route, code, initial)
    if route == 'combo':
        event(f, 1, True, 100); event(f, 2, True, 101)
    elif route == 'dance':
        event(f, 3, True, 100)
        if mode not in ('cancel', 'hold'):
            event(f, 3, False, 101)
        elif mode == 'hold':
            event(f, 3, False, 121, tick=True)
        # Single-tap action is dispatched on timeout as a press/release pair.
    else:
        event(f, 3, True, 100)
    assert not f.operations and f.symbol('_default_layer_state', 1) == [initial], 'press changed default or wrote flash'
    assert f.read('rom', BASE, 64) == header
    if mode == 'cancel':
        if route == 'combo':
            event(f, 1, False, 110)
            assert not f.operations and f.symbol('_default_layer_state', 1) == [initial]
            f.call('_clear_keyboard')
            event(f, 2, False, 111)
        else:
            # Hold action resolves while key remains down; clearing must discard it.
            event(f, 3, False, 121, tick=True)
            assert not f.operations and f.symbol('_default_layer_state', 1) == [initial]
            f.call('_clear_keyboard')
            event(f, 3, False, 152)
        assert not f.operations and f.read('rom', BASE, 64) == header
        assert f.symbol('_default_layer_state', 1) == [initial]
        return {'cancelled_without_save': True}
    if mode == 'fault':
        f.fault_at = 1
    if route == 'combo':
        event(f, 1, False, 110)
        assert not f.operations and f.symbol('_default_layer_state', 1) == [initial], 'first release saved'
        event(f, 2, False, 111)
    elif route == 'dance':
        if mode == 'hold':
            event(f, 3, False, 130)
        else:
            event(f, 3, False, 122, tick=True)
    else:
        event(f, 3, False, 110)
    if mode == 'fault':
        assert len(f.operations) == 1 and not f.healthy(), 'fault did not stop at first write'
        assert f.symbol('_default_layer_state', 1) == [initial], 'fault published default'
        assert f.read('rom', BASE, 64) == header, 'fault altered original page'
        event(f, 3, False, 200, tick=True)
        assert len(f.operations) == 1, 'fault retried'
        return {'fault_no_publish_or_retry': True}
    expected = header.copy(); expected[3] = mask
    assert f.operations, 'release did not save'
    assert f.healthy() and f.symbol('_default_layer_state', 1) == [mask], 'default mask incorrect'
    assert f.read('rom', BASE, 64) == expected, 'header or adjacent bytes changed'
    count = len(f.operations)
    f.call('_eeconfig_read_default_layer')
    assert f.read('sfr', 0x82, 1) == [mask], 'cached page stale'
    f.call('_eeprom_driver_init')
    f.call('_default_layer_set', initial)
    f.call('_eeconfig_read_default_layer')
    saved = f.read('sfr', 0x82, 1)[0]
    assert saved == mask, 'reload mask incorrect'
    f.call('_default_layer_set', saved)
    assert f.symbol('_default_layer_state', 1) == [mask] and len(f.operations) == count
    return {'saved_mask': mask, 'page_and_neighbors_preserved': True,
            'cache_and_reinitialized_load': True, 'physical_reboot': False}


def run(build, sim, output, enabled):
    build, sim, output = map(Path, (build, sim, output))
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    image = build / 'ajazz_ak820_vial.ihx'; mapfile = build / 'ajazz_ak820_vial.map'
    report = dict(pass_=False, tests=[], image_sha256=sha(image), map_sha256=sha(mapfile),
                  s51_sha256=sha(sim), enabled=enabled,
                  limits='C52 CPU and modeled IAP; backend initialization/load models reboot; no physical device, real power loss or timing.')
    cases = [('physical', 1, 'save')]
    if enabled:
        cases += [(route, layer, 'save') for route in ('combo', 'dance') for layer in range(6)]
        cases += [('dance', layer, 'hold') for layer in range(6)]
        cases += [(route, 1, mode) for route in ('combo', 'dance') for mode in ('fault', 'cancel')]
    for route, layer, mode in cases:
        name = f'{route}-{layer}-{mode}'
        f = None
        try:
            f = iap.Fixture(build, sim, output, name, ie=0x80)
            detail = check(f, route, layer, mode)
            assert f.pending_post_status is None and f.read('sfr', 0xa8, 1) == [0x80]
            result = f.finish(detail); f = None
            result['pass'] = True
        except Exception as exc:
            if f is not None:
                operations = list(f.operations)
                f.close()
            else:
                operations = []
            result = dict(name=name, pass_=False, error=f'{type(exc).__name__}: {exc}',
                          traceback=traceback.format_exc(), operations=operations)
        result['pass'] = result.pop('pass_', result.get('pass', False))
        report['tests'].append(result)
        print(name, 'PASS' if result['pass'] else 'FAIL', result.get('error', ''), flush=True)
    report['pass'] = all(t['pass'] for t in report['tests'])
    del report['pass_']
    (output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('build', 'sim', 'output'):
        p.add_argument('--' + arg, required=True, type=Path)
    p.add_argument('--enabled', action='store_true')
    result = run(**vars(p.parse_args()))
    raise SystemExit(0 if result['pass'] else 1)
