#!/usr/bin/env python3
"""Compare linked override transitions and capture the ordered factory reset byte stream."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'audits/ak820-ralloc-20270101'))
from rgb_usb import config, emitted, require, sha, verify

CONTROL = '9fd8fb374ed5ba33bcc044d14e54ae9f036e1ada996bed57fce8ca0831103365'


def cycles(log, name):
    block = log.split('\n@@begin_' + name + '\n')[1].split('\n@@end_' + name + '\n')[0]
    ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', block)
    require(len(ticks) == 1 and int(ticks[0]) > 0 and not int(ticks[0]) % 12, name)
    return int(ticks[0]) // 12


def reset(fw):
    # Replace only the update hook in simulator ROM. Append each (DPL, DPH,
    # value) to scratch XRAM and restore all R registers, as the real hook does.
    # Include the magic invalidation. Stop on entry to the first encoder setter.
    end = fw.address('_dynamic_keymap_set_encoder')
    parm = fw.address('_eeprom_update_byte_PARM_2')
    hook = fw.address('_eeprom_update_byte')
    require(not any(0x2000 <= a <= 0x2700 for a in fw.code), 'Occupied trampoline')
    stub = [0xc0, 0, 0xc0, 1, 0xc0, 2, 0xc0, 3,
            0xa8, 0x82, 0xa9, 0x83, 0x90, parm >> 8, parm & 255, 0xe0, 0xfa,
            0x90, 0x2f, 0xfe, 0xe0, 0xfb, 0xa3, 0xe0, 0xf5, 0x83, 0x8b, 0x82,
            0xe8, 0xf0, 0xa3, 0xe9, 0xf0, 0xa3, 0xea, 0xf0, 0xa3,
            0xa8, 0x82, 0xa9, 0x83, 0x90, 0x2f, 0xfe, 0xe8, 0xf0, 0xa3, 0xe9, 0xf0,
            0xd0, 3, 0xd0, 2, 0xd0, 1, 0xd0, 0, 0x22]
    cmd = fw.initialize() + [emitted.memory('rom', hook, [2, 0x20, 0]),
                             emitted.memory('xram', 0x2ffe, [0, 0x30])]
    cmd += [emitted.memory('rom', 0x2000+i, stub[i:i+24]) for i in range(0, len(stub), 24)]
    cmd += [f'break {end:#x}', 'echo @@begin_reset'] + fw.call('_dynamic_keymap_reset') + ['echo @@end_reset']
    raw = emitted.factory_keymaps(fw.code, fw.symbols)
    values = [raw[i ^ 1] for i in range(512)] + [0, 1] * 512
    expected = [37, 0, 255]
    for address, value in enumerate(values, 0x40):
        expected.extend([address & 255, address >> 8, value])
    cmd += fw.dump('cursor', 'xram', 0x2ffe, 2) + fw.dump('writes', 'xram', 0x3000, len(expected))
    log, _ = fw.execute('reset', cmd)
    require(f'Stop at 0x{end:06x}:' in log, 'Encoder boundary not reached')
    cursor = fw.extract(log, 'cursor', 0x2ffe, 2)
    require(cursor[0] + cursor[1] * 256 == 0x3000 + len(expected), 'Unexpected update count')
    seen = fw.extract(log, 'writes', 0x3000, len(expected))
    require(seen == expected, 'Factory address or value changed')
    return cycles(log, 'reset'), hashlib.sha256(bytes(seen)).hexdigest()


def overrides(fw):
    text = (fw.build / 'dce/ak820_key_override.rst').read_text()
    # Combo uses some of the same static names.
    symbols = {name: int(addr, 16) for addr, name in re.findall(
        r'(?m)^ +([0-9A-F]{6}) +\d+ (_\w+):', text)}
    cmd, checks = fw.initialize(), {}
    for i in range(8):
        for label, src, old, new, layer, active, want, required, negative, options in [
            ('idle', 255, 0, 0, 0, 255, 255, 2, 0, 7),
            ('no_source_edge', 255, 0, 2, 0, 255, 255, 2, 0, 7),
            ('held', 11, 0, 0, 0, 255, 255, 2, 0, 7),
            ('held_active', 11, 2, 2, 0, i, i, 2, 0, 7),
            ('press', 11, 0, 2, 0, 255, i, 2, 0, 7),
            ('negative_release', 11, 6, 2, 0, 255, i, 2, 4, 7),
            ('wrong_layer', 11, 0, 2, 1, 255, 255, 2, 0, 7),
            ('no_layer_edge', 11, 2, 2, 0, 255, 255, 2, 0, 7),
            ('drop_layer', 11, 2, 2, 1, i, 255, 2, 0, 7),
            ('drop_hide', 11, 2, 0, 0, i, 255, 2, 0, 23),
            ('either_side', 11, 0, 32, 0, 255, i, 34, 0, 7),
            ('all_mods', 11, 0, 1, 0, 255, 255, 3, 0, 7),
            ('any_mod', 11, 0, 1, 0, 255, i, 3, 0, 15),
            ('no_match', 11, 0, 4, 0, 255, 255, 2, 0, 7)]:
            label += '_' + str(i)
            row = [4, 0, 5, 0, 1, 0, required, negative, 2, options | 128]
            cmd.append(emitted.memory('rom', 0xde18 + 10*i, row))
            for name, val in [('_active', active), ('_trigger', 4), ('_ak820_override_source', src),
                              ('_current_mods', old), ('_ak820_key_override_sync_PARM_2', layer)]:
                cmd.append(emitted.memory('xram', symbols[name], [val]))
            if '_previous_mods' in symbols:
                cmd.append(emitted.memory('xram', symbols['_previous_mods'], [old]))
            cmd.append(emitted.memory('xram', symbols['_triggers'], [4 if j == i else 0 for j in range(8)]))
            for bit, val in [('_enabled', 1), ('_hidden', 0), ('_blocked', 0)]:
                cmd.append(emitted.memory('bits', symbols[bit], [val]))
            cmd += ['echo @@begin_' + label] + fw.call('_ak820_key_override_sync', new) + ['echo @@end_' + label]
            cmd += fw.dump('state_' + label, 'xram', symbols['_active'], 1)
            checks[label] = want
    log, _ = fw.execute('overrides', cmd)
    for label, want in checks.items():
        seen = fw.extract(log, 'state_' + label, symbols['_active'], 1)
        require(seen == [want], f'{label} got {seen}, expected {want}')
    return {k: cycles(log, k) for k in checks}


def run(generator, parent, trial, output):
    builds = [parent, trial]
    ids = [verify(generator, b)[1] for b in builds]
    require(ids[0]['ihx_sha256'] == CONTROL and __debug__, 'Expected the reviewed control')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    fw = [emitted.Firmware(b, sim, output / n) for b, n in zip(builds, ('control', 'trial'))]
    (x, a), (y, b) = [reset(f) for f in fw]
    require(a == b, 'Different reset stream')
    left, right = [overrides(f) for f in fw]
    pairs = {k: [left[k], right[k]] for k in left}
    slow = [k for k, (p, q) in pairs.items() if q > p]
    require(ids == [verify(generator, b)[1] for b in builds], 'Changed image')
    result = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), hardware_validated=False,
                  unit='C52 machine cycles', reset=[x, y], reset_stream_sha256=a, ordered_updates=1537,
                  reset_scope='From dynamic_keymap_reset to first encoder setter with a logging EEPROM hook',
                  overrides=pairs, slower=slow, passed=not slow and y <= x)
    (output / 'focus.json').write_text(json.dumps(result, indent=2) + '\n')
    print([x, y], len(pairs), slow[:4], {k: v for k, v in pairs.items() if k.endswith('_7')})
    require(result['passed'], 'Slower path')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
