#!/usr/bin/env python3
"""Offline linked C52 overlap and wrap regressions; no device access."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('emitted', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec); spec.loader.exec_module(tap)


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists(): raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code): raise ValueError('Image overlaps fixture')
    valid = sorted(tuple(k['matrix']) for k in json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())['layouts']['LAYOUT']['layout'])
    a,b,c,d,td0,td1,physical,mo,key = valid[:9]
    results = []
    def fixture(name, code=0x52c1, toggle=0, term=200, quick=150, dance=None):
        t=tap.Trace(fw,name)
        t.commands += fw.write('_os_disabled',[0]) + fw.write('_live_tapping',list(term.to_bytes(2,'little')))
        for off,val,size in ((18,500,2),(22,toggle,1),(23,toggle,1),(25,quick,2)):
            t.commands += [tap.linked.memory('xram',fw.address('_current')+off,list(val.to_bytes(size,'little')))]
        for pos,val in ((a,4),(b,5),(c,6),(d,20),(td0,0x5700),(td1,0x5701),(physical,code),(mo,0x5221),(key,7)):
            t.map(pos,val)
        rows=bytearray(80)
        for i,keys in enumerate(((4,5),(6,20))): rows[i*10:i*10+10]=bytes((*sum(([v,0] for v in keys),[]),0,0,0,0,code&255,code>>8))
        t.commands += [tap.linked.memory('rom',0xdd58,rows)] + fw.call('_ak820_combo_reload')
        vals = dance or (code,code,code,code)
        data=b''.join(x.to_bytes(2,'little') for x in (*vals,20))
        for i in range(2): t.commands += [tap.linked.memory('rom',0xddc4+10*i,data)]
        return t
    def event(t,pos,pressed,ms):
        ms &= 0xffffffff
        t.commands += fw.write('_timer_count',list(ms.to_bytes(4,'little'))); t.event(pos,pressed,ms&65535)
    def tick(t,ms):
        ms &= 0xffffffff
        t.commands += fw.write('_timer_count',list(ms.to_bytes(4,'little'))); t.tick(ms&65535); t.commands += fw.call('_ak820_oneshot_tick')
    def down(t,owner,ms):
        if owner=='physical': event(t,physical,1,ms)
        elif owner=='physical2': event(t,c,1,ms)
        elif owner.startswith('combo'):
            x,y=(a,b) if owner=='combo0' else (c,d); event(t,x,1,ms-1); event(t,y,1,ms)
        else: event(t,td0 if owner=='td0' else td1,1,ms-21); tick(t,ms)
    def up(t,owner,ms):
        if owner=='physical': event(t,physical,0,ms)
        elif owner=='physical2': event(t,c,0,ms)
        elif owner.startswith('combo'):
            x,y=(a,b) if owner=='combo0' else (c,d); event(t,x,0,ms-1); event(t,y,0,ms)
        else: event(t,td0 if owner=='td0' else td1,0,ms)
    def finish(t):
        r=t.run(); r['pass']=r.pop('pass_'); results.append(r)
    if enabled:
        for first,second in (('combo0','combo1'),('td0','td1'),('combo0','td0'),('physical','physical2')):
            for physical_held in ((False,) if first == 'physical' else (False,True)):
                for reverse in (False,True):
                    for threshold in (0,1,2):
                        t=fixture(f'overlap-{first}-{second}-p{physical_held}-r{reverse}-n{threshold}',toggle=threshold)
                        if first == 'physical': t.map(c,0x52c1)
                        if physical_held: down(t,'physical',50)
                        down(t,first,100); down(t,second,140)
                        # TT owners invert the layer; do not infer tap counts on interruption.
                        if first == 'combo0' and second == 'combo1':
                            t.check('single-combo-owner', tap.packet(0, 6, 20), layer=0 if physical_held else 2)
                        else:
                            t.check('held-parity',layer=2 if physical_held else 0)
                        order=(second,first) if reverse else (first,second)
                        up(t,order[0],180)
                        if threshold != 1:
                            if first == 'combo0' and second == 'combo1':
                                remaining_layer = (0 if physical_held else 2) if reverse else (2 if physical_held else 0)
                                t.check('one-remains', tap.packet() if reverse else tap.packet(0, 6, 20), layer=remaining_layer)
                            else:
                                t.check('one-remains',layer=0 if physical_held else 2)
                        up(t,order[1],220)
                        if first == 'combo0' and second == 'combo1': t.check('ordinary-keys-released', tap.packet())
                        if physical_held:
                            if threshold != 1: t.check('physical-remains',layer=2)
                            up(t,'physical',260)
                        # threshold 0 makes the final state unambiguous.
                        if threshold==0: t.check('all-released',layer=0)
                        finish(t)
        for code,kind in ((0x52c1,'tt'),(0x5281,'osl'),(0x52a2,'osm')):
            for term,quick,gap in ((100,200,99),(100,200,100),(200,100,99),(200,100,100)):
                for duration in (4,):
                    t=fixture(f'wrap-{kind}-term{term}-quick{quick}-gap{gap}',code,toggle=2,term=term,quick=quick)
                    start=0xffffffb0
                    down(t,'combo0',start); up(t,'combo0',start+duration)
                    down(t,'combo0',start+duration+gap); up(t,'combo0',start+duration+gap+duration)
                    if kind=='tt': t.check('strict-gap',layer=2 if gap<min(term,quick) else 0)
                    elif kind=='osl': tick(t,start+duration+gap+duration+501); t.check('strict-gap-lock',layer=2 if gap<min(term,quick) else 0)
                    else:
                        tick(t,start+duration+gap+duration+501); t.check('strict-gap-lock',tap.packet(2 if gap<min(term,quick) else 0))
                    finish(t)
        for code,kind in ((0x52c1,'tt'),(0x5281,'osl'),(0x52a2,'osm')):
            for duration in (99,100):
                t=fixture(f'wrap-{kind}-duration{duration}',code,toggle=2,term=100,quick=150)
                start=0xffffffb0
                down(t,'combo0',start); up(t,'combo0',start+4)
                down(t,'combo0',start+30); up(t,'combo0',start+30+duration)
                if kind=='tt': t.check('strict-duration',layer=2 if duration<100 else 0)
                else:
                    tick(t,start+30+duration+501)
                    if kind=='osl': t.check('strict-duration',layer=2 if duration<100 else 0)
                    else: t.check('strict-duration',tap.packet(2 if duration<100 else 0))
                finish(t)
        for code,kind in ((0x52c1,'tt'),(0x7c77,'tri')):
            for owner in ('combo0','td0'):
                t=fixture(f'clear-stale-{kind}-{owner}',code)
                down(t,owner,100); t.check('held',layer=2)
                t.commands += fw.call('_clear_keyboard'); t.check('cleared',layer=0)
                event(t,mo,1,150); up(t,owner,180); t.check('independent-owner',layer=2)
                event(t,mo,0,190); t.check('released',layer=0); finish(t)
        # Same slot changes output between gestures, through its actual ROM fixture.
        for target in (0x5221,0x7c77,0x5022):
            for cancel in (False,True):
                t=fixture(f'slot-osm-to-{target:04x}-clear{cancel}',0x52a2)
                down(t,'td0',100); t.check('osm-held',tap.packet(2))
                if cancel: t.commands += fw.call('_clear_keyboard')
                up(t,'td0',140)
                if not cancel: t.commands += fw.call('_clear_keyboard')
                data=b''.join(x.to_bytes(2,'little') for x in (target,target,target,target,20))
                t.commands += [tap.linked.memory('rom',0xddc4,data)]
                down(t,'td0',200); t.check('new-target',layer=2)
                up(t,'td0',240); t.check('new-retired',layer=0); finish(t)
    payload={'pass':all(r['pass'] for r in results),'enabled':bool(enabled),'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),'s51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),'scope':'Linked C52 CPU dispatcher and ROM fixtures; no hardware, transport, durable storage or IRQ timing','tests':results}
    (output/'results.json').write_text(json.dumps(payload,indent=2)+'\n'); return payload

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('build','sim','output'): p.add_argument('--'+arg,type=Path,required=True)
    p.add_argument('--enabled',action='store_true'); a=p.parse_args()
    r=run(a.build,a.sim,a.output,a.enabled); print('PASS' if r['pass'] else 'FAIL',len(r['tests']),'cases'); raise SystemExit(0 if r['pass'] else 1)
