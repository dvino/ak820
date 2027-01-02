#!/usr/bin/env python3
"""Linked C52 generated TT and LLCK ownership regression; offline only."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('tap_emitted', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tap)
physical_spec = importlib.util.spec_from_file_location('physical_model', ROOT / 'tests/ak820_classic_input/run.py')
physical_model = importlib.util.module_from_spec(physical_spec)
physical_spec.loader.exec_module(physical_model)
physical_model.VALID = {tuple(k['matrix']) for k in json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())['layouts']['LAYOUT']['layout']}


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    results = []
    a,b,c,d,td0,td1,physical,mo,lock,key,shift = sorted(physical_model.VALID)[:11]

    def fixture(name, layer=1, toggle=2, term=200, quick=150, code=None):
        t = physical_model.Physical(fw, name, toggle=toggle, quick=quick)
        t.commands += [tap.linked.memory('xram', fw.address('_current') + off, list(value.to_bytes(size, 'little'))) for off,value,size in ((23,toggle,1),(25,quick,2))]
        t.commands += fw.write('_live_tapping', list(term.to_bytes(2, 'little')))
        for pos, value in ((a,4),(b,5),(c,6),(d,20),(td0,0x5700),(td1,0x5701),(physical,0x52c0+layer),(mo,0x5220+layer),(lock,0x7c7b),(key,7),(shift,0xe1)):
            t.map(pos,value)
        code = 0x52c0 + layer if code is None else code
        rows = bytearray(80)
        for index, keys in enumerate(((4,5),(6,20))):
            rows[index*10:index*10+10] = bytes((keys[0],0,keys[1],0,0,0,0,0,code&255,code>>8))
        t.commands += [tap.linked.memory('rom',0xdd58,rows)] + fw.call('_ak820_combo_reload')
        dance = b''.join(x.to_bytes(2,'little') for x in (code,code,code,code,20))
        for slot in range(2):
            t.commands += [tap.linked.memory('rom',0xddc4+10*slot,dance)]
        return t

    def event(t,pos,down,ms):
        t.commands += fw.write('_timer_count',list((ms & 0xffffffff).to_bytes(4,'little')))
        t.event(pos,down,ms & 0xffff)
    def tick(t,ms):
        t.commands += fw.write('_timer_count',list((ms & 0xffffffff).to_bytes(4,'little')))
        t.tick(ms & 0xffff)
    def down(t,owner,ms):
        if owner == 'physical': event(t,physical,1,ms)
        elif owner.startswith('combo'):
            x,y = (a,b) if owner == 'combo0' else (c,d)
            event(t,x,1,ms-1); event(t,y,1,ms)
        else:
            event(t,td0 if owner == 'td0' else td1,1,ms-21); tick(t,ms)
    def up(t,owner,ms):
        if owner == 'physical': event(t,physical,0,ms)
        elif owner.startswith('combo'):
            x,y = (a,b) if owner == 'combo0' else (c,d)
            event(t,x,0,ms-1); event(t,y,0,ms)
        else: event(t,td0 if owner == 'td0' else td1,0,ms)
    def finish(t):
        r=t.run(); r['pass']=r.pop('pass_'); results.append(r)
    def one(t,owner,at,duration=4):
        down(t,owner,at); up(t,owner,at+duration)

    # Physical control proves the threshold and temporary inversion behavior.
    for layer in (1,3):
        mask=1<<layer
        t=fixture(f'physical-l{layer}-toggle',layer)
        down(t,'physical',100); t.check('first-held',layer=mask); up(t,'physical',104); t.check('first-up',layer=0)
        down(t,'physical',150); t.check('second-held',layer=mask); up(t,'physical',154); t.check('toggled',layer=mask)
        down(t,'physical',210); t.check('inverted-held',layer=0); up(t,'physical',214); t.check('restored',layer=mask); finish(t)
    for term,quick,gap,duration in ((100,200,99,4),(100,200,100,4),(200,100,99,4),(200,100,100,4),(100,200,30,100)):
        t=fixture(f'physical-boundary-{term}-{quick}-{gap}-{duration}',1,term=term,quick=quick)
        one(t,'physical',100); one(t,'physical',104+gap,duration)
        t.check('strict-boundary',layer=2 if gap < min(term,quick) and duration < term else 0); finish(t)
    t=fixture('physical-mo-overlap',1,toggle=0)
    event(t,mo,1,80); down(t,'physical',100); t.check('both-held',layer=2)
    up(t,'physical',130); t.check('mo-survives',layer=2); event(t,mo,0,140); t.check('released',layer=0); finish(t)
    if enabled:
        for layer in range(6):
            mask=1<<layer
            for owner in ('combo0','td0'):
                t=fixture(f'{owner}-l{layer}-toggle',layer)
                down(t,owner,100); t.check('first-held',layer=mask); up(t,owner,104); t.check('first-up',layer=0)
                down(t,owner,150); t.check('second-held',layer=mask); up(t,owner,154); t.check('toggled',layer=mask)
                down(t,owner,210); t.check('inverted-held',layer=0); up(t,owner,214); t.check('restored',layer=mask); finish(t)
                for threshold,count in ((0,3),(1,1),(3,2),(3,3)):
                    t=fixture(f'{owner}-l{layer}-threshold-{threshold}-{count}',layer,toggle=threshold)
                    for i in range(count): one(t,owner,100+i*50)
                    t.check('threshold',layer=mask if threshold and threshold==count else 0); finish(t)
                # Elapsed time is from generated release to next generated press.
                for term,quick,gap in ((100,200,99),(100,200,100),(200,100,99),(200,100,100),(200,0,25)):
                    t=fixture(f'{owner}-l{layer}-gap-{term}-{quick}-{gap}',layer,term=term,quick=quick)
                    one(t,owner,100); one(t,owner,104+gap)
                    t.check('strict-gap',layer=mask if gap < min(term,quick) else 0); finish(t)
                for duration in (99,100):
                    t=fixture(f'{owner}-l{layer}-duration-{duration}',layer,term=100)
                    one(t,owner,100); one(t,owner,150,duration)
                    t.check('strict-duration',layer=mask if duration<100 else 0); finish(t)
                t=fixture(f'{owner}-l{layer}-interrupt',layer)
                one(t,owner,100); event(t,key,1,120); event(t,key,0,121); one(t,owner,150)
                t.check('interrupted-series',layer=0); finish(t)
                t=fixture(f'{owner}-l{layer}-mo-overlap',layer,toggle=0)
                event(t,mo,1,80); down(t,owner,100); t.check('independent-mo-remains',layer=mask)
                up(t,owner,130); t.check('mo-survives',layer=mask); event(t,mo,0,140); t.check('all-released',layer=0); finish(t)
                t=fixture(f'{owner}-l{layer}-clear-stale',layer,toggle=0)
                down(t,owner,100); t.commands += fw.call('_clear_keyboard'); t.check('cleared',layer=0)
                event(t,mo,1,120); up(t,owner,130); t.check('stale-release',layer=mask)
                event(t,mo,0,140); t.check('retired',layer=0); finish(t)
            for owner in ('combo0','td0'):
                t=fixture(f'{owner}-l{layer}-physical-tt-overlap',layer,toggle=0)
                down(t,'physical',80); down(t,owner,120); t.check('two-inversions',layer=0)
                up(t,owner,150); t.check('physical-remains',layer=mask)
                up(t,'physical',160); t.check('released',layer=0); finish(t)
            for first,second in (('combo0','combo1'),('td0','td1'),('combo0','td0')):
                t=fixture(f'l{layer}-separate-{first}-{second}',layer)
                one(t,first,100); one(t,second,150); t.check('separate-owners',layer=0); finish(t)
        # Exercise all eight Combo row identities with equal output/target.
        for row in range(8):
            for same in (True, False):
                t=fixture(f'combo-row-{row}-same-{int(same)}',1)
                table=bytearray(80)
                for slot,keys in ((row,(4,5)),((row+1)%8,(6,20))):
                    table[slot*10:slot*10+10]=bytes((keys[0],0,keys[1],0,0,0,0,0,0xc1,0x52))
                t.commands += [tap.linked.memory('rom',0xdd58,table)] + fw.call('_ak820_combo_reload')
                one(t,'combo0',100); one(t,'combo0' if same else 'combo1',150)
                t.check('row-history',layer=2 if same else 0); finish(t)
        # A second slot with a different target must start a fresh history.
        t=fixture('dance-distinct-targets',1)
        code=0x52c2
        data=b''.join(x.to_bytes(2,'little') for x in (code,code,code,code,20))
        t.commands += [tap.linked.memory('rom',0xddce,data)]
        one(t,'td0',100); one(t,'td1',150); t.check('distinct-targets',layer=0); finish(t)
        # LLCK is applied while an independent MO and shift remain held.
        for owner in ('physical','combo0','td0'):
            for kind,code in (('mo',0x5221),('lm',0x5022),('tt',0x52c1)):
                if owner == 'physical' and kind != 'tt': continue
                t=fixture(f'llck-{owner}-{kind}',1,toggle=0,code=code)
                event(t,mo,1,80); event(t,shift,1,81)
                event(t,lock,1,90); event(t,lock,0,91)
                if owner == 'physical': pass
                down(t,owner,110); t.check('unlock-preserves-independent',tap.packet(2),2)
                up(t,owner,140); t.check('release-preserves-independent',tap.packet(2),2)
                event(t,mo,0,150); t.check('mo-released',tap.packet(2),0)
                event(t,shift,0,151); t.check('shift-released',tap.packet(),0); finish(t)
    payload={'pass':all(r['pass'] for r in results),'enabled':bool(enabled),
             'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),
             'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
             's51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),
             'scope':'Linked C52 physical dispatcher and ROM fixtures; no device, transport, durable storage or IRQ timing','tests':results}
    (output/'results.json').write_text(json.dumps(payload,indent=2)+'\n')
    return payload

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True); p.add_argument('--sim',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--enabled',action='store_true')
    args=p.parse_args(); result=run(args.build,args.sim,args.output,args.enabled)
    print('PASS' if result['pass'] else 'FAIL',len(result['tests']),'cases')
    raise SystemExit(0 if result['pass'] else 1)
