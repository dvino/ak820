#!/usr/bin/env python3
"""Compile and run the portable Alt Repeat lookup with host fixtures."""
from pathlib import Path
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[2] / 'quantum/repeat_key.c'
source = SOURCE.read_text()
start = source.index('static uint8_t alt_normalize')
end = source.index('\n#endif\n#endif\n\nuint16_t get_alt_repeat_key_keycode', start)
lookup = source[start:end]

HEADER = '''#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#define KC_NO 0
#define KC_TRANSPARENT 1
#define KC_A 4
#define KC_EXSEL 0xa4
#define QK_MODS 0x100
#define QK_MODS_MAX 0x1fff
#define QK_LAYER_TAP_MAX 0x4fff
#define QK_MODS_GET_MODS(k) (((k)>>8)&31)
typedef struct { uint16_t a,b; uint8_t m,o; } vial_alt_repeat_key_entry_t;
enum {vial_arep_default=1,vial_arep_bidirectional=2,vial_arep_ignore_handedness=4,vial_arep_enabled=8};
static vial_alt_repeat_key_entry_t rows[8];
static bool ok=true;
static bool ak820_nvm_ok(void){return ok;}
static int dynamic_keymap_get_alt_repeat(uint8_t i,vial_alt_repeat_key_entry_t *p){*p=rows[i];return 0;}
static uint8_t bitpop(uint8_t x){return __builtin_popcount(x);}
'''
TESTS = '''
int main(void){
 rows[0]=(vial_alt_repeat_key_entry_t){4,5,0,10};
 assert(ak820_alt_repeat(4,0)==5); assert(ak820_alt_repeat(5,0)==4);
 assert(ak820_alt_repeat(4,1)==1);
 rows[1]=(vial_alt_repeat_key_entry_t){0x104,0x207,0,8};
 assert(ak820_alt_repeat(4,1)==0x207);
 rows[1].o=12; assert(ak820_alt_repeat(4,0x10)==0x207);
 rows[2]=(vial_alt_repeat_key_entry_t){6,0x408,0,9};
 assert(ak820_alt_repeat(9,0)==0x408);
 rows[0].b=0x5c00; assert(ak820_alt_repeat(4,0)==0x408);
 rows[1].o=0x88; assert(ak820_alt_repeat(4,1)==1);
 ok=false; assert(ak820_alt_repeat(4,0)==0);
 return 0; }
'''


def main():
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        probe = work / 'probe.c'
        executable = work / 'probe'
        probe.write_text(HEADER + lookup + TESTS)
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=undefined', str(probe), '-o', str(executable)],
                       check=True)
        subprocess.run([str(executable)], check=True)
    print('Alt Repeat lookup host probe passed')


if __name__ == '__main__':
    main()
