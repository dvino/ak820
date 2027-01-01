#!/usr/bin/env python3
"""Compare the production layer dispatcher with its portable body on s51.

This isolated CPU test stubs all callbacks and makes no hardware access.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--sdcc', type=Path, required=True)
p.add_argument('--s51', '--simulator', dest='s51', type=Path, required=True)
p.add_argument('--output-dir', type=Path, required=True)
a = p.parse_args()
a.output_dir.mkdir(parents=True, exist_ok=True)
out = a.output_dir.resolve()
source_path = ROOT / 'keyboards/ajazz/ak820/ak820_tapping.c'
source = source_path.read_text()
start = source.index('void ak820_gesture_control(uint8_t key) __naked')
end = source.index('\n#endif\n#endif', start)
assembly, portable = source[start:end].split('\n#else\n')
portable = portable[portable.index('static ak820_predicate_t layers('):].replace(' layers(', ' reference_layers(', 1)
head = r'''
#include <stdint.h>
#include <stdbool.h>
#define OS_ON 0x7c5a
#define OS_OFF 0x7c5b
#define OS_TOGG 0x7c5c
#define QK_LAYER_LOCK 0x7c7b
#define QK_LAYER_MOD 0x5000
#define QK_TO 0x5200
#define QK_PERSISTENT_DEF_LAYER_MAX 0x52ff
#define MAX_LAYER 6
#define SOURCE_BLOCKED 2
#define NONE 255
typedef __bit ak820_predicate_t;
__xdata uint8_t layer_state, ak820_locked, ak820_tt_held, ak820_os_layer;
__xdata uint8_t ak820_source_state[256], os_layer_source, recent, taps;
__xdata uint32_t os_layer_time;
__bit os_layer_used, os_layer_locked, os_disabled;
__xdata uint8_t effects[8];
static void ak820_layer_refresh(void) { ++effects[0]; }
static void clear_os_layer(void) { ak820_os_layer=0; os_layer_source=NONE; os_layer_locked=0; ak820_layer_refresh(); }
static void set_oneshot(bool disabled) { ++effects[1]; effects[2]=disabled; os_disabled=disabled; }
static void save_default_layer(uint8_t mask) { ++effects[3]; effects[4]=mask; }
static void layer_and(uint8_t mask) { ++effects[5]; ak820_locked &= mask; layer_state &= mask; }
static void layer_or(uint8_t mask) { ++effects[6]; layer_state |= mask; }
static void layer_xor(uint8_t mask) { ++effects[7]; layer_state ^= mask; }
static void toggle_lock(uint8_t mask) { if (ak820_os_layer == mask) clear_os_layer(); if (ak820_locked & mask) layer_and((uint8_t)~mask); else { ak820_locked |= mask; layer_or(mask); } }
static uint8_t biton(uint8_t x) { uint8_t i=0; while (x >>= 1) ++i; return i; }
#define get_highest_layer biton
static uint8_t ak820_settings_tapping_toggle(void) { return 3; }
static uint8_t ak820_settings_oneshot_toggle(void) { return 3; }
static uint32_t timer_read32(void) { return 0x87654321UL; }
'''
fixture = head + assembly + '\n' + portable + r'''
/* Input is deliberately byte-oriented so the simulator controls every field. */
__xdata volatile uint8_t input[16], result[32];
static void init(void) {
 layer_state=input[4]; ak820_locked=input[5]; ak820_tt_held=input[6];
 ak820_os_layer=input[7]; os_layer_source=input[8]; recent=input[9]; taps=input[10];
 os_layer_used=input[11]&1; os_layer_locked=(input[11]>>1)&1; os_disabled=(input[11]>>2)&1;
 os_layer_time=0x12345678UL; ak820_source_state[input[2]]=input[12];
 for (uint8_t i=0;i<8;i++) effects[i]=0;
}
static void snapshot(uint8_t base, bool answer) {
 result[base]=answer; result[base+1]=layer_state; result[base+2]=ak820_locked;
 result[base+3]=ak820_tt_held; result[base+4]=ak820_os_layer;
 result[base+5]=os_layer_source; result[base+6]=taps;
 result[base+7]=os_layer_used | (os_layer_locked<<1) | (os_disabled<<2);
 result[base+8]=ak820_source_state[input[2]];
 result[base+9]=os_layer_time; result[base+10]=os_layer_time>>8;
 result[base+11]=os_layer_time>>16; result[base+12]=os_layer_time>>24;
 for (uint8_t i=0;i<8;i++) result[base+13+i]=effects[i];
}
void finished(void) __naked { __asm ret __endasm; }
void main(void) {
 uint16_t code=(uint16_t)input[0] | ((uint16_t)input[1]<<8);
 init(); actual=reference_layers(code,input[2],input[3]); snapshot(0, actual);
 init();
 /* Invoke through the production ABI with sentinel bank-zero registers. */
 __asm
 mov dptr,#_layers_PARM_2
 mov a,#0
 movx @dptr,a
 mov dptr,#_input
 inc dptr
 inc dptr
 movx a,@dptr
 mov dptr,#_layers_PARM_2
 movx @dptr,a
 mov dptr,#(_input+3)
 movx a,@dptr
 mov dptr,#_layers_PARM_3
 movx @dptr,a
 mov dptr,#_input
 movx a,@dptr
 mov r6,a
 inc dptr
 movx a,@dptr
 mov dph,a
 mov dpl,r6
 mov r0,#0x31
 mov r1,#0x38
 mov r2,#0x3f
 mov r3,#0x46
 mov r4,#0x4d
 mov r5,#0x54
 mov r6,#0x5b
 mov r7,#0x62
 lcall _layers
 mov _actual,c
 mov dptr,#(_result+42)
 clr a
 cjne r0,#0x31,00090$
 cjne r1,#0x38,00090$
 cjne r2,#0x3f,00090$
 cjne r3,#0x46,00090$
 cjne r4,#0x4d,00090$
 cjne r5,#0x54,00090$
 cjne r6,#0x5b,00090$
 cjne r7,#0x62,00090$
 mov a,#0xa5
00090$:
 movx @dptr,a
 __endasm;
 snapshot(21,actual);
 finished(); for (;;) {}
}
'''.replace('__xdata volatile uint8_t input[16], result[32];', '__xdata volatile uint8_t input[16], result[43];\n__bit actual;')
(out / 'fixture.c').write_text(fixture)
subprocess.run([str(a.sdcc.resolve()), '-mmcs51', '--model-large', '--opt-code-size', '--callee-saves', 'biton,set_oneshot,toggle_lock,ak820_settings_tapping_toggle,layer_xor,ak820_layer_refresh,clear_os_layer,ak820_settings_oneshot_toggle,timer_read32,save_default_layer', str(out/'fixture.c'), '-o', str(out/'fixture.ihx')], check=True)
mapping=(out/'fixture.map').read_text()
def addr(name):
 m=re.search(r'^\s*(?:C:|D:)?\s*([0-9A-Fa-f]+)\s+_'+name+r'\s',mapping,re.M)
 if not m: raise ValueError('missing symbol '+name)
 return int(m.group(1),16)
inp,res,main,finished=(addr(x) for x in ('input','result','main','finished'))
rng=random.Random(0x8201a9)
cases=[]
# Entire control-byte range for layer groups, plus adjacent and magic codes.
codes=list(range(0x5000,0x5300))+[0x4fff,0x5300,0x7c59,0x7c5a,0x7c5b,0x7c5c,0x7c5d,0x7c7b,0xffff]
for code in codes:
 for down in (0,1):
  layer=((code>>5)&15) if code<0x5200 else (code&31)
  mask=(1<<layer) & 255
  mode=(code+down)%8
  cases.append([code&255,code>>8,17,down,1<<((code+down)%6),mask if mode&1 else 0,mask if mode&2 else 0,mask if mode&4 else 0,17 if mode&1 else 18,17 if mode&2 else 18,3 if mode&4 else 1,mode,7,0,0,0])
# Cross the state switches explicitly for TT, OSL, locks and one-shot controls.
for code in (0x5000,0x5221,0x5281,0x52c1,0x52e1,0x7c5a,0x7c5b,0x7c5c,0x7c7b):
 for down in (0,1):
  for flags in range(8):
   for recent in (17,18):
    for taps in (0,1,3):
     for locked in (0,2):
      cases.append([code&255,code>>8,17,down,2,locked,2,2,17,recent,taps,flags,7,0,0,0])
commands=[f'break 0x{main:x}',f'break 0x{finished:x}']
for case in cases:
 commands += ['reset','run',f'set memory xram 0x{inp:x} '+' '.join(map(str,case)),'run',f'dump xram 0x{res:x} 0x{res+42:x} 43']
commands.append('quit')
with (out/'commands.txt').open('w') as f: f.write('\n'.join(commands)+'\n')
with (out/'commands.txt').open() as f, (out/'simulator.log').open('w') as log:
 subprocess.run([str(a.s51.resolve()),'-t','8051','-c','-',str(out/'fixture.ihx')],stdin=f,stdout=log,stderr=subprocess.STDOUT,timeout=180,check=True)
log=(out/'simulator.log').read_text()
rows=re.findall(r'0x0*'+f'{res:x}'+r'\s+((?:[0-9a-fA-F]{2}\s+){43})',log,re.M)
if len(rows)!=len(cases): raise RuntimeError(f'expected {len(cases)} result rows, got {len(rows)}; see {out}/simulator.log')
fail=[]
for i,(case,row) in enumerate(zip(cases,rows)):
 v=bytes.fromhex(row)
 if v[:21]!=v[21:42] or v[42]!=0xa5:
  fail.append({'case':i,'input':case,'reference':v[:21].hex(),'assembly':v[21:42].hex(),'abi':v[42]})
report={'pass':not fail,'tests':len(cases),'failures':fail[:20], 'source_sha256':hashlib.sha256(source_path.read_bytes()).hexdigest(), 'scope':'isolated SDCC/s51 dispatch, stub callbacks; no device'}
(out/'results.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'pass':not fail,'tests':len(cases),'failures':fail[:3]}))
if fail: raise SystemExit(1)
