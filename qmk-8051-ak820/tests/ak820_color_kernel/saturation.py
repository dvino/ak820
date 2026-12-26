#!/usr/bin/env python3
"""Exhaust byte saturation inputs on actual s51 execution; no device access."""
import argparse,hashlib,json,re,subprocess
from pathlib import Path
p=argparse.ArgumentParser(__doc__)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--sdcc',type=Path,required=True)
p.add_argument('--simulator',type=Path,required=True)
a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
root=Path(__file__).resolve().parents[2];path=root/'keyboards/ajazz/ak820/ak820_rgb.c';source=path.read_text()
kernels=[]
for name in ('add_sat','sub_sat'):
    start=source.index(f'static uint8_t {name}(uint8_t x, uint8_t y) __naked')
    end=source.index('\n}',start)+2;kernels.append(source[start:end])
start=source.index('static void adjust_component(uint8_t action) __naked')
end=source.index('\n}',start)+2
config=(path.parent/'config.h').read_text()
limit=int(re.search(r'^#define RGB_MATRIX_MAXIMUM_BRIGHTNESS (\d+)$',config,re.M)[1])
# A page-straddling object exercises the carry into DPH.
kernels.append(f'#define RGB_MATRIX_MAXIMUM_BRIGHTNESS {limit}\n'
               '__xdata __at(0x11fd) volatile uint8_t rgb_matrix_config[8];\n'+source[start:end])
main='''
__xdata __at(0x2000) volatile uint8_t status;
__xdata __at(0x2001) volatile uint32_t cases;
__xdata __at(0x2005) volatile uint8_t failed_x,failed_y,failed_result,failed_expected;
void done(void) __naked { __asm ret __endasm; }
void main(void) {
    uint16_t x,y,sum;
    uint8_t actual,expected,i;
    status=0;cases=0;
    for(x=0;x<256;++x) for(y=0;y<256;++y) {
        sum=x+y;expected=sum>255 ? 255:sum;
        actual=add_sat(x,y);
        if(actual!=expected) {status=0xe1;goto failed;}
        ++cases;
        expected=x<y ? 0:x-y;
        actual=sub_sat(x,y);
        if(actual!=expected) {status=0xe2;goto failed;}
        ++cases;
    }
    for(y=2;y<10;++y) for(x=0;x<256;++x) {
        for(i=0;i<8;++i) rgb_matrix_config[i]=x;
        adjust_component(y);
        for(i=0;i<8;++i) {
            expected=x;
            if(i==(y>>1)) {
                if(y<4) expected=(y&1) ? x-8 : x+8;
                else if(y&1) expected=x<16 ? 0 : x-16;
                else {
                    expected=x>239 ? 255 : x+16;
                    if(y==6 && expected>RGB_MATRIX_MAXIMUM_BRIGHTNESS) expected=RGB_MATRIX_MAXIMUM_BRIGHTNESS;
                }
            }
            actual=rgb_matrix_config[i];
            if(actual!=expected) {status=0xe3;goto failed;}
        }
        ++cases;
    }
    status=0xa5;done();for(;;){}
failed:
    failed_x=x;failed_y=y;failed_result=actual;failed_expected=expected;
    done();for(;;){}
}
'''
c=out/'test.c';c.write_text('#include <stdint.h>\n'+'\n'.join(kernels)+main)
image=out/'test.ihx'
subprocess.run([str(a.sdcc.resolve()),'-mmcs51','--model-large','--opt-code-size',str(c),'-o',str(image)],check=True)
mapping=image.with_suffix('.map').read_text();address=int(re.search(r'^\s*C:\s*([0-9A-Fa-f]+)\s+_done\s',mapping,re.M)[1],16)
r=subprocess.run([str(a.simulator.resolve()),'-t','8051','-c','-',str(image)],input=f'break 0x{address:x}\nrun\ndump xram 0x2000 0x2008\nquit\n',text=True,capture_output=True,timeout=60,check=True)
(out/'cpu.log').write_text(r.stdout+r.stderr)
rows=re.findall(r'^0x200[08]\s+((?:[0-9a-fA-F]{2}\s+)+)',r.stdout,re.M)
data=bytes.fromhex(' '.join(rows));assert data[:5]==bytes.fromhex('a5 00 08 02 00'),(data,r.stdout[-2000:])
report={'cases_per_operation':65536,'component_cases':2048,'total_cases':133120,'status':'PASS','production_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'kernel_sha256':hashlib.sha256('\n'.join(kernels).encode()).hexdigest(),'fixture_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'generated_source_sha256':hashlib.sha256(c.read_bytes()).hexdigest(),'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'cpu_log_sha256':hashlib.sha256((out/'cpu.log').read_bytes()).hexdigest()}
(out/'results.json').write_text(json.dumps(report,indent=2)+'\n');print('PASS: 65536 byte pairs per operation and 2048 RGB component cases on simulated 8051; no device access')
