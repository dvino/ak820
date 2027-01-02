"""Offline linked-image regression; no physical device I/O."""
from pathlib import Path
import re

from support import IMAGE, sha, load_json, config, require
from support import verify, emitted

memory = emitted.memory


def rgb(r, g, b):
    return (255 if r | g | b else 0, r, g, b)


def expected(slots, mapping, mask, value):
    out = []
    for slot in slots:
        key = next((mapping[layer][slot] for layer in range(5, 0, -1)
                    if mask & (1 << layer) and mapping[layer][slot] != 1), 1)
        if key == 0:
            out.append(rgb(0, 0, 0))
        elif key == 1:
            out.append(rgb(value // 8, value // 8, value // 8))
        elif 0xa5 <= key <= 0xc2:
            out.append(rgb(0, value, value))
        elif 0x7800 <= key <= 0x7806 or 0x7820 <= key <= 0x7834:
            out.append(rgb(value, 0, value))
        else:
            out.append(rgb(value, value, value))
    return out


def cfg(fw, mode=1, value=110, flags=255, on=True):
    return fw.write('_rgb_matrix_config', [int(on) | (mode << 2), 0, 255, value, 96, flags, 0, 0])


def edit(commands, layer, slot, key):
    require(0 <= layer < 6 and 0 <= slot < 128 and 0 <= key <= 0xffff, 'Invalid keymap fixture')
    commands.append(memory('rom', 0xd740 + 256 * layer + 2 * slot, [key >> 8, key & 255]))


def init(fw):
    commands = fw.initialize()
    for addr in range(0xd940, 0xdd40, 32):
        commands.append(memory('rom', addr, [0, 1] * 16))
    return commands + fw.call('_default_layer_set', 1)


def leds(fw, log, tag, slots):
    data = fw.extract(log, tag, fw.address('_ak820_led_dma'), 512)
    return [tuple(data[4 * s:4 * s + 4]) for s in slots]


def check_leds(fw, log, tag, slots, wanted):
    got = leds(fw, log, tag, slots)
    require(got == wanted, f'{tag}: LED mismatch ' + repr([(i, a, b) for i, (a, b) in enumerate(zip(got, wanted)) if a != b][:6]))


def raw(fw, c, tag, request):
    c += fw.write('_raw_buffer', request + [0] * (32 - len(request))) + fw.write('_raw_state', [2])
    c += fw.call('_ak820_usb_raw_task') + fw.dump(tag, 'xram', 0x10c0, 32) + fw.dump(tag + '_sent', 'xram', 0x220b, 1)
    c += [memory('xram', 0x2203, [0x12])] + fw.call('_raw_complete')


def reply(fw, log, tag):
    require(fw.extract(log, tag + '_sent', 0x220b, 1) == [32], 'Incomplete USB response: ' + tag)
    return fw.extract(log, tag, 0x10c0, 32)


def roles(fw, slots):
    commands = init(fw)
    mapping = [[1] * 128 for _ in range(6)]
    codes = [1, 0, 0xa4, 0xa5, 0xa7, 0xc2, 0xc3, 0x77ff, 0x7800, 0x7806, 0x7807, 0x781f, 0x7820, 0x7834, 0x7835, 0xffff, 0x5221, 4, 0x100]
    for layer in range(1, 6):
        for i, slot in enumerate(slots):
            key = codes[(i + 7 * layer) % len(codes)]
            edit(commands, layer, slot, key)
            mapping[layer][slot] = key
    cases = [(mask, 0, 110) for mask in range(2, 64) if mask & 62]
    cases += [(0, mask, 110) for mask in (2, 4, 8, 16, 32, 62)]
    cases += [(42, 0, v) for v in (0, 1, 7, 8, 32, 55, 142, 159)]
    for i, (state, default, value) in enumerate(cases):
        commands += cfg(fw, value=value) + fw.write('_layer_state', [state]) + fw.write('_default_layer_state', [default])
        commands += fw.frame(100 + i * 25) + fw.dump_symbol('role' + str(i), '_ak820_led_dma', 512)
    log, stack = fw.execute('hint-roles', commands)
    for i, (state, default, value) in enumerate(cases):
        curve = fw.code[fw.address('_CIE1931_CURVE') + (value >> 3)]
        check_leds(fw, log, 'role' + str(i), slots, expected(slots, mapping, state | default, curve))
    return {'frames': len(cases), 'led_comparisons': 82 * len(cases), 'stack': stack,
            'keycodes': codes, 'masks': 'all nonzero higher-layer masks and default-layer cases'}


def guards(fw, slots, enabled):
    c = init(fw) + fw.write('_layer_state', [2])
    variants = [('off', cfg(fw, on=False)), ('mask', cfg(fw, flags=251)),
                ('sleep', cfg(fw) + fw.write('_suspended', [1])),
                ('unlock', fw.write('_suspended', [0]) + fw.write('_vial_unlock_in_progress', [1]) + cfg(fw))]
    for i, (name, commands) in enumerate(variants):
        c += commands + fw.frame(50 + i * 25) + fw.dump_symbol(name, '_ak820_led_dma', 512)
    c += fw.write('_vial_unlock_in_progress', [0]) + cfg(fw, mode=5)
    c += fw.write('_g_direct_mode_colors', [v for i in range(82) for v in (3 * i, 255, 130)])
    for i, mask in enumerate((0, 62)):
        c += fw.write('_layer_state', [mask]) + fw.frame(200 + i * 25) + fw.dump_symbol('direct' + str(i), '_ak820_led_dma', 512)
    raw(fw, c, 'status', [8, 71] + [0] * 9 + [1])
    c += fw.call('_ak820_update_indicators') + fw.dump_symbol('indicator', '_ak820_led_dma', 512)
    log, stack = fw.execute('hint-guards', c)
    for tag in ('off', 'mask', 'sleep'):
        check_leds(fw, log, tag, slots, [rgb(0, 0, 0)] * 82)
    check_leds(fw, log, 'unlock', slots, [rgb(30, 0, 0)] * 82)
    direct = leds(fw, log, 'direct0', slots)
    require(direct == leds(fw, log, 'direct1', slots) and len(set(direct)) > 8, 'Direct palette changed with layers')
    response = reply(fw, log, 'status')
    require(response[:2] == [8, 71], 'Bad Direct status response')
    indicator = fw.extract(log, 'indicator', fw.address('_ak820_led_dma'), 512)
    require(indicator[0x13d] == 255, 'Layer indicator ownership')
    return {'off_mask_suspend_unlock': True, 'direct_layer_invariant': True, 'status': response,
            'layer_indicator': indicator[0x13d], 'stack': stack}


def timing(fw, slots):
    c = init(fw)
    # Transparent higher layers stress the complete descent. Explicit layer 1
    # hits use the same path and exercise its final lookup and classification.
    tags = []
    for hit in (False, True):
        for layer in range(1, 6):
            for slot in slots:
                edit(c, layer, slot, 0xa5 if hit and layer == 1 else 1)
        for mask in (0, 2, 14, 62):
            for cache in ('invalid', 'matching', 'dirty', 'nonmatching'):
                tag = ('hit' if hit else 'transparent') + f'_{mask}_{cache}'
                tags.append(tag)
                # Page 5 contains the first 32 slots of layer 1; bytes are in
                # EEPROM big-endian order. A dirty page is simulated only.
                value = 0xa5 if hit else 1
                c += fw.write('_page_data', [value >> 8, value & 255] * 32)
                c += fw.write('_cached_page', [5 if cache in ('matching', 'dirty') else 0])
                c += fw.write('_page_valid', [int(cache != 'invalid')])
                c += fw.write('_page_dirty', [int(cache == 'dirty')])
                c += cfg(fw) + fw.write('_layer_state', [mask]) + fw.write('_default_layer_state', [1])
                c += ['echo @@begin_' + tag] + fw.frame(1000 + len(tags) * 25) + ['echo @@end_' + tag]
    log, stack = fw.execute('hint-timing', c)
    result = {}
    for tag in tags:
        parts = log.split('\n@@begin_' + tag + '\n')
        require(len(parts) == 2, 'Missing timing start: ' + tag)
        block = parts[1].split('\n@@end_' + tag + '\n')
        require(len(block) == 2, 'Missing timing end: ' + tag)
        ticks = [int(x) for x in re.findall(r'Simulated (\d+) ticks', block[0])]
        require(len(ticks) == 11 and all(t > 0 and t % 12 == 0 for t in ticks), 'Incomplete timing: ' + tag)
        cycles = [t // 12 for t in ticks]
        result[tag] = {'frame_cycles': sum(cycles), 'worst_step_cycles': max(cycles), 'step_cycles': cycles}
    return {'unit': 'C52 machine cycles, including call trampoline', 'cases': result, 'stack': stack}


def snapshot(fw, slots):
    c = init(fw)
    mapping = [[1] * 128 for _ in range(6)]
    for slot in slots:
        edit(c, 1, slot, 0xa5)
        mapping[1][slot] = 0xa5
    c += cfg(fw) + fw.write('_layer_state', [2]) + fw.clock(500) + fw.call('_rgb_matrix_task')
    c += fw.write('_layer_state', [0])
    for _ in range(10):
        c += fw.call('_rgb_matrix_task')
    c += fw.dump_symbol('snapshot', '_ak820_led_dma', 512) + fw.frame(550) + fw.dump_symbol('release', '_ak820_led_dma', 512)
    log, stack = fw.execute('hint-snapshot', c)
    curve = fw.code[fw.address('_CIE1931_CURVE') + (110 >> 3)]
    check_leds(fw, log, 'snapshot', slots, expected(slots, mapping, 2, curve))
    check_leds(fw, log, 'release', slots, [rgb(30, 0, 0)] * 82)
    return {'frame_snapshot': True, 'release_next_frame': True, 'stack': stack}



def remap_and_cache(fw, slots):
    c = init(fw)
    # Move MO(1) from slot 85 to slot 45 and exercise actual matrix scanning.
    edit(c, 0, 85, 0x2c)
    edit(c, 0, 45, 0x5221)
    for slot in slots:
        edit(c, 1, slot, 1)
    # Distinct values immediately around logical 64-byte and 256-byte
    # boundaries also test the physical D740 base carry.
    for slot, key in ((31, 0xa5), (32, 0x7820), (95, 0xc2), (96, 0x7834)):
        edit(c, 1, slot, key)
    c += cfg(fw)
    for i, pressed in enumerate(([], [85], [], [45], [])):
        rows = [0] * 16
        for slot in pressed:
            rows[slot // 8] |= 1 << (slot % 8)
        c += fw.transition(rows, 100 + 50 * i)
        c += fw.dump_symbol('move' + str(i), '_layer_state', 1)
    # transition() also runs keyboard_task. Drain its partly rendered frame
    # without starting another frame at the same timestamp.
    c += fw.write('_frame_at', [50, 1]) + fw.frame(306) + fw.dump_symbol('drained', '_rendering', 1)
    c += fw.write('_layer_state', [2]) + fw.write('_page_valid', [0])
    c += fw.frame(400) + fw.dump_symbol('flash', '_ak820_led_dma', 512)
    # Page 5 is logical 0x140..0x17f, first 32 slots of layer 1.
    cache = [0, 1] * 32
    cache[0:2] = [0, 0xa5]
    c += fw.write('_page_data', cache) + fw.write('_cached_page', [5])
    c += fw.write('_page_valid', [1]) + fw.write('_page_dirty', [1])
    c += fw.frame(450) + fw.dump_symbol('dirty', '_ak820_led_dma', 512)
    c += fw.write('_cached_page', [0]) + fw.frame(500) + fw.dump_symbol('other', '_ak820_led_dma', 512)
    log, stack = fw.execute('hint-remap-cache', c)
    require(fw.extract(log, 'drained', fw.address('_rendering'), 1) == [0], 'RGB task did not finish')
    states = [fw.extract(log, 'move' + str(i), fw.address('_layer_state'), 1)[0] for i in range(5)]
    require(states == [0, 0, 0, 2, 0], 'Moved Fn states: ' + repr(states))
    mapping = [[1] * 128 for _ in range(6)]
    for slot, key in ((31, 0xa5), (32, 0x7820), (95, 0xc2), (96, 0x7834)):
        mapping[1][slot] = key
    value = fw.code[fw.address('_CIE1931_CURVE') + (110 >> 3)]
    check_leds(fw, log, 'flash', slots, expected(slots, mapping, 2, value))
    check_leds(fw, log, 'other', slots, expected(slots, mapping, 2, value))
    mapping[1][0:32] = [1] * 32
    mapping[1][0] = 0xa5
    check_leds(fw, log, 'dirty', slots, expected(slots, mapping, 2, value))
    return {'moved_fn_states': states, 'flash_and_dirty_cache': True,
            'fixture_boundary_slots': [31, 32, 95, 96],
            'visible_boundary_slots': [slot for slot in (31, 32, 95, 96) if slot in slots], 'stack': stack}


def run(build: Path, sim: Path, output: Path, enabled: bool):
    build, sim, output = Path(build), Path(sim), Path(output)
    require(isinstance(enabled, bool), 'enabled must be bool')
    require(not output.exists() or (output.is_dir() and not any(output.iterdir())), 'Output directory must be fresh')
    report = load_json(build / 'configuration-report.json')
    identity = report['identity']
    verify(build, identity)
    fw = emitted.Firmware(build, sim, output)
    slots = [fw.code[fw.address('_ak820_rgb_slots') + i] for i in range(82)]
    require(len(set(slots)) == 82 and max(slots) < 128, 'Invalid LED slot map')
    result = {'ihx': sha(build / IMAGE), 'identity': identity, 'simulator_sha256': sha(sim),
              'enabled': enabled, 'hardware_validated': False, 'physical_device_commands': 0,
              'guards': guards(fw, slots, enabled),
              'limitations': ['C52 models CPU and fixtures, not physical USB, flash, LEDs or timing.',
                              'No physical key or knob actions; no live device access.',
                              'Slots 31 and 95 have no LEDs in the reference image; those exact addresses are not observed by the LED oracle.',
                              'Direct transfer and full indicator guard combinations require separate regression coverage.']}
    if enabled:
        result['roles'] = roles(fw, slots)
        result['snapshot'] = snapshot(fw, slots)
        result['remap_and_cache'] = remap_and_cache(fw, slots)
        result['timing'] = timing(fw, slots)
    else:
        result['limitations'].append('Autonomous role, snapshot and timing checks skipped for stock/status-only image.')
    verify(build, identity)
    (output / 'results.json').write_bytes(config.canonical(result))
    return result
