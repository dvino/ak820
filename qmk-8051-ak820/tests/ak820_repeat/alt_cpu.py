#!/usr/bin/env python3
"""Differentially test the production Alt Repeat leaf on an 8051 simulator.

The portable production implementation is the oracle; ROM table bytes are
injected by the simulator, not written by the simulated firmware.
"""
import argparse
import ctypes
from pathlib import Path
import random
import re
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--sdcc', type=Path, required=True)
p.add_argument('--simulator', type=Path, required=True)
a = p.parse_args()
source = (Path(__file__).resolve().parents[2] / 'quantum/repeat_key.c').read_text()
assembly = source[source.index('static uint16_t ak820_alt_repeat(uint16_t code, uint8_t mods) __naked'):source.index('\n#else\nstatic uint8_t alt_normalize')]
portable = source[source.index('static uint8_t alt_normalize'):source.index('\n#endif\n#endif\n\nuint16_t get_alt_repeat_key_keycode')]
head = '''#include <stdint.h>\n#include <stdbool.h>
#define KC_NO 0
#define KC_TRANSPARENT 1
#define KC_A 4
#define KC_EXSEL 164
#define QK_MODS 0x100
#define QK_MODS_MAX 0x1fff
#define QK_LAYER_TAP_MAX 0x4fff
#define QK_MODS_GET_MODS(k) (((k)>>8)&31)
typedef struct { uint16_t a,b; uint8_t m,o; } vial_alt_repeat_key_entry_t;
enum {vial_arep_default=1,vial_arep_bidirectional=2,vial_arep_ignore_handedness=4,vial_arep_enabled=8};
static vial_alt_repeat_key_entry_t rows[8];
static bool ak820_nvm_ok(void){return true;}
static int dynamic_keymap_get_alt_repeat(uint8_t i,vial_alt_repeat_key_entry_t *p){*p=rows[i];return 0;}
static uint8_t bitpop(uint8_t x){return __builtin_popcount(x);}
'''
fixture = '''#include <stdint.h>
__xdata volatile uint16_t input, output;
__xdata volatile uint8_t mods, abi;
void bank_zero(void) { mods = 0; }
''' + assembly + '''
void finished(void) __naked { __asm ret __endasm; }
void main(void) {
 output = ak820_alt_repeat(input, mods);
 __asm
 mov dptr,#_ak820_alt_repeat_PARM_2
 clr a
 movx @dptr,a
 mov r0,#0x31
 mov r1,#0x38
 mov r2,#0x3f
 mov r3,#0x46
 mov r4,#0x4d
 mov r5,#0x54
 mov r6,#0x5b
 mov r7,#0x62
 mov dptr,#4
 lcall _ak820_alt_repeat
 cjne r0,#0x31,00090$
 cjne r1,#0x38,00090$
 cjne r2,#0x3f,00090$
 cjne r3,#0x46,00090$
 cjne r4,#0x4d,00090$
 cjne r5,#0x54,00090$
 cjne r6,#0x5b,00090$
 cjne r7,#0x62,00090$
 mov dptr,#_abi
 mov a,#0xa5
 movx @dptr,a
00090$:
 __endasm;
 finished(); for (;;) {}
}
'''
rng = random.Random(0x8051a17)
# Each case supplies an entire eight-row CODE table and an input.
def row(x, y, allowed=0, options=8):
 return [x & 255, x >> 8, y & 255, y >> 8, allowed, options]
def table(*rs):
 return sum(list(rs) + [[0xff]*6] * (8-len(rs)), [])
cases = []
def add(rows, code, mods): cases.append((rows, code, mods))
for options in range(16):
 for mods in (0,1,2,3,16,32,48,17,255):
  for code in (0,4,5,6,0x104,0x1104,0x2004,0x4004,0x5004):
   add(table(row(0x104,0x1205,0x22,options), row(6,7,0xff,9)),code,mods)
# Competing specificity, equal ties, first default, later specific, invalid rows.
for rules in [
 (row(0,5,255,9),row(4,6,255,8)),
 (row(4,0,255,10),row(4,6,255,8)),
 (row(0x100,5,255,9),row(4,6,255,8)),
 (row(4,5,255,8),row(0x104,6,255,8)),
 (row(0x104,5,255,8),row(0x104,6,255,8)),
 (row(4,5,255,9),row(6,7,255,9)),
 (row(4,5,255,9),row(0x104,7,255,8)),
 (row(4,0x5005,255,9),row(4,6,255,8)),
 (row(3,5,255,9),row(4,6,255,8)),
 (row(4,165,255,9),row(4,6,255,8)),
 (row(4,5,255,0x88),row(4,6,255,8)),
]:
 for code in (0,4,5,6,0x104,0x2004,0x4000):
  for mods in (0,1,16,255): add(table(*rules),code,mods)
keys = (0,3,4,5,6,7,164,165,255,0x104,0x205,0x1104,0x1205,0x2004,0x4005,0x5004,0xffff)
for _ in range(1600):
 rows = table(*(row(rng.choice(keys),rng.choice(keys),rng.randrange(256),rng.randrange(32)) for _ in range(8)))
 add(rows,rng.choice(keys),rng.randrange(256))

# Dense valid tables exercise matches, tie order, modifier masks and fallback.
valid_keys = (4,5,6,7,164,0x104,0x205,0x304,0x1104,0x1205,0x1306,0x2004,0x4005)
for _ in range(2000):
 rules = [row(rng.choice(valid_keys), rng.choice(valid_keys), rng.randrange(256), rng.randrange(8,16)) for _ in range(8)]
 selected = rng.choice(rules)
 src = selected[0] | selected[1] << 8
 code = rng.choice((src, selected[2] | selected[3] << 8, (rng.randrange(0x20,0x50)<<8) | (src & 255), 0))
 add(table(*rules), code, rng.choice((0,1,2,3,16,32,48,17,255)))

with tempfile.TemporaryDirectory(prefix='ak820-alt-cpu-') as tmp:
 d=Path(tmp)
 (d/'oracle.c').write_text(head+portable+'''\nuint16_t run(const uint8_t *p, uint16_t code, uint8_t m) { for (int i=0;i<48;i++) ((uint8_t*)rows)[i]=p[i]; return ak820_alt_repeat(code,m); }\n''')
 subprocess.run(['cc','-std=c11','-shared','-fPIC','-O2',str(d/'oracle.c'),'-o',str(d/'oracle.so')],check=True)
 oracle=ctypes.CDLL(str(d/'oracle.so')).run
 oracle.argtypes=[ctypes.POINTER(ctypes.c_uint8),ctypes.c_uint16,ctypes.c_uint8]; oracle.restype=ctypes.c_uint16
 (d/'fixture.c').write_text(fixture)
 image=d/'fixture.ihx'
 subprocess.run([str(a.sdcc.resolve()),'-mmcs51','--model-large','--opt-code-size',str(d/'fixture.c'),'-o',str(image)],check=True)
 mapping=image.with_suffix('.map').read_text()
 def address(name):
  m=re.search(r'^\s*(?:C:|D:)?\s*([0-9A-Fa-f]+)\s+_'+name+r'\s',mapping,re.M)
  if not m: raise RuntimeError('missing symbol '+name)
  return int(m.group(1),16)
 inp,out,mod,abi,main,finished=(address(n) for n in ('input','output','mods','abi','main','finished'))
 commands=[f'break 0x{main:x}',f'break 0x{finished:x}']
 expected=[]
 for rows,code,m in cases:
  expected.append(oracle((ctypes.c_uint8*48)(*rows),code,m))
  commands += ['reset','run', 'set memory rom 0xdec0 '+' '.join(str(x) for x in rows),f'set memory xram 0x{inp:x} {code & 255} {code >> 8}',f'set memory xram 0x{mod:x} {m}',f'set memory xram 0x{abi:x} 0','run',f'dump xram 0x{out:x} 0x{out+1:x}',f'dump xram 0x{abi:x} 0x{abi:x}']
 commands+=['quit']
 (d/'commands').write_text('\n'.join(commands)+'\n')
 with (d/'commands').open() as stream:
  result=subprocess.run([str(a.simulator.resolve()),'-t','8051','-c','-',str(image)],stdin=stream,text=True,capture_output=True,timeout=120,check=True)
 def values(addr):
  return [bytes.fromhex(m) for m in re.findall(r'0x0*'+f'{addr:x}'+r'\s+((?:[0-9a-fA-F]{2}\s+)+)',result.stdout,re.M)]
 outputs=values(out); abis=values(abi)
 if len(outputs)!=len(cases) or len(abis)!=len(cases)*2:
  raise RuntimeError(f'unexpected simulator output: {len(outputs)} outputs, {len(abis)} ABI lines for {len(cases)} cases\n'+result.stdout[-3000:]+result.stderr)
 failures=[]
 for i,((rows,code,m),want,got,ab) in enumerate(zip(cases,expected,outputs,abis[1::2])):
  value=int.from_bytes(got[:2],'little')
  if value!=want or ab[0]!=0xa5: failures.append((i,hex(code),hex(m),hex(want),hex(value),ab.hex(),bytes(rows).hex()))
 if failures:
  raise AssertionError(f'{len(failures)} failures of {len(cases)}; first 12: '+repr(failures[:12]))
 print(f'Alt Repeat: {len(cases)} 8051 differential and register ABI cases passed')
