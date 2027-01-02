#!/usr/bin/env python3
"""Offline linked C52 generated Combo session controls; no device access."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('physical_model', ROOT / 'tests/ak820_classic_input/run.py')
physical_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical_model)
tap = physical_model.emitted
physical_model.VALID = {tuple(k['matrix']) for k in json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())['layouts']['LAYOUT']['layout']}


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError('Choose an empty output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    a,b,c,d,td,ctrl,on,off,key = sorted(physical_model.VALID)[:9]
    results = []

    def fixture(name, code):
        t = physical_model.Physical(fw, name)
        for pos, value in ((a,4),(b,5),(c,6),(d,7),(td,0x5700),(ctrl,code),(on,0x7c50),(off,0x7c51),(key,8)):
            t.map(pos, value)
        rows = bytearray(80)
        for i, (x,y,out) in enumerate(((4,5,code),(6,7,9))):
            rows[10*i:10*i+10] = bytes((x,0,y,0,0,0,0,0,out&255,out>>8))
        t.commands += [tap.linked.memory('rom',0xdd58,rows)] + fw.call('_ak820_combo_reload')
        dance = b''.join(x.to_bytes(2,'little') for x in (code,code,code,code,20))
        t.commands += [tap.linked.memory('rom',0xddc4,dance)]
        return t

    def event(t,pos,down,ms):
        t.commands += fw.write('_timer_count',list(ms.to_bytes(4,'little')))
        t.event(pos,down,ms & 0xffff)
    def tick(t,ms):
        t.commands += fw.write('_timer_count',list(ms.to_bytes(4,'little')))
        t.tick(ms & 0xffff)
    def press(t,route,ms):
        if route == 'physical': event(t,ctrl,1,ms)
        elif route == 'combo': event(t,a,1,ms-1); event(t,b,1,ms)
        else: event(t,td,1,ms-21); tick(t,ms)
    def release(t,route,ms):
        if route == 'physical': event(t,ctrl,0,ms)
        elif route == 'combo': event(t,a,0,ms-1); event(t,b,0,ms)
        else: event(t,td,0,ms)
    def physical(t,pos,ms):
        event(t,pos,1,ms); event(t,pos,0,ms+1)
    def probe(t,ms,is_on,label):
        event(t,c,1,ms); event(t,d,1,ms+1)
        t.check(label,tap.packet(0,9) if is_on else tap.packet(0,6,7))
        event(t,c,0,ms+2); event(t,d,0,ms+3)
        t.check(label+'-released',tap.packet())
    def finish(t):
        r=t.run(); r['pass']=r.pop('pass_'); results.append(r)

    routes = ('physical','dance','combo') if enabled else ('physical',)
    for route in routes:
        for code,initial,target in ((0x7c50,0,1),(0x7c50,1,1),(0x7c51,1,0),(0x7c52,1,0),(0x7c52,0,1)):
            # A generated Combo cannot fire while Combos are disabled.
            if route == 'combo' and not initial:
                continue
            t=fixture(f'{route}-{code:04x}-from-{initial}',code)
            if not initial: physical(t,off,30)
            press(t,route,100)
            # A separate key is held after the command press. Release of a
            # toggle must not run the action again or clear that owner.
            event(t,key,1,110); t.check('owner-after-command',tap.packet(0,8))
            release(t,route,120); t.check('release-is-inert',tap.packet(0,8))
            event(t,key,0,130); t.check('owner-release',tap.packet())
            probe(t,150,target,'probe-after-release')
            finish(t)
        # State changes cancel pre-existing owners. Same-state ON must not.
        for code,changed in ((0x7c50,False),(0x7c51,True),(0x7c52,True)):
            t=fixture(f'{route}-{code:04x}-held-owner',code)
            event(t,key,1,60); t.check('held-before',tap.packet(0,8))
            press(t,route,100)
            t.check('owner-after-press',tap.packet() if changed else tap.packet(0,8))
            release(t,route,110)
            t.check('owner-after-release',tap.packet() if changed else tap.packet(0,8))
            event(t,key,0,120); t.check('stale-owner-release',tap.packet())
            if changed:
                physical(t,on,130); probe(t,150,True,'physical-reenable')
            finish(t)
        # Clear after a generated held press must cancel its pending release.
        t=fixture(f'{route}-clear-cancels-release',0x7c52)
        press(t,route,100); t.commands += fw.call('_clear_keyboard')
        event(t,key,1,110); release(t,route,120)
        t.check('clear-stale-release',tap.packet(0,8)); event(t,key,0,130)
        probe(t,150,False,'state-after-clear'); finish(t)
    if enabled:
        # Disable while an ordinary Combo output is held, then release the
        # old pair after re-enabling; it must not resurrect its output.
        for restore in ('physical','dance'):
            t=fixture(f'held-combo-disable-{restore}-reenable',0x7c50)
            event(t,c,1,60); event(t,d,1,61); t.check('combo-held',tap.packet(0,9))
            physical(t,off,80); t.check('disabled-clears',tap.packet())
            press(t,restore,100); release(t,restore,105)
            event(t,c,0,110); event(t,d,0,111); t.check('old-release-inert',tap.packet())
            probe(t,150,True,'reenabled-probe'); finish(t)
    if enabled:
        # A short winner remains pending while a four-key candidate is viable.
        # C is already buffered but has not reached the keyboard report.
        x,y = sorted(physical_model.VALID)[9:11]
        for command in (9, 0x7c51, 0x7c52):
            t=fixture(f'prefix-buffered-suffix-{command:04x}', command)
            t.map(x,10); t.map(y,11)
            rows=bytearray(80)
            for i, words in enumerate(((4,5,0,0,command), (4,5,6,7,13), (10,11,0,0,12))):
                rows[10*i:10*i+10]=b''.join(v.to_bytes(2,'little') for v in words)
            t.commands += [tap.linked.memory('rom',0xdd58,rows)] + fw.call('_ak820_combo_reload')
            for i,pos in enumerate((a,b,c)):
                event(t,pos,1,100+i)
            t.check('suffix-not-yet-reported',tap.packet())
            tick(t,140)
            t.check('after-callback',tap.packet(0,9,6) if command == 9 else tap.packet())
            event(t,c,0,150); event(t,b,0,151); event(t,a,0,152)
            t.check('late-releases',tap.packet())
            # Probe the new state with an independent pair.
            event(t,x,1,170); event(t,y,1,171)
            t.check('state-after-callback',tap.packet(0,12) if command == 9 else tap.packet(0,10,11))
            event(t,x,0,172); event(t,y,0,173)
            t.check('probe-released',tap.packet())
            if command != 9:
                physical(t,on,190)
            # Reuse the exact prefix and suffix after the late releases.
            for i,pos in enumerate((a,b,c)):
                event(t,pos,1,210+i)
            t.check('reuse-pending',tap.packet())
            tick(t,250)
            t.check('reuse-settled',tap.packet(0,9,6) if command == 9 else tap.packet())
            event(t,c,0,260); event(t,b,0,261); event(t,a,0,262)
            t.check('reuse-released',tap.packet())
            r=t.run()
            # Check every report, including transient sends during settlement.
            trace=r['hid_send_trace']
            if command == 9:
                expected=[tap.packet(0,9),tap.packet(0,9,6),tap.packet(0,9),tap.packet(),
                          tap.packet(0,12),tap.packet(),tap.packet(0,9),tap.packet(0,9,6),tap.packet(0,9),tap.packet()]
                r['expected_hid_send_trace']=expected
                r['pass_'] &= trace == expected
            else:
                r['suffix_usage_never_reported']=all(6 not in report[2:] for report in trace)
                r['pass_'] &= r['suffix_usage_never_reported']
            r['pass']=r.pop('pass_'); results.append(r)

        # A generated same-state OFF must leave an unrelated owner intact.
        t=fixture('dance-off-while-disabled-held-owner',0x7c51)
        physical(t,off,30)
        event(t,key,1,60); t.check('owner-before',tap.packet(0,8))
        press(t,'dance',100); t.check('owner-after-callback',tap.packet(0,8))
        release(t,'dance',110); t.check('owner-after-late-release',tap.packet(0,8))
        event(t,key,0,120); t.check('owner-released',tap.packet())
        probe(t,150,False,'still-disabled'); finish(t)
    payload={'pass':all(r['pass'] for r in results),'enabled':bool(enabled),
             'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),
             'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
             's51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),
             'scope':'Offline linked C52 physical dispatcher and simulator ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence', 'tests':results}
    (output/'results.json').write_text(json.dumps(payload,indent=2)+'\n')
    return payload

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True); p.add_argument('--sim',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--enabled',action='store_true')
    args=p.parse_args(); result=run(args.build,args.sim,args.output,args.enabled)
    print(json.dumps({'pass':result['pass'],'cases':len(result['tests']),'failed':[r['name'] for r in result['tests'] if not r['pass']]}))
    raise SystemExit(not result['pass'])
