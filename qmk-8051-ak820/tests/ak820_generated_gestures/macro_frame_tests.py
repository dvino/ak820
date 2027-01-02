#!/usr/bin/env python3
"""Check physical events interrupted by synchronous Vial macro playback on C52."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from backlight_tests import changed, physical_model, tap


def run(build, sim, output, enabled):
    output.mkdir(parents=True, exist_ok=False)
    fw = tap.linked.Firmware(build, sim, output)
    if max(fw.code) >= 0xd700:
        raise ValueError('Firmware overlaps macro or configuration fixtures')
    a, b, c, dance, ordinary, held, probe = sorted(physical_model.VALID)[:7]
    empty = tap.packet()
    cases = []
    cfg = [5, 73, 125, 80, 96, 255, 0, 0]

    def finish(t, trace=None):
        row = t.run()
        if trace is not None:
            row['expected_hid_send_trace'] = trace
            row['pass_'] &= row['hid_send_trace'] == trace
        row['pass'] = row.pop('pass_')
        cases.append(row)

    def verify_event(t, pos, ms, pressed):
        t.check_memory('physical-event', '_action_exec_PARM_1', 0,
                       [pos[1], pos[0], ms & 255, ms >> 8, 1, int(pressed)])

    def event(t, pos, pressed, ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4, 'little')))
        t.event(pos, pressed, ms)

    # Basic key and modifier controls use register_code. Only the longer
    # non-modifier forms enter action_exec during the interrupting key.
    for name, body, prefix, rgb in (
        ('basic', [1, 1, 29], [tap.packet(0, 29), empty], None),
        ('ctrl-z', [1, 5, 29, 1], [tap.packet(1), tap.packet(1, 29), tap.packet(1), empty], None),
        ('bl-up', [1, 5, 4, 0x78], [], 0x7804),
        ('rgb-sad', [1, 5, 0x26, 0x78], [], 0x7826),
        ('mo', [1, 5, 0x21, 0x52], [], None),
        ('tg', [1, 5, 0x61, 0x52], [], None),
    ):
        for mode in ('interrupt', 'hold', 'idle', 'elapsed', 'remap'):
            t = physical_model.Physical(fw, f'dance-macro-{name}-{mode}')
            t.map(dance, 0x5700)
            t.map(ordinary, 8)
            row = b''.join(v.to_bytes(2, 'little') for v in (0x7700,)*4 + (20,))
            t.commands += [tap.linked.memory('rom', 0xddc4, row)]
            t.load_macro(body)
            t.commands += fw.write('_rgb_matrix_config', cfg)
            event(t, dance, True, 100)
            if mode != 'hold':
                event(t, dance, False, 101)
            ms, pos = 110, ordinary
            if mode == 'idle':
                t.tick(128)
                ms = 135
            elif mode == 'elapsed':
                ms = 133
            elif mode == 'remap':
                # The same position now resolves to an ordinary key. Settling
                # inside tap_dance_process also needs the live nine-byte record.
                t.map(dance, 8)
                pos = dance
            event(t, pos, True, ms)
            t.check('outer-press', tap.packet(0, 8), 2 if name == 'tg' else 0)
            verify_event(t, pos, ms, True)
            t.check_memory('after-macro', '_rgb_matrix_config', 0, changed(cfg, rgb) if rgb else cfg)
            if mode == 'hold':
                event(t, dance, False, ms + 1)
            event(t, pos, False, ms + 2)
            t.check('outer-release', empty)
            t.tick(ms + 31)
            t.check('idle', empty)
            finish(t, prefix + [tap.packet(0, 8), empty])

    for mode in ('immediate', 'interrupt', 'timeout', 'release'):
        for name, body in (('basic', [1, 1, 29]), ('modifier', [1, 5, 4, 6]),
                           ('caps-word', [1, 5, 0x73, 0x7c])):
            t = physical_model.Physical(fw, f'combo-macro-{mode}-{name}')
            for pos, key in ((a, 4), (b, 5), (c, 6), (ordinary, 7), (held, 8), (probe, 9)):
                t.map(pos, key)
            rows = bytearray(80)
            rows[:10] = bytes((4, 0, 5, 0, 0, 0, 0, 0, 0, 0x77))
            if mode != 'immediate':
                # The third member keeps the shorter A+B pending.
                rows[10:20] = bytes((4, 0, 5, 0, 6, 0, 0, 0, 9, 0))
            t.commands += [tap.linked.memory('rom', 0xdd58, rows)] + fw.call('_ak820_combo_reload')
            t.load_macro(body)
            event(t, held, True, 90)
            t.check('held', tap.packet(0, 8))
            event(t, a, True, 100)
            event(t, b, True, 101)
            t.check('chord', tap.packet(0, 8))
            mod = 2 if name == 'caps-word' else 0
            if mode == 'interrupt':
                event(t, ordinary, True, 110)
                t.check('interrupt', tap.packet(mod, 8, 7))
                verify_event(t, ordinary, 110, True)
            elif mode == 'timeout':
                t.tick(140)
                t.check('timeout', tap.packet(0, 8))
            elif mode == 'release':
                event(t, a, False, 110)
                t.check('release', tap.packet(0, 8))
                verify_event(t, a, 110, False)
            if mode != 'release':
                event(t, a, False, 150)
            event(t, b, False, 151)
            if mode == 'interrupt':
                t.check('survives-member-release', tap.packet(mod, 8, 7))
                event(t, ordinary, False, 152)
            event(t, probe, True, 153)
            t.check('probe', tap.packet(mod, 8, 9))
            event(t, probe, False, 154)
            t.check('held-only', tap.packet(mod, 8))
            event(t, held, False, 155)
            t.check('released', tap.packet(mod))
            trace = [tap.packet(0, 8)]
            if name == 'basic':
                trace += [tap.packet(0, 8, 29), tap.packet(0, 8)]
            elif name == 'modifier':
                trace += [tap.packet(6, 8), tap.packet(6, 8, 4), tap.packet(6, 8), tap.packet(0, 8)]
            if mod:
                trace.append(tap.packet(mod, 8))
            if mode == 'interrupt':
                trace += [tap.packet(mod, 8, 7), tap.packet(mod, 8)]
            finish(t, trace + [tap.packet(mod, 8, 9), tap.packet(mod, 8), tap.packet(mod)])

    # A mode change clears the keyboard and cancels the rest of the macro.
    # Both the original event and the adjacent record must still be restored.
    frame = [77, 12, 0x44, 0x33, 1, 1, 6, 5, 0x34, 0x12, 1, 0, 2, 0x67, 0x45]
    for key in (0x7804, 0x7012, 0x7013):
        t = physical_model.Physical(fw, f'frame-{key:04x}')
        t.commands += fw.write('_action_exec_PARM_1', frame)
        t.commands += fw.write('_rgb_matrix_config', cfg)
        t.macro([1, 5, key & 255, key >> 8, 1, 5, 4, 0x78])
        t.check_memory('outer-frame', '_action_exec_PARM_1', 0, frame)
        t.check_memory('suffix', '_rgb_matrix_config', 3, [112 if key == 0x7804 else 80])
        finish(t)

    report = dict(enabled=bool(enabled), image_sha256=sha256(fw.image.read_bytes()).hexdigest(),
                  map_sha256=sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
                  s51_sha256=sha256(sim.read_bytes()).hexdigest(), physical_device_commands=0,
                  hardware_validated=False, tests=cases)
    failed = [row['name'] for row in cases if not row['pass']]
    report['pass'] = not failed
    (output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'pass': report['pass'], 'cases': len(cases), 'failed': failed}))
    return not failed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'sim', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--enabled', action='store_true', required=True)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.build.resolve(), args.sim.resolve(), args.output.resolve(), args.enabled) else 1)
