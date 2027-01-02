"""Offline linked-image regression; no physical device I/O."""
import hashlib
import json
import re
from pathlib import Path

from support import IMAGE, sha, load_json, config, require
from support import verify
from support import emitted

VECTOR_SHA256 = 'eef049516a5925d9b47f4e4b320f939f78a309ae47c06d8df20953486b17332d'
NAMES = ('base', 'held', 'released', 'moved', 'multi', 'tap-between-polls', 'last-layer', 'toggle')
CASES = {
    'base': ([], [[]], 1),
    'held': ([], [[], [85]], 3),
    'released': ([], [[], [85], []], 1),
    'moved': ([(0,85,0x2c),(0,45,0x5221),(1,8,4)], [[],[45]], 3),
    'multi': ([(0,45,0x5222),(2,8,0),(2,16,1),(3,24,0x7820)], [[],[85],[85,45]], 15),
    'tap-between-polls': ([], [[],[85],[]], 1),
    'last-layer': ([(0,45,0x5225),(5,8,0x7824),(5,16,0)], [[],[45]], 33),
    'toggle': ([(0,45,0x5261)], [[],[45],[]], 3),
}
QUERY = [8, 0x47] + [0]*9 + [1] + [0]*20


def vectors():
    path = Path(__file__).with_name('pc_vectors.json')
    require(sha(path) == VECTOR_SHA256, 'Historical vector fixture checksum mismatch')
    data = json.loads(path.read_text())
    require(data['provenance']['source_sha256'] == '800ec20e2fed82729655d0ca706aa3eb9de0300264961b5f930dbbbd024c9294', 'Wrong vector origin')
    cases = data['cases']
    require(set(cases) == set(NAMES), 'Incomplete vector set')
    for name in NAMES:
        row = cases[name]
        packets, hsv = row['requests'], row['expected_hsv']
        require(row['readback_verified'] and row['sampled_mask'] == CASES[name][2], 'Wrong recorded sample: ' + name)
        require(len(packets) == 31 and all(len(p) == 32 and all(type(v) is int and 0 <= v < 256 for v in p) for p in packets), 'Malformed packets: ' + name)
        require(packets[0] == QUERY and sum(p[:2] == [7,68] for p in packets) == 11, 'Wrong upload: ' + name)
        require(len(hsv) == 246 and all(type(v) is int and 0 <= v < 256 for v in hsv), 'Malformed HSV: ' + name)
    return data


def parse_status(request, response, allowed):
    """Strict host-side interpretation of a negotiated STATUS reply."""
    if (len(request) != 32 or request[:2] != [8, 71] or request[11] != 1 or
        not allowed or len(response) != 32 or response[:2] != [8, 71] or
        response[2] > 6 or response[3] > 82 or response[10] & ~7 or
        response[11] & 0xc0 != 0x80):
        raise ValueError('unsupported or malformed STATUS')
    return response[11] & 63


def parser_checks(response):
    malformed = []
    for index, value in ((0,0),(1,0),(2,7),(3,83),(10,8),(11,0),(11,1),(11,64),(11,192)):
        bad = response[:]; bad[index] = value; malformed.append(bad)
    malformed += [response[:n] for n in range(32)]
    for bad in malformed:
        try: parse_status(QUERY, bad, True)
        except ValueError: continue
        raise AssertionError('Malformed response accepted')
    for req, allow in ((QUERY, False), (QUERY[:31], True), ([0]+QUERY[1:], True), (QUERY[:11]+[2]+QUERY[12:], True)):
        try: parse_status(req, response, allow)
        except ValueError: continue
        raise AssertionError('Malformed request or unsupported image accepted')
    return len(malformed) + 4


def raw(fw, commands, label, packet):
    require(len(packet) == 32, 'RAW packets must be 32 bytes')
    commands.extend(fw.write('_raw_buffer', packet) + fw.write('_raw_state', [2]))
    commands.extend(['echo @@begin_' + label] + fw.call('_ak820_usb_raw_task'))
    commands.extend(fw.dump(label, 'xram', 0x10c0, 32) + fw.dump(label + '_sent', 'xram', 0x220b, 1))
    commands.extend([emitted.memory('xram', 0x2203, [0x12])] + fw.call('_raw_complete') + ['echo @@end_' + label])


def reply(fw, log, label):
    require(fw.extract(log, label + '_sent', 0x220b, 1) == [32], 'Missing 32-byte reply: ' + label)
    return fw.extract(log, label, 0x10c0, 32)


def init(fw):
    commands = fw.initialize()
    for address in range(0xd940, 0xdd40, 32):
        commands.append(emitted.memory('rom', address, [0,1]*16))
    commands += fw.call('_default_layer_set', 1)
    commands += fw.write('_rgb_matrix_config', [21,0,255,110,96,255,0,0])
    return commands


def status(fw, enabled):
    commands = init(fw) + fw.clock(150)
    pairs = [(n & 42, n & 21) for n in range(64)] + [(3,2),(4,2),(2,2),(32,1),(0,1),(255,255)]
    for i, (runtime, default) in enumerate(pairs):
        commands += fw.write('_layer_state', [runtime]) + fw.write('_default_layer_state', [default])
        raw(fw, commands, 'new%d' % i, QUERY)
        raw(fw, commands, 'legacy%d' % i, [8,71]+[0]*30)
    for value in (2, 0x80, 0xff):
        packet = QUERY[:]; packet[11] = value
        raw(fw, commands, 'odd%d' % value, packet)
    raw(fw, commands, 'info', [8,69]+[0]*9+[1]+[0]*20)
    raw(fw, commands, 'invalid_read', [8,70]+[0]*9+[1]+[0]*20)
    raw(fw, commands, 'vial_unknown', [0xfe,71]+[0]*9+[1]+[0]*20)
    raw(fw, commands, 'unknown', [0xcc,71]+[0]*9+[1]+[0]*20)
    commands += fw.write('_vial_unlock_in_progress', [1])
    raw(fw, commands, 'busy', QUERY)
    commands += fw.write('_vial_unlock_in_progress', [0])
    raw(fw, commands, 'post', QUERY)
    log, stack = fw.execute('status', commands)
    times = {'legacy': set(), 'requested': set()}
    rejected = 0
    for i, (runtime, default) in enumerate(pairs):
        legacy, new = reply(fw, log, 'legacy%d' % i), reply(fw, log, 'new%d' % i)
        require(legacy == [8,71]+[0]*8+[3]+[0]*21, 'Legacy STATUS changed')
        value = (0x80 | ((runtime | default) & 0x3f)) if enabled else 1
        require(new == legacy[:11]+[value]+legacy[12:], 'STATUS mask/echo mismatch %d' % i)
        if enabled:
            require(parse_status(QUERY, new, True) == ((runtime | default) & 63), 'STATUS parse mismatch')
            if i == 0: rejected = parser_checks(new)
        for kind, label in [('legacy','legacy%d' % i), ('requested','new%d' % i)]:
            block = log.split('\n@@begin_'+label+'\n',1)[1].split('\n@@end_'+label+'\n',1)[0]
            ticks = [int(x) for x in re.findall(r'Simulated (\d+) ticks', block)]
            require(len(ticks) == 2 and all(x % 12 == 0 for x in ticks), 'Invalid STATUS timing')
            times[kind].add(tuple(x//12 for x in ticks))
    for value in (2, 0x80, 0xff):
        require(reply(fw, log, 'odd%d' % value) == [8,71]+[0]*8+[3,value]+[0]*20, 'Unknown STATUS option changed')
    require(reply(fw, log, 'info') == [8,69,65,68,1,3,82,1,1,160,7,8,232,3]+[0]*18, 'INFO changed')
    require(reply(fw, log, 'invalid_read') == [8,70,1,0,0,3]+[0]*5+[1]+[0]*20, 'Invalid read changed')
    require(reply(fw, log, 'vial_unknown') == [0xfe,71]+[0]*9+[1]+[0]*20, 'Vial unknown echo changed')
    require(reply(fw, log, 'unknown') == [255,71]+[0]*9+[1]+[0]*20, 'Unknown command changed')
    busy = reply(fw, log, 'busy')
    require(busy[2] == 2 and busy[11] == 1, 'Unlock busy/echo changed')
    post = reply(fw, log, 'post')
    require(post[11] == (0xbf if enabled else 1), 'STATUS did not recover after unlock')
    require(all(len(s) == 1 for s in times.values()), 'STATUS timing is not deterministic')
    return {'pairs': len(pairs), 'malformed_parser_cases': rejected, 'legacy': True, 'unknown_options': [2,128,255], 'unlock_busy_echo': True, 'info_invalid_read_unknown_command': True,
            'timings_cycles': {k:list(next(iter(v))) for k,v in times.items()}, 'timing_scope':'s51 C52 model cycles: RAW task and completion, including call trampoline', 'stack':stack}


def replay(fw, data):
    result = {}
    for name in NAMES:
        edits, states, mask = CASES[name]
        commands = init(fw)
        for layer, slot, key in edits:
            commands.append(emitted.memory('rom', 0xd740+256*layer+2*slot, [key>>8,key&255]))
        for index, keys in enumerate(states):
            rows = [0]*16
            for slot in keys: rows[slot//8] |= 1 << (slot%8)
            commands += fw.transition(rows, 100+50*index)
        packets = data['cases'][name]['requests']
        for i, packet in enumerate(packets):
            if name == 'held' and packet[:2] == [7,68] and packet[4] == 40:
                commands += fw.transition([0]*16, 300)
            raw(fw, commands, 'p%d' % i, packet)
        raw(fw, commands, 'end', QUERY)
        commands += fw.dump_symbol('actual', '_g_direct_mode_colors', 246)
        log, stack = fw.execute('replay-'+name, commands)
        require(reply(fw, log, 'p0') == [8,71]+[0]*8+[3,0x80|mask]+[0]*20, 'Initial replay mask: '+name)
        end = reply(fw, log, 'end')[11]
        require(end == (0x81 if name == 'held' else 0x80|mask), 'Final replay mask: '+name)
        actual = fw.extract(log, 'actual', fw.address('_g_direct_mode_colors'), 246)
        require(actual == data['cases'][name]['expected_hsv'], 'Replay HSV mismatch: '+name)
        for i in range(len(packets)):
            require(reply(fw, log, 'p%d' % i) == data['cases'][name]['recorded_replies'][i], 'Recorded reply mismatch: %s packet %d' % (name, i))
        result[name] = {'packets':len(packets),'initial_mask':mask,'final_mask':end & 63,'hsv_bytes_compared':246,'hsv_sha256':hashlib.sha256(bytes(actual)).hexdigest(),'stack':stack}
    return result


def lifecycle(fw, enabled):
    """Observe the real publication path. State 2 is also the unlock-busy code."""
    c = init(fw) + fw.clock(100)
    cases = {}
    def sample(name, state, flags, mask, committed=True):
        c.extend(fw.write('_layer_state', [mask]) + fw.write('_default_layer_state', [0]))
        raw(fw, c, name, QUERY)
        tag = (0x80 | mask) if enabled else 1
        cases[name] = ([8, 71, state, 82, 1, 0, 1, 0, 0, 0] if committed else [8, 71]+[0]*8)
        cases[name] += [flags, tag] + [0]*20
    for name, cfg, flags, wire in [('off', 0, 0, 0), ('solid', 5, 1, 2), ('direct', 21, 3, 1)]:
        c += fw.write('_rgb_matrix_config', [cfg, 0, 255, 110, 96, 255, 0, 0])
        raw(fw, c, name + '_mode', [8, 65] + [0]*30)
        cases[name + '_mode'] = [8, 65, wire, 0, 96, 0, 255, 110] + [0]*24
        sample(name + '_idle', 0, flags, 18, False)
    data = vectors()['cases']['base']
    for i, packet in enumerate(data['requests'][2:15], start=2):
        tag = 'upload%d' % i
        raw(fw, c, tag, packet)
        cases[tag] = data['recorded_replies'][i]
    sample('converted_start', 2, 3, 4)
    c += fw.frame(200)
    sample('queued', 3, 3, 19)
    for row in range(16):
        c += [emitted.memory('sfr', 0xa6, [(row-1) & 15])] + fw.call('_ak820_led_irq')
        if row == 0:
            sample('publishing', 4, 3, 16)
    sample('completed', 5, 3, 33)
    c += fw.write('_vial_unlock_in_progress', [1])
    raw(fw, c, 'locked', QUERY)
    cases['locked'] = [8, 71, 2] + [0]*8 + [1] + [0]*20
    c += fw.write('_vial_unlock_in_progress', [0])
    sample('ready', 5, 3, 0)
    log, stack = fw.execute('lifecycle', c)
    for key, expected in cases.items():
        result = reply(fw, log, key)
        require(result == expected, 'Direct lifecycle: %s %r != %r' % (key, result, expected))
    return dict(replies={k: v for k, v in cases.items() if not k.startswith('upload')},
                checked=len(cases), stack=stack)


def run(build: Path, sim: Path, output: Path, enabled: bool):
    require(isinstance(build, Path) and isinstance(sim, Path) and isinstance(output, Path) and type(enabled) is bool, 'Expected Path arguments and boolean enabled')
    require(not output.exists(), 'Output must be fresh')
    report = load_json(build / 'configuration-report.json')
    identity = report['identity']
    verify(build, identity)
    safety = load_json(build / 'runtime-safety/summary.json')
    require(safety['identity'] == identity and safety['passed'] and safety['whole_program_stack_qualified'] and not safety['unresolved_roots'], 'Missing exact-image safety proof')
    if 'simulator_sha256' in safety:
        require(sha(sim) == safety['simulator_sha256'], 'Simulator differs from safety proof')
    require(sha(build / IMAGE) == identity['ihx_sha256'], 'IHX identity mismatch')
    fixture = vectors() if enabled else None
    fw = emitted.Firmware(build, sim, output)
    summary = {'ihx_sha256':identity['ihx_sha256'], 'enabled':enabled, 'tests':status(fw, enabled),
               'lifecycle':lifecycle(fw, enabled),
               'replay':replay(fw, fixture) if enabled else None,
               'fixture_sha256':VECTOR_SHA256 if enabled else None,
               'limitations':['Offline linked C52 simulation only; no physical testing.', 'Replay uses historical recorded Rust packets and HSV expectations; it does not execute the application.', 'USB reports are fixed 32-byte buffers; short wire transfers are not modeled.']}
    (output / 'results.json').write_bytes(config.canonical(summary))
    return summary
