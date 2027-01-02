#!/usr/bin/env python3
"""Offline exact-linked-image Vial EXT_TAP edge/delay regression; run from repo root."""
import argparse, hashlib, importlib.util, json, re, sys
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('tap', ROOT / 'tests/ak820_tapping/emitted.py')
tap = importlib.util.module_from_spec(spec); spec.loader.exec_module(tap)

def run(build, sim, output, enabled):
    build, sim, out = (Path(v).resolve() for v in (build, sim, output))
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError('Output must be empty')
    fw=tap.linked.Firmware(build,sim,out)
    if any(0x2600 <= x < 0x2703 or x >= 0xd700 for x in fw.code): raise ValueError('Fixture overlaps image')
    listing=(build/'dce/ak820_settings.rst').read_text()
    matches=re.findall(r'^\s*([0-9A-F]{6})\s+\d+\s+_current:\s*$',listing,re.M)
    if len(matches)!=1: raise ValueError('Settings current allocation ambiguous')
    current=int(matches[0],16)
    cases=[]
    for code in (0x5281,0x7c1e,0x7c73,0x7e01,0x7c10,0x7c11,0x7c70,0x7c71,0x7c72,0x52c1,0x52a1,0x7c58):
      for delay in (0,1,5,20):
        name=f'{code:04x}-{delay}'; t=tap.Trace(fw,name)
        t.commands += [tap.linked.memory('xram',current+10,delay.to_bytes(2,'little'))]
        if code in (0x7c10,0x7c11): t.commands += fw.write('_live_auto',[200,0])
        if code in (0x7c70,0x7c71,0x7c72): t.commands += fw.write('_live_tapping',[200,0])
        t.commands += fw.dump('delay_config','xram',current+10,2)
        if code in (0x7c10,0x7c11,0x7c70,0x7c71,0x7c72):
            target='_live_auto' if code<0x7c70 else '_live_tapping'
            t.commands += fw.dump_symbol('before',target,2)
        if code==0x5281: t.commands += fw.dump_symbol('before','_layer_state',1)
        for number,(label,symbol) in enumerate((('DOWN','_vial_keycode_down'),('DELAY','_mDelaymS'),('UP','_vial_keycode_up')),2):
            address=fw.address(symbol)
            t.commands += [f'break {address:#x}',f'commands {number} "echo @@{label}; dump sfr 0x82 0x83 16; run"']
        t.load_macro([1,5,code&255,code>>8,1,1,0x1d])
        t.commands += ['echo @@BEGIN']+fw.call('_dynamic_keymap_macro_send',0)+['echo @@END']
        if code in (0x7c10,0x7c11,0x7c70,0x7c71,0x7c72): t.commands += fw.dump_symbol('after',target,2)
        if code==0x5281: t.commands += fw.dump_symbol('after','_layer_state',1)
        log,stack=fw.execute(name,t.commands)
        for n,symbol in enumerate(('_vial_keycode_down','_mDelaymS','_vial_keycode_up'),2):
            address=fw.address(symbol)
            if log.count(f'Breakpoint {n} at 0x{address:06x} (cond="")')!=1: raise ValueError('Missing breakpoint '+symbol)
        if fw.extract(log,'delay_config',current+10,2)!=list(delay.to_bytes(2,'little')): raise ValueError('Delay fixture mismatch')
        window=log.split('\n@@BEGIN\n',1)[1].split('\n@@END\n',1)[0]
        pattern=r'@@(DOWN|DELAY|UP)\n0x82\s+([0-9a-f]{2}) ([0-9a-f]{2}) +..\nSimulation started, PC=0x([0-9a-f]{6})'
        events=[(m[1],int(m[2],16)|(int(m[3],16)<<8),int(m[4],16)) for m in re.finditer(pattern,window)]
        if sum(window.count('@@'+x+'\n') for x in ('DOWN','DELAY','UP'))!=len(events): raise ValueError('Incomplete breakpoint observation')
        expected=[('DOWN',code,fw.address('_vial_keycode_down'))]+[('DELAY',1,fw.address('_mDelaymS'))]*delay+[('UP',code,fw.address('_vial_keycode_up'))]
        if len([e for e in events if e[0] == 'DOWN']) != 1 or len([e for e in events if e[0] == 'UP']) != 1: raise ValueError('Ambiguous tap edges')
        first=next(i for i,e in enumerate(events) if e[0]=='DOWN')
        last=next(i for i,e in enumerate(events) if e[0]=='UP')
        tap_events=events[first:last+1]
        # Short Z tap suffix demonstrates interpreter continuation and release.
        # OSM(LCTL) applies its modifier to the following key.
        modifier = 1 if code == 0x52a1 else 0
        suffix=[tap.packet(modifier,0x1d),tap.packet(modifier)]
        hid=[]
        for part in window.split('@@HID\n')[1:]: hid.append(tap.hid_dump(part.splitlines(),0,t.report_address,8)[0])
        state=None
        if code==0x5281:
            state=[fw.extract(log,x,fw.address('_layer_state'),1)[0] for x in ('before','after')]; state_ok=state==[0,2]
        elif code in (0x7c10,0x7c11,0x7c70,0x7c71,0x7c72):
            state=[int.from_bytes(bytes(fw.extract(log,x,fw.address(target),2)),'little') for x in ('before','after')]
            state_ok=state==[200,200 if code==0x7c70 else (205 if code&1 else 195)]
        else: state_ok=True
        completed=f'Stop at 0x002700: (104) Breakpoint' in window
        ok=tap_events==expected and hid[-2:]==suffix and state_ok and completed
        cases.append(dict(name=name,pass_=ok,delay_calls=[v for kind,v,_ in tap_events if kind=='DELAY'],edges=[(k,v) for k,v,_ in events if k!='DELAY'],state=state,suffix_hid=hid[-2:],completed=completed,**stack))
    for c in cases: c['pass']=c.pop('pass_')
    result={'pass':all(c['pass'] for c in cases),'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),'s51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),'scope':'Offline C52, simulated memory fixtures; no physical timing, hardware, storage or USB evidence','tests':cases, 'enabled':bool(enabled), 'physical_device_commands':0, 'hardware_validated':False}
    (out/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'pass':result['pass'],'cases':len(cases),'failed':[c['name'] for c in cases if not c['pass']]}))
    return result['pass']

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('build', 'sim', 'output'):
        parser.add_argument('--' + arg, type=Path, required=True)
    parser.add_argument('--enabled', action='store_true', required=True)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.build, args.sim, args.output, args.enabled) else 1)
