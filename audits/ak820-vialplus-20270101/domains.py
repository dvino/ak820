#!/usr/bin/env python3
"""Compare the release settings codec with the experimental portable firmware predicates."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2] / 'qmk-8051-ak820'
BOARD = ROOT / 'keyboards/ajazz/ak820'
sys.path.insert(0, str(ROOT / 'util'))
import ak820_extension_settings as release


def definition(path, name):
    text = path.read_text()
    match = re.search(r'^ak820_\w+_t ' + name + r'\([^\n]*\) \{\n.*?^\}', text, re.S | re.M)
    assert match, name
    return match[0]


def check():
    assert __debug__
    combo = BOARD / 'ak820_combo.c'
    override = BOARD / 'ak820_key_override.c'
    header = (ROOT / 'quantum/vial.h').read_text()
    row = re.search(r'typedef struct \{[^}]*\} vial_key_override_entry_t;', header)[0]
    c = """
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#define AK820_STATE_MEM
#define KC_A 4
#define KC_EXSEL 164
typedef bool ak820_predicate_t;
typedef bool ak820_key_override_result_t;
""" + row + '\n' + re.search(r'^#define basic_byte\(.*$', override.read_text(), re.M)[0] + '\n'
    c += definition(combo, 'ak820_output_valid') + '\n'
    c += definition(override, 'ak820_key_override_valid') + """
int main(void) {
    vial_key_override_entry_t r = {0};
    for (unsigned v = 0; v <= 65535; ++v) {
        r.replacement = v;
        putchar(ak820_output_valid(v) | (ak820_key_override_valid(&r) << 1));
    }
}
"""
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / 'domain'
        subprocess.run(['cc', '-std=c11', '-O2', '-Werror', '-x', 'c', '-', '-o', binary],
                       input=c.encode(), check=True)
        data = subprocess.check_output([binary])
    assert len(data) == 65536 and all(v <= 3 for v in data)
    chords = {i*256 for i in range(1, 32) if i != 16}
    magic = set(range(0x7000, 0x701e)) - set(range(0x7011, 0x7014))
    additions = [chords | magic | set(range(0xa5, 0xa8)) | set(range(0x7700, 0x7710)) | set(range(0x7c5d, 0x7c60)),
                 chords | set(range(0xe0, 0xe8))]
    report = {}
    for bit, name in enumerate(['combo_and_tap_dance', 'override_replacement']):
        previous = {v for v in range(65536) if (release.output_valid(v, False) if bit else release.generated_output_valid(v))}
        new = {v for v in range(65536) if data[v] & (1 << bit)}
        assert previous <= new and new-previous == additions[bit]
        report[name] = dict(before=len(previous), after=len(new), added=[f'{v:04X}' for v in sorted(new-previous)])
    sources = [combo, override, ROOT / 'quantum/vial.h', Path(release.__file__)]
    report.update(scope='portable C vs 0.6.0 Python predicates, including KC_NO', passed=True,
                  hardware_validated=False, runner=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  sources={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources})
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    check()
