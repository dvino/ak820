#!/usr/bin/env python3
"""Measure selected foreground paths and an LED scan in an offline C52 model.

Use the ak820_emitted helper matching each source tree. Simulated MMIO supplies
the matrix and endpoint responses. No physical input, USB or storage access.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def measure(qmk, build, simulator, output, as_off=False):
    helper = qmk / 'tests/ak820_emitted/run.py'
    spec = importlib.util.spec_from_file_location('emitted', helper)
    emitted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(emitted)
    fw = emitted.Firmware(build, simulator, output)
    report = json.loads((build / 'build-report.json').read_bytes())
    require(report['configuration']['profile'] == 'main' and fw.has_auto_shift, 'Expected main with Auto Shift')
    require(fw.compiled_feature('vialrgb-direct'), 'Expected all six RGB modes')

    def check(log, label, address, data):
        if isinstance(address, str):
            address = fw.address(address)
        observed = fw.extract(log, label, address, len(data))
        require(observed == data, f'{label} expected {data}, observed {observed}')

    def cycles(log, label, runs, writes=0, endpoint=1):
        chunks = log.split('\n@@start_' + label + '\n')
        require(len(chunks) == 2, 'Missing or repeated sample ' + label)
        parts = chunks[1].split('\n@@end_' + label + '\n')
        require(len(parts) == 2, 'Missing or repeated end ' + label)
        text = parts[0]
        ticks = [int(x) for x in re.findall(r'(?m)^Simulated (\d+) ticks ', text)]
        require(len(ticks) == runs and all(t and t % 12 == 0 for t in ticks), 'Bad C52 counts ' + label)
        require(text.count(f"Event `write' at xram[0x220{endpoint}]") == writes and
                text.count('Stop at 0x002700:') == runs - writes, 'Unexpected stop ' + label)
        return [t // 12 for t in ticks]

    ready = ['fill xram 0x2201 0x2203 0x12']
    poll = fw.call('_protocol_task')
    housekeeping = fw.call('_housekeeping_task')
    loop = poll + housekeeping

    def begin(name):
        return ['echo @@start_' + name]

    def end(name):
        return ['echo @@end_' + name]

    def pins(state):
        return [emitted.memory('sfr', 0xf1, [0xc3 | ((state & 1) << 5) | ((state & 2) << 3)])]

    def lighting(mode):
        return fw.write('_rgb_matrix_config', [1 | (mode << 2), 0, 255, 80, 96, 255, 0, 0])

    # Beta.5 needs an explicit AS_OFF. For a build that starts disabled,
    # repeat the measurements with the same AS_OFF history as a control.
    startup = fw.initialize()
    if as_off:
        address = 0xc740 + 2 * (15 * 8 + 7)
        startup += [emitted.memory('rom', address, [0x7c, 0x14])]
        for pressed in (1, 0):
            startup += fw.write('_action_exec_PARM_1', [7, 15, 0, 0, 1, pressed])
            startup += fw.call('_action_exec')
        original = emitted.factory_keymaps(fw.code, fw.symbols)[254:256][::-1]
        startup += [emitted.memory('rom', address, original)]
        startup += fw.dump_symbol('as_off_control', '_as_flags', 1)
    init = (startup + pins(0) + fw.call('_encoder_init') +
            fw.call('_ak820_combo_reload') + fw.call('_ak820_key_override_reload') +
            lighting(1) + fw.clock(100) + loop * 12)
    trigger = ['break 0x2700', 'break xram w 0x2201'] + poll[:-1] + ['run 0x2600']
    finish = ['run', 'delete'] + housekeeping
    require(poll[-1] == 'run 0x2600 0x2700', 'Unexpected call fixture')
    empty = [0] * 8
    key_a = [0, 0, 4, 0, 0, 0, 0, 0]
    keys = {}
    auto_shift = set()
    for position, row, col in [('first', 0, 0), ('factory_a', 1, 3), ('last', 15, 5)]:
        cmd = list(init)
        if position != 'factory_a':
            cmd += [emitted.memory('rom', 0xc740 + (row * 8 + col) * 2, [0, 4])]
        for edge, start, level in [('down', 101, 1 << col), ('up', 107, 0)]:
            rows = [0] * 16
            rows[row] = level
            cmd += ready + fw.write('_ak820_scan_rows', rows) + fw.write('_ak820_scan_ready', [1])
            cmd += fw.clock(start) + loop + fw.clock(start + 4) + loop
            cmd += fw.dump(edge + '_before', 'xram', 0x2201, 1)
            cmd += fw.clock(start + 5) + begin(edge) + trigger + finish + end(edge)
            cmd += fw.dump(edge + '_fifo', 'xram', 0x1040, 8)
            cmd += fw.dump(edge + '_after', 'xram', 0x2201, 1)
        log, stack = fw.execute('key-' + position, cmd)
        if as_off:
            check(log, 'as_off_control', '_as_flags', [0])
        auto_shift.add(stack['fixture_auto_shift'])
        keys[position] = {}
        for edge, expected in [('down', key_a), ('up', empty)]:
            check(log, edge + '_before', 0x2201, [0x12])
            check(log, edge + '_after', 0x2201, [0x10])
            check(log, edge + '_fifo', 0x1040, expected)
            sample = cycles(log, edge, 3, 1)
            keys[position][edge] = dict(to_ep1=sample[0], full_loop=sum(sample))

    encoder = {}
    # Start at Gray state 0, then apply 01 or 10, ending at 11. Map
    # clockwise to A and counterclockwise to B in the simulated keymap.
    for name, state, pulses, key in [('cw', 1, 255, 4), ('ccw', 2, 1, 5)]:
        cmd = init + [emitted.memory('rom', 0xcd40, [0, 4, 0, 5])] + pins(state) + fw.clock(101)
        cmd += begin('first') + loop + end('first') + fw.dump_symbol('pulses', '_encoder_pulses', 1)
        cmd += pins(3) + fw.clock(102) + begin('turn') + trigger
        cmd += fw.dump('on', 'xram', 0x1040, 8) + ready + ['run']
        cmd += fw.dump('off', 'xram', 0x1040, 8) + ['echo @@released'] + finish + end('turn')
        log, _ = fw.execute('encoder-' + name, cmd)
        check(log, 'pulses', '_encoder_pulses', [pulses])
        check(log, 'on', 0x1040, [0, 0, key, 0, 0, 0, 0, 0])
        check(log, 'off', 0x1040, empty)
        step = cycles(log, 'turn', 4, 2)
        encoder[name] = dict(first_transition=sum(cycles(log, 'first', 2)),
                             second_to_ep1=step[0], second_full_loop=sum(step))

    # Compiled and persistent maps both store CW then CCW.
    # Convert each linked keycode to the persistent big-endian form.
    address = fw.address('_encoder_map')
    defaults = [fw.code[address + i] for i in (1, 0, 3, 2)]
    require(defaults == [0, 0xa9, 0, 0xaa], 'Unexpected factory volume mapping')
    volume = {}
    volume_trigger = ['break 0x2700', 'break xram w 0x2202'] + poll[:-1] + ['run 0x2600']
    for name, state, usage in [('cw', 1, 0xe9), ('ccw', 2, 0xea)]:
        cmd = init + [emitted.memory('rom', 0xcd40, defaults)] + pins(state) + fw.clock(101) + loop
        cmd += pins(3) + fw.clock(102) + begin('volume') + volume_trigger
        cmd += fw.dump('down', 'xram', 0x1080, 3) + ['echo @@volume_down'] + finish + end('volume')
        # Withhold the first host completion until the turn has returned.
        cmd += fw.dump('busy', 'xram', 0x1080, 3) + ready + begin('late')
        cmd += fw.call('_protocol_post_task') + end('late')
        cmd += fw.dump('up', 'xram', 0x1080, 3) + fw.dump('submitted', 'xram', 0x2202, 1)
        log, _ = fw.execute('volume-' + name, cmd)
        check(log, 'down', 0x1080, [4, usage, 0])
        check(log, 'busy', 0x1080, [4, usage, 0])
        check(log, 'up', 0x1080, [4, 0, 0])
        check(log, 'submitted', 0x2202, [0x10])
        step = cycles(log, 'volume', 3, 1, endpoint=2)
        volume[name] = dict(second_to_ep2=step[0], second_full_loop_busy=sum(step),
                            retry_after_ready=cycles(log, 'late', 1)[0])

    cmd = list(init)
    for name, clock in [('idle', 100), ('tick', 101), ('fresh_unchanged', 102)]:
        if name == 'fresh_unchanged':
            cmd += fw.write('_ak820_scan_ready', [1])
        cmd += fw.clock(clock) + begin(name) + loop + end(name)
    for mode in range(1, 7):
        name = f'mode{mode}'
        cmd += lighting(mode) + fw.clock(100 + mode * 16) + begin(name) + loop * 11 + end(name)
    log, _ = fw.execute('loops', cmd)
    loops = {name: sum(cycles(log, name, 2)) for name in ('idle', 'tick', 'fresh_unchanged')}
    frames = {}
    for mode in range(1, 7):
        spans = cycles(log, f'mode{mode}', 22)
        frames[str(mode)] = [a + b for a, b in zip(spans[::2], spans[1::2])]

    cmd = startup + [emitted.memory('sfr', 0xa6, [15]), emitted.memory('sfr', 0xc0, [255])]
    cmd += begin('scan') + fw.call('_ak820_led_irq') * 15 + end('scan')
    cmd += fw.dump_symbol('early', '_ak820_scan_ready', 1)
    cmd += begin('last') + fw.call('_ak820_led_irq') + end('last')
    cmd += fw.dump_symbol('ready', '_ak820_scan_ready', 1) + fw.dump_symbol('rows', '_ak820_scan_rows', 16)
    log, _ = fw.execute('scan', cmd)
    check(log, 'early', '_ak820_scan_ready', [0])
    check(log, 'ready', '_ak820_scan_ready', [1])
    check(log, 'rows', '_ak820_scan_rows', [0] * 16)

    # Fill every mapped LED with a nonzero color and queue its converted
    # frame as the renderer does. Exercise the extra row publication work.
    slots = [fw.code[fw.address('_ak820_rgb_slots') + i] for i in range(82)]
    require(len(set(slots)) == 82 and max(slots) < 128, 'Bad LED layout')
    dma = [0] * 512
    colors = []
    for i, slot in enumerate(slots):
        color = [i + 1, 120, 45]
        colors += color
        dma[slot * 4:slot * 4 + 4] = [255] + color
    cmd = startup + [emitted.memory('sfr', 0xa6, [15]), emitted.memory('sfr', 0xc0, [255])]
    for offset in range(0, len(colors), 32):
        cmd += [emitted.memory('xram', fw.address('_ak820_direct_stage') + offset, colors[offset:offset + 32])]
    cmd += fw.write('_ak820_direct_state', [3]) + begin('publish')
    cmd += fw.call('_ak820_led_irq') * 16 + end('publish')
    cmd += fw.dump_symbol('done', '_ak820_direct_state', 1) + fw.dump_symbol('dma', '_ak820_led_dma', 512)
    cmd += fw.dump_symbol('published', '_ak820_scan_ready', 1)
    direct, _ = fw.execute('queued', cmd)
    check(direct, 'done', '_ak820_direct_state', [5])
    check(direct, 'published', '_ak820_scan_ready', [1])
    check(direct, 'dma', '_ak820_led_dma', dma)

    # Model a host that has not read the press when the release arrives.
    # Separate the first busy release from retries and a full backlog.
    post = fw.call('_protocol_post_task')
    cmd = init + fw.call('_register_code', 4) + begin('release')
    cmd += fw.call('_unregister_code', 4) + end('release') + begin('busy') + post + end('busy')
    cmd += fw.dump('held', 'xram', 0x1040, 8) + ready + begin('retry') + post + end('retry')
    cmd += fw.dump('released', 'xram', 0x1040, 8) + fw.dump('submitted', 'xram', 0x2201, 1)
    blocked, _ = fw.execute('busy', cmd)
    check(blocked, 'held', 0x1040, key_a)
    check(blocked, 'released', 0x1040, empty)
    check(blocked, 'submitted', 0x2201, [0x10])
    busy_ep1 = {k: cycles(blocked, k, 1)[0] for k in ('release', 'busy', 'retry')}

    # Keep the endpoint occupied through a third change. This still
    # exercises the bounded wait when a pending report must be replaced.
    cmd = init + fw.call('_register_code', 4) + fw.call('_unregister_code', 4)
    cmd += begin('full') + fw.call('_register_code', 5) + end('full')
    cmd += fw.dump('still_a', 'xram', 0x1040, 8) + ready + post
    cmd += fw.dump('now_b', 'xram', 0x1040, 8)
    backlog, _ = fw.execute('backlog', cmd)
    check(backlog, 'still_a', 0x1040, key_a)
    check(backlog, 'now_b', 0x1040, [0, 0, 5, 0, 0, 0, 0, 0])
    busy_ep1['full'] = cycles(backlog, 'full', 1)[0]

    # Time the two EA writes in the private transport entry, independent
    # of whether higher layers can generate this wire format. The 8051
    # source pointer deliberately crosses a page on the longer reports.
    send = '_ak820_usb_send'
    masked = {}
    snapshot_size = fw.symbol_sizes['_input_snapshot']
    mouse_size = 6 if 'mouse-keys' in report['configuration']['optional_features'] else 0
    require(snapshot_size == 46 + mouse_size, 'Unexpected GET_REPORT layout')
    samples = [('keyboard', 1, 0, 8, 0), ('nkro', 2, 6, 32, 8),
               ('system', 2, 3, 3, 40 + mouse_size), ('consumer', 2, 4, 3, 43 + mouse_size),
               ('raw', 3, 0, 32, None)]
    if mouse_size:
        samples.append(('mouse', 2, 2, 6, 40))
    for name, ep, report_id, length, offset in samples:
        payload = [report_id] + [(0xf1 + i * 31) & 255 for i in range(length - 1)]
        snapshot = [0x9b] * snapshot_size
        src, fifo = 0x16fe, 0x1000 + ep * 64
        cmd = init + ready + fw.write('_input_snapshot', snapshot)
        cmd += [emitted.memory('xram', src, payload), emitted.memory('sfr', 0xa8, [0x80])]
        cmd += [emitted.memory('xram', fifo - 1, [0xa5] * (length + 2))]
        cmd += fw.write(send + '_PARM_2', [src & 255, src >> 8]) + fw.write(send + '_PARM_3', [length])
        if send + '_PARM_4' in fw.symbols:
            cmd += fw.write(send + '_PARM_4', [2 if ep == 3 else 1])
        if ep == 3:
            cmd += fw.write('_raw_state', [3])  # RAW_WORK
        else:
            snapshot[offset:offset + length] = payload
        cmd += fw.call(send, ep)[:-1] + ['break 0x2700', 'break bits w 0xaf', 'run 0x2600']
        cmd += ['echo @@disabled', 'dump /h sfr 0xa8 0xa8 16'] + begin('masked') + ['run'] + end('masked')
        cmd += ['echo @@enabled', 'dump /h sfr 0xa8 0xa8 16', 'echo @@return', 'run', 'delete']
        cmd += fw.dump('fifo', 'xram', fifo - 1, length + 2) + fw.dump('input', 'xram', fw.address('_input_snapshot'), snapshot_size)
        cmd += fw.dump('ack', 'xram', 0x2200 + ep, 1) + fw.dump('length', 'xram', 0x2208 + ep, 1)
        sample, _ = fw.execute('masked-' + name, cmd)
        # Older fixture readers cannot decode a hexadecimal SFR dump.
        require(re.findall(r'(?m)^@@(disabled|enabled)\ndump /h sfr 0xa8 0xa8 16\n0xa8\s+(\w\w)\b', sample) ==
                [('disabled', '00'), ('enabled', '80')], 'Bad EA transition ' + name)
        check(sample, 'ack', 0x2200 + ep, [0x10])
        check(sample, 'length', 0x2208 + ep, [length])
        check(sample, 'fifo', fifo - 1, [0xa5] + payload + [0xa5])
        check(sample, 'input', '_input_snapshot', snapshot)
        section = sample.split('\n@@start_masked\n')[1].split('\n@@end_masked\n')[0]
        ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', section)
        require(sample.count("Event `write' at bits[0xaf]") == 2 and
                section.count("Event `write' at bits[0xaf]") == 1 and len(ticks) == 1 and
                int(ticks[0]) > 0 and int(ticks[0]) % 12 == 0, 'Missing EA sample ' + name)
        masked[name] = int(ticks[0]) // 12

    require(len(auto_shift) == 1 and auto_shift <= {'disabled-with-AS_OFF', 'disabled-default'},
            'Key paths must run with Auto Shift disabled')
    return dict(format='ak820-c52-input-cost-1', unit='C52 machine cycles (12 simulator clocks)',
                scope='Offline call fixture, synthetic MMIO, no asynchronous IRQ delivery or host scheduling',
                profile='main', ihx_sha256=sha(fw.image), map_sha256=sha(build / 'ajazz_ak820_vial.map'),
                helper_sha256=sha(helper), runner_sha256=sha(Path(__file__)), simulator_sha256=sha(simulator),
                auto_shift=auto_shift.pop(), keys=keys, encoder=encoder, factory_volume=volume, loops=loops,
                rgb_frame_loops=frames, led_handler_rows=cycles(log, 'scan', 15) + cycles(log, 'last', 1),
                direct_led_handler_rows=cycles(direct, 'publish', 16), busy_ep1=busy_ep1, usb_ea_masked=masked,
                hardware_validated=False, physical_device_commands=0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('qmk', 'build', 's51', 'output'):
        parser.add_argument('--' + option, type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    data = measure(args.qmk.resolve(), args.build.resolve(), args.s51.resolve(), args.output.resolve())
    if data['auto_shift'] == 'disabled-default':
        control = args.output.resolve() / 'explicit-off'
        control.mkdir()
        repeated = measure(args.qmk.resolve(), args.build.resolve(), args.s51.resolve(), control, as_off=True)
        require(repeated == data, 'AS_OFF history changed the result')
        data['same_cost_with_explicit_as_off'] = True
    (args.output / 'latency.json').write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')
    print(data['ihx_sha256'], data['keys']['factory_a'], data['loops'])
