#!/usr/bin/env python3
"""Compare accepted and pending keyboard reports with a key-state model."""
import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def changes(held):
    """Cycle through all 256 modifier masks, rolling letters and numbers."""
    for code in range(4, 4 + held):
        yield code, True
    previous = 0
    for step in range(1, 257):
        value = step % 256
        mask = value ^ (value >> 1)
        diff = previous ^ mask
        assert diff.bit_count() == 1
        yield 0xdf + diff.bit_length(), bool(mask & diff)
        previous = mask
        yield 4 + (held + step - 1) % 36, True
        yield 4 + (step - 1) % 36, False
    for i in range(held):
        yield 4 + (256 + i) % 36, False


def decode(raw, ep):
    if ep == 1:
        assert raw[1] == 0
        data = [v for v in raw[2:] if v]
        assert len(data) == len(set(data))
        return raw[0], tuple(sorted(data))
    assert raw[0] == 6
    return raw[1], tuple(i for i in range(240) if raw[2 + i // 8] >> (i % 8) & 1)


def exercise(fw, setting, protocol, queued):
    ep = 2 if protocol and setting else 1
    count = 32 if ep == 2 else 8
    fifo = 0x1000 + ep * 64
    snapshot = fw.address('_input_snapshot') + (8 if ep == 2 else 0)
    latest = fw.address('_last_nkro_report' if ep == 2 else '_last_keyboard_report')
    pending = fw.address('_pending_reports')
    commands = fw.initialize() + fw.write('_keymap_config', [setting, 0]) + fw.write('_keyboard_protocol', [protocol])
    expected = []
    ready = [f'fill xram {0x2200 + ep:#x} {0x2200 + ep:#x} 0x12']
    finish = ready + fw.call('_protocol_post_task')

    def check(accepted, desired):
        commands.append(f'echo @@item-{len(expected)}')
        expected.append((accepted, desired))
        commands.extend(fw.dump('fifo', 'xram', fifo, count))
        commands.extend(fw.dump('snapshot', 'xram', snapshot, count))
        commands.extend(fw.dump('latest', 'xram', latest, count))
        commands.extend(fw.dump_symbol('pending', '_pending_reports', 1))
        commands.extend(fw.dump('response', 'xram', 0x2200 + ep, 1))
        commands.extend(fw.dump('length', 'xram', 0x2208 + ep, 1))
        commands.append('echo @@observed')

    modifiers = 0
    keys = set()
    seen = set()
    active = None
    depth = 0
    name = f'stream-{setting}-{protocol}-{int(queued)}'
    for i, (code, down) in enumerate(changes(27 if ep == 2 else 5)):
        if code >= 0xe0:
            modifiers ^= 1 << (code - 0xe0)
            seen.add(modifiers)
        elif down:
            assert code not in keys
            keys.add(code)
        else:
            keys.remove(code)
        point = modifiers, tuple(sorted(keys))
        if not queued or not i or i % 11 != 1:
            commands.extend(ready)
        commands.extend(fw.call('_register_code' if down else '_unregister_code', code))
        if queued and i % 11:
            # One slot behind the FIFO. Free the FIFO before the next change,
            # or drain the slot explicitly at the end of this run of 11.
            commands.extend(fw.call('_protocol_post_task'))
            check(active, point)
            depth += 1
        else:
            check(point, point)
        active = point
        if queued and i % 11 == 10:
            commands.extend(finish)
            check(point, point)
    if queued:
        commands.extend(finish if i % 11 not in (0, 10) else fw.call('_protocol_post_task'))
        check(active, active)
    assert active == (0, ()) and len(seen) == 256
    log, stack = fw.execute(name, commands)
    pieces = re.split(r'(?m)^@@item-(\d+)$', log)
    assert len(pieces) == 2 * len(expected) + 1
    for j, (old, new) in enumerate(expected):
        assert int(pieces[1 + 2 * j]) == j
        sample = pieces[2 + 2 * j]
        received = fw.extract(sample, 'fifo', fifo, count)
        assert decode(received, ep) == old, (name, j, 'fifo', old, received)
        assert fw.extract(sample, 'snapshot', snapshot, count) == received, (name, j, 'snapshot')
        desired = fw.extract(sample, 'latest', latest, count)
        assert decode(desired, ep) == new, (name, j, 'pending data', new, desired)
        assert fw.extract(sample, 'pending', pending, 1) == [ep if old != new else 0], (name, j, 'mask')
        assert fw.extract(sample, 'response', 0x2200 + ep, 1) == [0x10], (name, j, 'response')
        assert fw.extract(sample, 'length', 0x2208 + ep, 1) == [count], (name, j, 'length')
    return dict(name=name, endpoint=ep, protocol=protocol, nkro=bool(setting), deferred=queued,
                changes=i + 1, deferred_changes=depth, observed=len(expected),
                masks=len(seen), sampled_peak=stack['tested_stack_bytes'])


def stalled(fw, owner):
    """Stop host reads through a tap. Verify final releases on resumption."""
    ep = 1 if owner == 'keyboard' else 2
    mouse = owner == 'mouse'
    pending = 14 if mouse else ep
    fifo = 0x1000 + ep * 64
    ctrl = [1] + [0] * 7 if ep == 1 else [6, 1] + [0] * 30
    down = [2, 1, 0, 0, 0, 0] if mouse else ctrl
    releases = [[0] * 8] if ep == 1 else [[6] + [0] * 31]
    if mouse:
        releases += [[3, 0, 0], [4, 0, 0], [2, 0, 0, 0, 0, 0]]
    cmd = fw.initialize() + fw.write('_keymap_config', [0 if ep == 1 else 0x80, 0])
    cmd += fw.write('_keyboard_protocol', [1])
    if mouse:
        cmd += fw.call('_register_code', 0xd1)
    cmd += fw.call('_register_code', 0xe0)
    cmd += fw.dump('first', 'xram', fifo, len(down))
    cmd += fw.call('_register_code', 4) + fw.call('_unregister_code', 4)
    cmd += fw.call('_unregister_code', 0xe0)
    if mouse:
        for fn, usage in (('_host_system_send', 0x81), ('_host_consumer_send', 0xe9)):
            cmd += fw.call(fn, usage) + fw.call(fn, 0)
        cmd += fw.call('_unregister_code', 0xd1)
    cmd += fw.call('_protocol_post_task') + fw.dump('held', 'xram', fifo, len(down))
    cmd += fw.dump_symbol('blocked', '_pending_reports', 1)
    for i, payload in enumerate(releases):
        cmd += [f'fill xram {0x2200 + ep:#x} {0x2200 + ep:#x} 0x12']
        if mouse:
            cmd += fw.call('_mousekey_task')
        cmd += fw.call('_protocol_post_task')
        cmd += fw.dump(f'packet{i}', 'xram', fifo, len(payload))
        cmd += fw.dump(f'ack{i}', 'xram', 0x2200 + ep, 1)
        cmd += fw.dump(f'length{i}', 'xram', 0x2208 + ep, 1)
    cmd += fw.dump_symbol('done', '_pending_reports', 1)
    log, _ = fw.execute('stalled-' + owner, cmd)
    assert fw.extract(log, 'first', fifo, len(down)) == down
    assert fw.extract(log, 'held', fifo, len(down)) == down
    assert fw.extract(log, 'blocked', fw.address('_pending_reports'), 1) == [pending]
    for i, payload in enumerate(releases):
        assert fw.extract(log, f'packet{i}', fifo, len(payload)) == payload
        assert fw.extract(log, f'ack{i}', 0x2200 + ep, 1) == [0x10]
        assert fw.extract(log, f'length{i}', 0x2208 + ep, 1) == [len(payload)]
    assert fw.extract(log, 'done', fw.address('_pending_reports'), 1) == [0]
    return dict(first=owner, endpoint=ep, deferred_mask=pending, releases=releases)


def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('qmk', 'build', 's51', 'output'):
        parser.add_argument('--' + key, type=Path, required=True)
    args = parser.parse_args()
    helper = args.qmk / 'tests/ak820_emitted/run.py'
    spec = importlib.util.spec_from_file_location('emitted', helper)
    emitted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(emitted)
    args.output.mkdir(parents=True, exist_ok=False)
    fw = emitted.Firmware(args.build.resolve(), args.s51.resolve(), args.output.resolve())
    results = []
    for mode in ((0, 1), (0x80, 0), (0x80, 1)):
        for deferred in (False, True):
            item = exercise(fw, *mode, deferred)
            print(item, flush=True)
            results.append(item)
    stalls = [stalled(fw, owner) for owner in ('keyboard', 'nkro', 'mouse')]
    report = dict(stalls=stalls, format='ak820-c52-key-stream-1', ihx_sha256=digest(fw.image),
                  map_sha256=digest(args.build / 'ajazz_ak820_vial.map'),
                  runner_sha256=digest(Path(__file__)), helper_sha256=digest(helper),
                  simulator=args.s51.name, simulator_sha256=digest(args.s51), cases=results, physical_device_commands=0,
                  hardware_validated=False, scope='Synthetic register/unregister calls and IN completions, no matrix or physical timing.')
    (args.output / 'stream.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
