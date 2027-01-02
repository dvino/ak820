#!/usr/bin/env python3
"""Offline C52 cancellation followed by a second slot; modeled IAP fault separately."""
import argparse, hashlib, importlib.util, json, re, sys, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
tap=load('tap',ROOT/'tests/ak820_tapping/emitted.py')
iap=load('iap',ROOT/'tests/ak820_iap/run.py')
pack=load('pack',ROOT/'util/pack_ak820.py')
def stream(slots):
 return b''.join(bytes(x)+b'\0' for x in slots)+bytes(pack.MACRO_COUNT-len(slots))
def install(f,slots):
 data=stream(slots); n=pack.macro_stream_length(data)
 f.console.command(iap.emitted.memory('rom',pack.NVM_START+pack.MACRO_BUSY_ADDR,[0,n&255,n>>8]))
 f.console.command(iap.emitted.memory('rom',pack.NVM_START+pack.MACRO_ADDR,data[:n]))
 f.call('_ak820_macro_init')
def ownership(f):
 return {'report':f.symbol('_actual_keyboard_report',8),'key4':f.symbol('_key_refs',5)[4], 'key5':f.symbol('_key_refs',6)[5], 'mod1':f.symbol('_owned_mod_refs',2)[1]}
def fault_case(build, sim, out):
 f=iap.Fixture(build,sim,out,'sticky-fault',ie=0x80)
 try:
  header=[0xe6,0xfe,0,1,0x21,0x90]+[0]*31+[4,0x20,8]+[0]*24
  f.console.command(iap.emitted.memory('rom',0xd700,header)); f.call('_eeprom_driver_init'); f.call('_ak820_oneshot_init')
  # Held A and Shift, then OS_ON attempts a write. Following language toggle is a non-storage sentinel.
  install(f,[[1,2,4,1,2,0xe1,1,5,0x5a,0x7c,1,5,2,0x7e,1,3,4,1,3,0xe1],[1,5,2,0x7e]])
  listing=(build/'dce/quantum/process_keycode/process_caps_word.rst').read_text()
  m=re.findall(r'^\s*([0-9A-Fa-f]{6})\s+\d+\s+_caps_word_ru::\s*$',listing,re.M)
  if len(m) != 1: raise ValueError('Ambiguous language bit allocation')
  bit=int(m[0],16); lang=lambda:(f.read('iram',0x20+bit//8,1)[0]>>(bit%8))&1
  before=lang(); f.fault_at=1; f.call('_dynamic_keymap_macro_send',0)
  first=ownership(f); healthy=f.healthy(); count=len(f.operations); after=lang()
  if healthy or count != 1 or before != after or any(first['report']) or first['key4'] or first['mod1']:
   raise ValueError(f'Fault cancellation failed: {first}, {healthy}, {count}, {before}, {after}')
  # A second storage-free invocation tests the sticky fault gate, not recovery. No write requested or retried.
  f.call('_dynamic_keymap_macro_send',1); second=ownership(f); second_lang=lang(); healthy2=f.healthy()
  if healthy2 or len(f.operations) != count or second_lang != after or any(second['report']) or second['key5']:
   raise ValueError(f'Sticky fault gate failed: {second}, {healthy2}, {second_lang}, {after}, {f.operations}')
  return f.finish({'pass':True,'first':first,'second':second,'language_before':before,'language_after':after,'fault_sticky':not healthy2,'operations_before_second':count,'operations_after_second':len(f.operations),'language_after_second':second_lang, 'second_slot':'non-storage language toggle'})
 except: f.close(); raise
def cancel_case(build, sim, out):
 fw=tap.linked.Firmware(build,sim,out); t=tap.Trace(fw,'nkro-then-new-slot')
 # NKRO toggle cancels; B in slot 0 must never appear. Slot 1 pulses C.
 t.load_macro([1,2,4,1,2,0xe1,1,5,0x12,0x70,1,1,5,0]+[1,1,6])
 t.commands += fw.call('_dynamic_keymap_macro_send',0)
 t.check('cancel-empty',tap.packet()); t.check_memory('a-release','_key_refs',4,[0]); t.check_memory('shift-release','_owned_mod_refs',1,[0]); t.check_memory('b-not-held','_key_refs',5,[0])
 t.commands += fw.call('_dynamic_keymap_macro_send',1)
 t.check('second-empty',tap.packet()); t.check_memory('c-release','_key_refs',6,[0])
 r=t.run(); r['pass']=r.pop('pass_'); r['expected_hid_send_trace']=[tap.packet(0,4),tap.packet(2,4),tap.packet(),tap.packet(0,6),tap.packet()]
 r['pass'] &= r['hid_send_trace']==r['expected_hid_send_trace']; return r
def run(build, sim, output, enabled):
 build, sim, out = (Path(v).resolve() for v in (build, sim, output))
 out.mkdir(parents=True, exist_ok=True)
 if any(out.iterdir()): raise ValueError('Output must be empty')
 inputs = {'image_sha256': build/'ajazz_ak820_vial.ihx', 'map_sha256': build/'ajazz_ak820_vial.map', 's51_sha256': sim}
 hashes = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in inputs.items()}
 rows = []
 for name, fn in [('cancel', cancel_case), ('fault', fault_case)]:
  try:
   result = fn(build, sim, out)
   result['name'] = name
  except Exception as exc:
   result = {'pass': False, 'name': name, 'error': str(exc), 'traceback': traceback.format_exc()}
  rows.append(result)
  print(name, 'PASS' if result['pass'] else 'FAIL', result.get('error', ''), flush=True)
 unchanged = all(hashlib.sha256(path.read_bytes()).hexdigest() == hashes[key] for key, path in inputs.items())
 report = dict(hashes, enabled=bool(enabled), pass_=all(row['pass'] for row in rows) and unchanged,
               physical_device_commands=0, hardware_validated=False, tests=rows, inputs_unchanged=unchanged,
               scope='Offline C52 with modeled ROM/IAP and USB-ready state; no physical timing, hardware or USB evidence')
 report['pass'] = report.pop('pass_')
 (out/'results.json').write_text(json.dumps(report, indent=2)+'\n')
 return report['pass']

if __name__ == '__main__':
 parser = argparse.ArgumentParser(description=__doc__)
 for name in ('build', 'sim', 'output'):
  parser.add_argument('--'+name, type=Path, required=True)
 parser.add_argument('--enabled', action='store_true', required=True)
 args = parser.parse_args()
 raise SystemExit(0 if run(args.build, args.sim, args.output, args.enabled) else 1)
