#!/usr/bin/env python3
"""Offline linked C52 generated language controls and encoder sessions."""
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
    a, b, dance, direct, en, ru, toggle_word, probe_key, selector, c, d, off, on, ordinary = sorted(physical_model.VALID)[:14]
    results = []

    def fixture(name, code):
        t = physical_model.Physical(fw, name)
        for pos, value in ((a,4),(b,5),(dance,0x5700),(direct,code),(en,0x7e00),
                           (ru,0x7e01),(toggle_word,0x7c73),(probe_key,0x2f),
                           (selector,0x1e),(c,6),(d,7),(off,0x7c51),(on,0x7c50),(ordinary,8)):
            t.map(pos, value)
        rows = bytearray(80)
        for i, (x,y,out) in enumerate(((4,5,code),(6,7,9))):
            rows[10*i:10*i+10] = bytes((x,0,y,0,0,0,0,0,out&255,out>>8))
        t.commands += [tap.linked.memory('rom',0xdd58,rows)] + fw.call('_ak820_combo_reload')
        t.commands += [tap.linked.memory('rom',0xddc4,b''.join(x.to_bytes(2,'little') for x in (code,code,code,code,20)))]
        return t

    def event(t,pos,down,ms):
        t.commands += fw.write('_timer_count',list((ms & 0xffffffff).to_bytes(4,'little')))
        t.event(pos,down,ms & 0xffff)
    def tick(t,ms):
        t.commands += fw.write('_timer_count',list((ms & 0xffffffff).to_bytes(4,'little')))
        t.tick(ms & 0xffff)
    def physical(t,pos,ms):
        event(t,pos,1,ms); event(t,pos,0,ms+1)
    def down(t,route,at):
        if route == 'physical': event(t,direct,1,at)
        elif route == 'combo': event(t,a,1,at-1); event(t,b,1,at)
        elif route == 'dance': event(t,dance,1,at-21); tick(t,at)
        else: t.encoder(int(route),code_current[0]); event(t,(int(route),0),1,at)
    def up(t,route,at):
        if route == 'physical': event(t,direct,0,at)
        elif route == 'combo': event(t,a,0,at-1); event(t,b,0,at)
        elif route == 'dance': event(t,dance,0,at)
        else: event(t,(int(route),0),0,at)
    def finish(t):
        r=t.run(); r['pass']=r.pop('pass_'); results.append(r)
    def language_probe(t,ms,ru_expected,label):
        # '[' is shifted in RU Caps Word but terminates EN Caps Word.
        event(t,probe_key,1,ms)
        t.check(label,tap.packet(2 if ru_expected else 0,0x2f))
        event(t,probe_key,0,ms+1); t.check(label+'-up',tap.packet(2 if ru_expected else 0))
    def combo_probe(t,ms,expected,label):
        event(t,c,1,ms); event(t,d,1,ms+1)
        t.check(label,tap.packet(0,9) if expected else tap.packet(0,6,7))
        event(t,c,0,ms+2); event(t,d,0,ms+3); t.check(label+'-up',tap.packet())

    code_current=[0]
    # Language selectors act on press for every supported input route.
    routes = ('physical','combo','dance','252','253') if enabled else ('physical','252','253')
    for route in routes:
        for code,initial in ((0x7e00,0),(0x7e00,1),(0x7e01,0),(0x7e01,1),(0x7e02,0),(0x7e02,1)):
            code_current[0]=code
            t=fixture(f'language-{route}-{code:04x}-from-{initial}',code)
            physical(t,ru if initial else en,30); physical(t,toggle_word,40)
            down(t,route,100); up(t,route,110)
            expected = 0 if code==0x7e00 else 1 if code==0x7e01 else 1-initial
            # A change turns Caps Word off; selecting the same language preserves it.
            active = expected == initial
            event(t,ordinary,1,115); t.check('active-after-command',tap.packet(2 if active else 0,8))
            event(t,ordinary,0,116)
            if not active: physical(t,toggle_word,120)
            language_probe(t,150,expected,'language-and-active'); finish(t)
        # Clear followed by a stale release must not select a language.
        code_current[0]=0x7e02
        t=fixture(f'language-{route}-clear-stale-release',0x7e02)
        physical(t,ru,30); down(t,route,100); t.commands += fw.call('_clear_keyboard'); up(t,route,110)
        physical(t,toggle_word,120)
        language_probe(t,150,0,'after-stale-release'); finish(t)

    # Probe the language before releasing the selector, independently of the
    # release test above, so a release-only implementation cannot pass.
    for route in routes:
        for code,initial in ((0x7e00,1),(0x7e01,0),(0x7e02,0),(0x7e02,1)):
            code_current[0]=code
            t=fixture(f'language-on-press-{route}-{code:04x}-{initial}',code)
            physical(t,ru if initial else en,30)
            down(t,route,100)
            physical(t,toggle_word,120)
            expected=0 if code==0x7e00 else 1 if code==0x7e01 else 1-initial
            language_probe(t,150,expected,'before-release')
            up(t,route,160); finish(t)

    # Neighboring values must not alias a supported selector. A real mapped
    # matrix key is included alongside generated and encoder routes.
    for route in routes:
        for code in (0x7dff, 0x7e03):
            code_current[0]=code
            t=fixture(f'unsupported-{route}-{code:04x}',code)
            physical(t,ru,30); down(t,route,100); up(t,route,110)
            physical(t,toggle_word,120)
            language_probe(t,150,True,'unchanged-language'); finish(t)

    # A selector cancels an armed first Shift tap; a subsequent tap must not
    # activate Caps Word. Also check queued Ctrl survives the selector itself.
    for route in routes:
        for code in (0x7e00,0x7e01,0x7e02):
            code_current[0]=code
            t=fixture(f'shift-cancel-{route}-{code:04x}',code)
            t.map(selector,0xe1)
            physical(t,selector,30); down(t,route,100); up(t,route,110)
            physical(t,selector,130)
            event(t,ordinary,1,150); t.check('caps-word-not-armed',tap.packet(0,8))
            event(t,ordinary,0,151); finish(t)
            # Physical Combo operands consume queued oneshots before a Combo
            # output is emitted, so they cannot test selector preservation.
            if route == 'combo': continue
            t=fixture(f'oneshot-preserved-{route}-{code:04x}',code)
            t.map(selector,0x52a1)
            physical(t,selector,30)
            t.check_memory('queued-before','_ak820_oneshot_mods',0,[1])
            down(t,route,100); up(t,route,110)
            t.check_memory('queued-after','_ak820_oneshot_mods',0,[1])
            event(t,ordinary,1,150); t.check('queued-applied',tap.packet(1,8))
            event(t,ordinary,0,151); finish(t)

    for row in (252,253):
        route=str(row)
        code_current[0]=0x7c58
        for base in (100,65520):
            for elapsed in (299,300):
                t=fixture(f'leader-encoder-{row}-{base}-{elapsed}',0x7c58)
                down(t,route,base); up(t,route,base+4)
                event(t,selector,1,base+elapsed)
                t.check_memory('pending','_leader_pending',0,[0 if elapsed==299 else 255])
                t.check('selector',tap.packet() if elapsed==299 else tap.packet(0,0x1e))
                event(t,selector,0,base+elapsed+1); tick(t,base+elapsed+2)
                t.check('released',tap.packet()); finish(t)
        for code,initial,target in ((0x7c50,0,1),(0x7c50,1,1),(0x7c51,1,0),(0x7c51,0,0),(0x7c52,0,1),(0x7c52,1,0)):
            code_current[0]=code
            t=fixture(f'combo-control-encoder-{row}-{code:04x}-{initial}',code)
            if not initial: physical(t,off,30)
            down(t,route,100); event(t,ordinary,1,110); up(t,route,120)
            t.check('release-keeps-owner',tap.packet(0,8)); event(t,ordinary,0,130)
            combo_probe(t,150,target,'state'); finish(t)
        # A pending unmatched Combo input is settled before disabling; its
        # eventual physical release must not revive the cleared owner.
        code_current[0]=0x7c51
        t=fixture(f'combo-control-encoder-{row}-pending-input',0x7c51)
        event(t,c,1,80); down(t,route,100); up(t,route,101)
        t.check('disabled-clears-pending-owner',tap.packet())
        event(t,c,0,110); t.check('pending-stale-release',tap.packet())
        combo_probe(t,150,False,'disabled-after-pending'); finish(t)
        code_current[0]=0x7c52
        t=fixture(f'combo-control-encoder-{row}-clear-stale',0x7c52)
        down(t,route,100); t.commands += fw.call('_clear_keyboard'); up(t,route,110)
        combo_probe(t,150,False,'state-after-clear'); finish(t)
    payload={'pass':all(r['pass'] for r in results),'enabled':bool(enabled),
             'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),
             'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
             's51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),
             'scope':'Offline linked C52 dispatcher with simulator ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence','tests':results}
    (output/'results.json').write_text(json.dumps(payload,indent=2)+'\n')
    return payload

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True); p.add_argument('--sim',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--enabled',action='store_true')
    args=p.parse_args(); result=run(args.build,args.sim,args.output,args.enabled)
    print(json.dumps({'pass':result['pass'],'cases':len(result['tests']),'failed':[r['name'] for r in result['tests'] if not r['pass']]}))
    raise SystemExit(not result['pass'])
