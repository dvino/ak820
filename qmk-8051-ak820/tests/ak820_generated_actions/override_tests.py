#!/usr/bin/env python3
"""Linked C52 override/media regressions, with simulator-only ROM fixtures."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('ko_linked', ROOT / 'tests/ak820_key_overrides/linked.py')
ko = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ko)
tap = ko.tapping


def run(build: Path, sim: Path, output: Path, enabled=True):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    fw = tap.linked.Firmware(build, sim, output)
    if max(fw.code) >= 0xd700:
        raise ValueError('Linked image overlaps simulator fixture ROM')
    results = []

    def done(t, extra=None):
        r = t.run()
        if extra is not None:
            r['expected_extra_callback_trace'] = extra
            r['pass_'] &= r['extra_callback_trace'] == extra
        r['pass'] = r.pop('pass_')
        results.append(r)

    def fixture(name, trigger, replacement, required=2, suppressed=2):
        t = ko.Trace(fw, name)
        t.capture_extra()
        data = ko.row(trigger, replacement, required, suppressed, 0xa7)
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x718, data)]
        t.commands += fw.call('_ak820_key_override_reload')
        for pos, code in [((0,0), trigger), ((0,1), 0xe1), ((0,2), replacement)]:
            t.map(pos, code)
        return t

    def ref(t, label, code, count):
        if 0xa5 <= code <= 0xc2:
            t.check_memory(label, '_usage_refs', code - 0xa5, [count])
        else:
            t.check_memory(label, '_key_refs', code, [count])

    if not enabled:
        # Each endpoint is tested through the real getter: invalid rows are zeroed.
        t = ko.Trace(fw, 'control-domain')
        for code in range(0xa5, 0xc3):
            for endpoint in ('trigger', 'replacement'):
                data = ko.row(code if endpoint == 'trigger' else 4,
                              code if endpoint == 'replacement' else 5)
                t.commands += [tap.linked.memory('rom', 0xd700 + 0x718, data),
                               tap.linked.memory('xram', 0x2400, [0xa5]*10)]
                t.commands += fw.write('_dynamic_keymap_get_key_override_PARM_2', [0,0x24,0])
                t.commands += fw.call('_dynamic_keymap_get_key_override', 0)
                ko.memory_check(t, f'{endpoint}-{code:02x}', 0x2400, [0]*10)
        # Also prove the control still admits the pre-existing keyboard domain.
        data = ko.row(4, 5)
        t.commands += [tap.linked.memory('rom', 0xd700 + 0x718, data)]
        ko.storage_api(t, 'get', 0)
        ko.memory_check(t, 'keyboard-row', 0x2400, data)
        # Trace subclass expects an outgoing keyboard callback.
        t.map((0,0), 4); t.event((0,0), 1, 100); t.event((0,0), 0, 101)
        done(t)
        for code, usage, rid in ((0xa5, 0x81, 3), (0xa8, 0xe2, 4)):
            t = ko.Trace(fw, f'control-media-{code:02x}'); t.capture_extra()
            t.map((0,0), code); t.map((0,1), code)
            t.event((0,0), 1, 100); t.event((0,1), 1, 101)
            ref(t, 'two-owners', code, 2)
            t.event((0,0), 0, 102); ref(t, 'one-owner', code, 1)
            t.event((0,1), 0, 103); ref(t, 'released', code, 0)
            # Include keyboard sends for pointer validation.
            t.map((0,2), 4); t.event((0,2), 1, 110); t.event((0,2), 0, 111)
            t.output('empty'); done(t, [[rid,usage,0], [rid,0,0]])
    else:
        # Validate all newly supported endpoints via the linked getter as well.
        t = ko.Trace(fw, 'enabled-domain')
        for code in range(0xa5, 0xc3):
            for endpoint in ('trigger', 'replacement'):
                data = ko.row(code if endpoint == 'trigger' else 4,
                              code if endpoint == 'replacement' else 5)
                t.commands += [tap.linked.memory('rom', 0xd700 + 0x718, data),
                               tap.linked.memory('xram', 0x2400, [0xa5]*10)]
                t.commands += fw.write('_dynamic_keymap_get_key_override_PARM_2', [0,0x24,0])
                t.commands += fw.call('_dynamic_keymap_get_key_override', 0)
                ko.memory_check(t, f'{endpoint}-{code:02x}', 0x2400, data)
        t.map((0,0), 4); t.event((0,0), 1, 100); t.event((0,0), 0, 101)
        done(t)
        # All three directions, including both cross-category directions.
        for trigger, replacement, trig_usage, trig_id, repl_usage, repl_id in (
            (4,0xa8,None,None,0xe2,4), (0xa8,4,0xe2,4,None,None),
            (0xa5,0xa8,0x81,3,0xe2,4), (0xa8,0xa5,0xe2,4,0x81,3)):
            for first in ('override', 'physical'):
              for released_first in ('override', 'physical'):
                t = fixture(f'overlap-{trigger:02x}-{replacement:02x}-{first}-{released_first}', trigger, replacement)
                t.event((0,1),1,90)
                if first == 'physical': t.event((0,2),1,95)
                t.event((0,0),1,100)
                if first == 'override': t.event((0,2),1,105)
                t.output('active', 0, [] if repl_id else [replacement])
                ref(t, 'combined-owners', replacement, 2 if repl_id else 1)
                if released_first == 'override':
                    t.event((0,0),0,110)
                    t.output('physical-survives', 2, [] if repl_id else [replacement])
                    ref(t, 'physical-owner-survives', replacement, 1)
                    t.event((0,2),0,120)
                else:
                    t.event((0,2),0,110)
                    t.output('override-survives', 0, [] if repl_id else [replacement])
                    ref(t, 'override-remains', replacement, 1 if repl_id else 0)
                    t.event((0,0),0,120)
                t.event((0,1),0,130)
                t.output('empty'); ref(t, 'replacement-clean', replacement, 0)
                if trig_id: ref(t, 'trigger-clean', trigger, 0)
                done(t, [[repl_id,repl_usage,0],[repl_id,0,0]] if repl_id else [])
            t = fixture(f'modifier-transition-{trigger:02x}-{replacement:02x}', trigger, replacement)
            t.event((0,0),1,100); t.output('trigger',0, [] if trig_id else [trigger])
            t.event((0,1),1,110); t.output('active-suppressed',0, [] if repl_id else [replacement])
            t.event((0,1),0,120); t.output('trigger-restored',0, [] if trig_id else [trigger])
            t.event((0,0),0,130); t.output('empty')
            ref(t,'trigger-clean',trigger,0); ref(t,'replacement-clean',replacement,0)
            expected = []
            if trig_id: expected += [[trig_id,trig_usage,0],[trig_id,0,0]]
            if repl_id: expected += [[repl_id,repl_usage,0],[repl_id,0,0]]
            if trig_id: expected += [[trig_id,trig_usage,0],[trig_id,0,0]]
            if trig_id and repl_id:
                # The suppressed modifier never reaches the keyboard report.
                # Explicitly probe a separate report pointer after cleanup.
                t.map((0,3), 9)
                t.event((0,3),1,150)
                t.event((0,3),0,151)
            done(t, expected)
            if trig_id and repl_id:
                results[-1]['pass'] &= results[-1]['hid_send_trace'] == [tap.packet(0, 9) + [0]*(t.width-8), [0]*t.width]
            t = fixture(f'clear-{trigger:02x}-{replacement:02x}', trigger, replacement)
            t.event((0,1),1,90); t.event((0,0),1,100)
            t.commands += fw.call('_clear_keyboard'); t.output('clear')
            t.event((0,0),0,110); t.event((0,1),0,111); t.output('late-releases')
            ref(t,'trigger-clean',trigger,0); ref(t,'replacement-clean',replacement,0)
            done(t, [[repl_id,repl_usage,0],[repl_id,0,0]] if repl_id else [])
    payload = {'pass': all(r['pass'] for r in results), 'enabled': enabled,
               'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
               'map_sha256': hashlib.sha256((build / 'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
               's51_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
               'scope': 'Linked C52 simulator; ROM fixtures and observed reports, no hardware or storage durability',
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
