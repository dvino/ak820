#!/usr/bin/env python3
"""Paired linked-C52 XDATA relocation witnesses; simulated peripherals only."""
import importlib.util
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'audits/ak820-vial-selection-20270101'))
import select_actions as selection

emitted = selection.measure.rgb_usb.emitted
config, sha = selection.config, selection.sha


def load_fixture(path):
    spec = importlib.util.spec_from_file_location('xdata_fixture', ROOT / 'qmk-8051-ak820/tests' / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dm = load_fixture('ak820_dynamic_macro/linked.py')
ko = load_fixture('ak820_key_overrides/linked.py')
tap = dm.tap

FIELDS = {
    'ak820_dynamic_macro': {'_dm_down': 1, '_dm_index': 1, '_dm_mods': 1, '_dm_time': 2},
    'ak820_key_override': {'_trigger': 1, '_current_mods': 1, '_current_layer': 1},
    'ak820_tapping': {'_taps': 1, '_oneshot_hold_time': 2, '_recent_time': 2, '_recent_code': 2},
}


def resolve(fw):
    result = {}
    for module, fields in FIELDS.items():
        listing = fw.build / 'dce' / (module + '.rst')
        content = listing.read_text()
        for name, size in fields.items():
            hits = re.findall(r'^\s*([0-9A-F]{6})\s+\d+\s+' + re.escape(name) + r':\s*$', content, re.M)
            if (len(hits) != 1 or fw.address(name) != int(hits[0], 16)
                    or fw.symbol_sizes.get(name) != size or fw.symbol_space(name) != 'xram'):
                raise ValueError(f'{listing}: ambiguous or inconsistent {name}')
            result[name] = int(hits[0], 16)
    return result


def observe(t, stage, names):
    for name in names:
        label = stage + name
        t.commands += t.fw.dump_symbol(label, name, t.fw.symbol_sizes[name])


def collect(t, names, stages):
    row = t.run()
    if not row.get('pass_', row.get('pass', False)):
        raise AssertionError(f"{t.name}: fixture assertions failed: {row['checks']}")
    log = (t.fw.output / (t.name + '.log')).read_text()
    state = {stage: {n: t.fw.extract(log, stage+n, t.fw.address(n), t.fw.symbol_sizes[n])
                     for n in names} for stage in stages}
    return {'state': state, 'hid': row['hid_send_trace'], 'checks': row['checks'],
            'outputs': row.get('outgoing_checks', [])}


def scenarios(fw):
    result = {}
    names = list(FIELDS['ak820_dynamic_macro'])
    t = dm.Trace(fw, 'macro')
    t.time = 0x1200
    t.seed(2)
    t.ctl(0x7c56)
    observe(t, 'start', names)
    t.commands += fw.write('_pending_reports', [1])
    t.step()
    observe(t, 'blocked', names)
    t.commands += fw.write('_pending_reports', [0])
    t.step()
    t.check('down', dm.packet(2, 4))
    observe(t, 'down', names)
    t.commands += fw.call('_clear_keyboard')
    t.check('cancel', dm.packet())
    observe(t, 'cancel', names)
    result['macro'] = collect(t, names, ['start', 'blocked', 'down', 'cancel'])

    names = list(FIELDS['ak820_key_override'])
    t = ko.setup(fw, 'override')
    t.event((0, 0), 1, 0x1234)
    observe(t, 'plain', names)
    t.event((0, 1), 1, 0x1244)
    t.output('replacement', 0, [5])
    observe(t, 'active', names)
    t.event((0, 1), 0, 0x1254)
    t.output('restored', 0, [4])
    observe(t, 'restored', names)
    t.event((0, 0), 0, 0x1264)
    t.output('empty', 0, [])
    observe(t, 'released', names)
    result['override'] = collect(t, names, ['plain', 'active', 'restored', 'released'])

    names = list(FIELDS['ak820_tapping'])
    t = tap.Trace(fw, 'tapping')
    t.map((0, 0), 0x2104)
    t.event((0, 0), 1, 0x1234)
    observe(t, 'firstdown', names)
    t.event((0, 0), 0, 0x1235)
    observe(t, 'firstup', names)
    t.event((0, 0), 1, 0x1245)
    observe(t, 'repeatdown', names)
    t.event((0, 0), 0, 0x1246)
    t.check('released', tap.packet())
    observe(t, 'repeatup', names)
    result['tapping'] = collect(t, names, ['firstdown', 'firstup', 'repeatdown', 'repeatup'])
    t = tap.Trace(fw, 'oneshot')
    t.map((0, 0), 0x52a2)
    t.event((0, 0), 1, 0x1234)
    observe(t, 'press', names)
    t.event((0, 0), 0, 0x1235)
    observe(t, 'release', names)
    t.tick(0x1300)
    observe(t, 'timeout', names)
    result['oneshot'] = collect(t, names, ['press', 'release', 'timeout'])
    return result


def check(control: Path, candidate: Path, sim: Path, output: Path):
    control, candidate, sim, output = map(lambda p: Path(p).resolve(), (control, candidate, sim, output))
    if any(output == p or output.is_relative_to(p) for p in (control, candidate)):
        raise ValueError('Output must be outside input images')
    output.mkdir(parents=True, exist_ok=False)
    pair = [emitted.Firmware(build, sim, output / label) for build, label in ((control, 'control'), (candidate, 'candidate'))]
    addresses = [resolve(fw) for fw in pair]
    rows = [scenarios(fw) for fw in pair]
    state = rows[0]
    macro = state['macro']['state']
    override = state['override']['state']
    tapping = state['tapping']['state']
    oneshot = state['oneshot']['state']
    if not (macro['blocked'] == macro['start'] and macro['down']['_dm_down'] == [4]
            and macro['down']['_dm_mods'] == [2] and macro['cancel']['_dm_down'] == [0]
            and override['active']['_trigger'] == [4] and override['active']['_current_mods'] == [2]
            and tapping['repeatup']['_taps'] == [2]
            and tapping['firstdown']['_recent_code'] == [4, 33]
            and oneshot['press']['_oneshot_hold_time'][0] != oneshot['press']['_oneshot_hold_time'][1]
            and all(a != b for a, b in (macro['down']['_dm_time'], tapping['repeatup']['_recent_time']))):
        raise AssertionError(f'Witness did not exercise expected states: {state}')
    if rows[0] != rows[1]:
        (output / 'mismatch.json').write_bytes(config.canonical({'control': rows[0], 'candidate': rows[1]}))
        raise AssertionError(f'Linked C52 differential mismatch; see {output / "mismatch.json"}')
    summary = {'passed': True, 'level': 'linked C52 simulator with fake peripherals', 'hardware_validated': False,
               'limitation': 'Unknown computed pointer aliases are not proven absent.',
               'images': [sha(fw.image) for fw in pair], 'simulator': sha(sim),
               'addresses': addresses, 'scenarios': list(rows[0])}
    (output / 'results.json').write_bytes(config.canonical({'summary': summary, 'scenarios': rows[0]}))
    return summary
