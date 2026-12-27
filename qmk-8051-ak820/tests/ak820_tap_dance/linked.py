#!/usr/bin/env python3
"""Run compact Tap Dance against an existing linked SDCC image; no USB access."""
import argparse, hashlib, importlib.util, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('tap', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tap)

class Trace(tap.Trace):
    def __init__(self, fw, name):
        super().__init__(fw, 'tap-dance-' + name)
        self.map((0, 0), 0x5700)
        self.map((0, 1), 0x5701)
        self.entry(0)
        self.entry(1)
        self.required = []
    def entry(self, index, actions=(4, 5, 6, 7), term=200):
        offset = index * 10
        data = b''.join(v.to_bytes(2, 'little') for v in (*actions, term))
        self.commands += [tap.linked.memory('rom', 0xd700 + 0x6c4 + offset, data)]
    def press(self, time=100, pos=(0, 0)):
        self.event(pos, 1, time)
    def release(self, time=101, pos=(0, 0)):
        self.event(pos, 0, time)
    def short(self, time=100, pos=(0, 0)):
        self.press(time, pos)
        self.release(time + 1, pos)
    def require(self, *reports):
        self.required.extend(reports)
    def result(self):
        r = self.run()
        r['required_hid_packets'] = self.required
        r['pass'] = r.pop('pass_') and all(p in r['hid_send_trace'] for p in self.required)
        return r

def cases(fw):
    t = Trace(fw, 'mouse-wheel-hold')
    t.entry(0, (4, 0xdc, 6, 7))
    t.press(100); t.tick(301)
    t.check_memory('wheel-down', '_directions', 0, [128])
    t.release(310)
    t.check_memory('wheel-up', '_directions', 0, [0])
    yield t.result()
    # The third press emits all three singles immediately, even when held.
    for count, finish in ((3, False), (3, True), (4, False), (7, True)):
        t = Trace(fw, f'consecutive-{count}-finish-{finish}')
        for i in range(count - 1):
            t.short(100 + i * 10)
        t.press(90 + count * 10)
        t.check('last-press', tap.packet())
        if finish:
            t.tick(400); t.release(401)
            t.check('no-hold', tap.packet())
            t.short(420); t.tick(621)
        r = t.result()
        packets = r['hid_send_trace']
        r['expected_singles'] = count + int(finish)
        r['pass'] &= packets.count(tap.packet(0, 4)) == count + int(finish)
        r['pass'] &= not any(p[2] in (5, 6, 7) for p in packets)
        yield r
    t = Trace(fw, 'triple-remap-before-release')
    t.short(); t.short(110); t.press(120); t.tick(321)
    t.map((0, 0), 8); t.release(330); t.check('cached-release', tap.packet())
    t.press(340); t.check('new-key', tap.packet(0, 8))
    t.release(350); t.check('new-release', tap.packet())
    r = t.result()
    r['pass'] &= r['hid_send_trace'].count(tap.packet(0, 4)) == 3
    yield r
    t = Trace(fw, 'triple-reuse-interrupted-slot')
    t.map((0, 1), 0x5700); t.short(); t.short(110); t.press(120)
    t.press(140, (0, 1)); t.tick(341); t.check('new-hold', tap.packet(0, 5))
    t.release(350); t.check('stale-release', tap.packet(0, 5))
    t.release(360, (0, 1)); t.check('released', tap.packet())
    r = t.result()
    r['pass'] &= r['hid_send_trace'].count(tap.packet(0, 4)) == 3
    yield r
    for start, term in ((100, 0), (100, 1), (100, 200), (65520, 200),
                        (65535, 255), (65535, 256), (50000, 32767)):
        t = Trace(fw, f'term-{term}-start-{start}')
        t.entry(0, term=term)
        t.press(start); t.tick((start + term) & 65535)
        t.check('still-open', tap.packet())
        t.tick((start + term + 1) & 65535); t.check('hold-start', tap.packet(0, 5))
        t.release((start + term + 2) & 65535); t.check('released', tap.packet())
        yield t.result()
    for code, mods in ((0x5221, 0), (0x5022, 2)):
        t = Trace(fw, f'layer-hold-{code:04x}')
        t.entry(0, (4, code, 6, 7))
        t.map((0, 2), 5); t.map((0, 2), 9, 1)
        t.press(); t.tick(301); t.check('layer-down', tap.packet(mods), 2)
        t.press(310, (0, 2)); t.check('target-down', tap.packet(mods, 9), 2)
        t.release(320); t.check('layer-retired', tap.packet(0, 9), 0)
        t.release(330, (0, 2)); t.check('released', tap.packet(), 0)
        yield t.result()
    for code in (0x5201, 0x5261, 0x5241):
        t = Trace(fw, f'layer-tap-{code:04x}')
        t.entry(0, (code, 5, 6, 7)); t.short(); t.tick(310)
        t.check_memory('layer-selected', '_default_layer_state' if code == 0x5241 else '_layer_state', 0, [2])
        yield t.result()
    t = Trace(fw, 'media-tap')
    t.capture_extra(); t.entry(0, (0xa8, 5, 6, 7)); t.short(); t.tick(310)
    r = t.result()
    r['expected_extra_callback_trace'] = [[4, 0xe2, 0], [4, 0, 0]]
    r['pass'] &= r['extra_callback_trace'] == r['expected_extra_callback_trace']
    yield r
    t=Trace(fw,'single');t.short();t.check('deferred',tap.packet());t.tick(301);t.check('released',tap.packet());t.require(tap.packet(0,4));yield t.result()
    t=Trace(fw,'hold');t.press();t.tick(301);t.check('held',tap.packet(0,5));t.release(301);t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'double');t.short();t.short(120);t.tick(321);t.check('released',tap.packet());t.require(tap.packet(0,6));yield t.result()
    t=Trace(fw,'tap-hold');t.short();t.press(120);t.tick(321);t.check('held',tap.packet(0,7));t.release(321);t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'empty-hold');t.entry(0,(4,0,6,7));t.press();t.tick(301);t.check('tap-held',tap.packet(0,4));t.release(301);t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'empty-double');t.entry(0,(4,5,0,7));t.short();t.short(120);t.tick(321);t.check('released',tap.packet());r=t.result();r['pass'] &= r['hid_send_trace'].count(tap.packet(0,4))==2;yield r
    t=Trace(fw,'empty-tap-hold');t.entry(0,(4,5,6,0));t.short();t.press(120);t.tick(321);t.check('held',tap.packet(0,5));t.require(tap.packet(0,4));t.release(321);t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'interrupt');t.map((0,2),8);t.press();t.press(120,(0,2));t.check('both',tap.packet(0,4,8));t.release(121);t.check('ordinary-survives',[0,0,0,8,0,0,0,0]);t.release(122,(0,2));t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'overlapping-holds');t.press();t.tick(301);t.press(301,(0,1));t.tick(502);t.check('same-key-two-owners',tap.packet(0,5));t.release(502);t.check('other-owner-survives',tap.packet(0,5));t.release(503,(0,1));t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'physical-owner');t.map((0,2),5);t.press(90,(0,2));t.press();t.tick(301);t.release(301);t.check('physical-survives',tap.packet(0,5));t.release(302,(0,2));t.check('released',tap.packet());yield t.result()
    t=Trace(fw,'duplicate-entry-source');t.map((0,1),0x5700);t.press();t.tick(301);t.press(301,(0,1));t.release(302,(0,1));t.check('original-survives',tap.packet(0,5));t.release(303);t.check('released',tap.packet());yield t.result()
    # A rejected press stays blocked even if the owner goes away and the
    # rejected source is remapped before its physical release.
    for code in (0x5700, 0x57ff):
        t = Trace(fw, 'rejected-remap-' + hex(code))
        other = (0, 1)
        t.map(other, code)
        t.press()
        t.tick(301)
        t.press(301, other)
        t.check('owner-still-held', tap.packet(0, 5))
        t.release(302)
        t.map(other, 8)
        t.press(303, other)
        t.check('duplicate-blocked', tap.packet())
        t.release(304, other)
        t.press(305, other)
        t.check('fresh-down', tap.packet(0, 8))
        t.release(306, other)
        t.check('fresh-up', tap.packet())
        yield t.result()
    for unlock in (False,True):
        t=Trace(fw,'cancel-unlock' if unlock else 'cancel-clear');t.press();t.tick(301);t.commands += tap.vial(fw,6) if unlock else fw.call('_clear_keyboard');t.check('cleared',tap.packet());t.press(301);t.check('duplicate-blocked',tap.packet());
        if unlock:t.commands += tap.vial(fw,8)
        t.release(302);t.short(310);t.tick(511);t.check('fresh-released',tap.packet());t.require(tap.packet(0,4));yield t.result()
    t=Trace(fw,'timer-wrap');t.short(65520);t.tick(185);t.check('released',tap.packet());t.require(tap.packet(0,4));yield t.result()
    t=Trace(fw,'oneshot');t.map((0,2),0x52a1);t.short(80,(0,2));t.short();t.tick(301);t.check('released',tap.packet());t.require(tap.packet(1,4));yield t.result()
    t=Trace(fw,'repeat');t.map((0,2),0x7c79);t.short();t.tick(301);t.press(301,(0,2));t.check('repeat-held',tap.packet(0,4));t.release(302,(0,2));t.check('repeat-released',tap.packet());yield t.result()
    # A held layer disappears while this source is released between taps.
    # Base-layer replacement must receive its own release after the old tap.
    for replacement in (8,0x5701):
        t=Trace(fw,'layer-remap-'+hex(replacement));t.map((0,0),replacement);t.map((0,0),0x5700,1);t.map((0,2),0x5221);t.press(80,(0,2));t.short();t.release(110,(0,2));t.press(120);t.require(tap.packet(0,4));
        if replacement==8:t.check('new-ordinary-down',tap.packet(0,8));t.release(121)
        else:t.tick(321);t.check('new-dance-hold',tap.packet(0,5));t.release(321)
        t.check('new-mapping-released',tap.packet());yield t.result()
    for index in (6,7):
        t=Trace(fw,'last-entry-'+str(index));t.entry(index,(8,9,10,11));t.map((0,0),0x5700+index);t.short();t.tick(301);t.check('released',tap.packet());t.require(tap.packet(0,8));yield t.result()
    for row in (253, 252):
        for turns, usage in ((1, 4), (2, 6)):
            t = Trace(fw, f'encoder-{row}-{turns}')
            t.commands += [tap.linked.memory('rom', 0xdd40, [0x57, 0, 0x57, 0])]
            for i in range(turns):
                t.short(100 + i * 50, (row, 0))
            t.check('pending', tap.packet())
            t.tick(400); t.check('released', tap.packet())
            r = t.result()
            r['pass'] &= r['hid_send_trace'] == [tap.packet(0, usage), tap.packet()]
            yield r


def auto_shift_case(fw):
    t=Trace(fw,'auto-shift-interrupt');t.commands+=fw.write('_as_flags',[33]);t.map((0,2),8);t.short();t.press(110,(0,2));t.require(tap.packet(0,4));t.check('ordinary-pending',tap.packet());t.tick(285);t.check('ordinary-shifted',tap.packet(2,8));t.release(286,(0,2));t.check('released',tap.packet());return t.result()

def grave_escape_case(fw):
    t=Trace(fw,'grave-escape-interrupt');t.map((0,2),0x7c16);t.press();t.press(120,(0,2));t.check('dance-and-escape',tap.packet(0,4,41));t.release(121);t.check('escape-survives',[0,0,0,41,0,0,0,0]);t.release(122,(0,2));t.check('released',tap.packet());return t.result()

def mouse_case(fw):
    fw.symbols['_mouse_snapshot']=fw.address('_input_snapshot')+(40 if fw.compiled_feature('nkro') else 8)
    fw.symbol_spaces['_mouse_snapshot']=fw.symbol_space('_input_snapshot')
    t=Trace(fw,'mouse-button-interrupt');t.map((0,2),0xd1);t.press();t.press(120,(0,2));t.check('dance-held',tap.packet(0,4));t.check_memory('mouse-down','_mouse_snapshot',0,[2,1,0,0,0,0]);t.release(121);t.check('dance-released',tap.packet());t.check_memory('mouse-still-down','_mouse_snapshot',0,[2,1,0,0,0,0]);t.release(122,(0,2));t.check_memory('mouse-up','_mouse_snapshot',0,[2,0,0,0,0,0]);return t.result()

def ctrl_gui_case(fw):
    t=Trace(fw,'ctrl-gui-switch-held');t.entry(0,(4,0xe0,6,7));t.map((0,2),0x701b);t.press();t.tick(301);t.check('ctrl-held',tap.packet(1));t.press(301,(0,2));t.check('gui-after-swap',tap.packet(8));t.release(302,(0,2));t.release(303);t.check('released',tap.packet());return t.result()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-dir',type=Path,required=True)
    p.add_argument('--s51',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args()
    fw=tap.linked.Firmware(a.build_dir.resolve(),a.s51.resolve(),a.output_dir.resolve())
    if any(0x2600<=address<0x2703 or address>=0xd700 for address in fw.code):
        raise ValueError('Image overlaps simulator trampoline or NVM fixture')
    tests=list(cases(fw))
    if '_process_grave_esc' in fw.symbols:
        tests.append(grave_escape_case(fw))
    if '_mousekey_on' in fw.symbols:
        tests.append(mouse_case(fw))
    report=json.loads((a.build_dir / 'build-report.json').read_text())
    if 'ctrl-gui-swap' in report['configuration']['optional_features']:
        tests.append(ctrl_gui_case(fw))
    if '_ak820_autoshift_process' in fw.symbols:
        as_fw=tap.linked.Firmware(a.build_dir.resolve(),a.s51.resolve(),a.output_dir.resolve(),auto_shift=True)
        tests.append(auto_shift_case(as_fw))
    r={'pass':all(t['pass'] for t in tests),'tests':tests,'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'hardware_validated':False,'limits':'Exact linked CPU with simulated ROM/USB-ready fixtures. No physical timing, USB transfer, NVM persistence, power-loss or interrupt overlap proof.'}
    (fw.output/'results.json').write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps({'pass':r['pass'],'tests':len(tests),'failed':[t['name'] for t in tests if not t['pass']],'peak_sp':max(t['peak_sp'] for t in tests)},indent=2))
    return 0 if r['pass'] else 1
if __name__=='__main__':raise SystemExit(main())
