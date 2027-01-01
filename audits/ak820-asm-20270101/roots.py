#!/usr/bin/env python3
"""Check the exact main image assumptions for direct dispatch and CRT references."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
from survey import ROOT, sha, short, require, config, load_json
from ledger import verify

REMOVED = {'ch555_ak820.asm:_send_mouse', 'ch555_ak820.asm:_keyboard_leds',
           'lib/ch555/hal.asm:_getchar', 'lib/ch555/hal.asm:_putchar', 'quantum/logging/print.asm:_putchar_'}
EXPECTED = {'mcs51.lib': ['crtclear.rel', 'crtxclear.rel', 'crtpagesfr.rel', 'crtstart.rel'],
            'libsdcc.lib': ['_startup.rel']}
QMK = ROOT / 'qmk-8051-ak820'


def libraries(build, tools):
    text = (build / 'ajazz_ak820_vial.map').read_text()
    members = re.findall(r'(?m)^(.+\.lib)\s+\[ (\S+) \]', text)
    require([Path(lib).name + ':' + name for lib, name in members] ==
            [lib + ':' + name for lib, names in EXPECTED.items() for name in names] and
            len(re.findall(r'\[ \S+\.rel \]', text)) == len(members), 'Unexpected library members')
    results = {}
    for lib, name in members:
        pinned = tools / 'share/sdcc/lib/large' / Path(lib).name
        require(sha(Path(lib)) == sha(pinned), 'Unexpected runtime library')
        body = subprocess.check_output([tools / 'bin/sdar', 'p', pinned, name])
        require(body.startswith(b'XH3\n'), 'Unexpected REL format')
        refs = re.findall(r'(?m)^S (\S+) Ref', body.decode())
        require(set(refs) <= {'l_IRAM', 's_PSEG', 'l_XSEG', 's_XSEG', '__XPAGE', 'l_PSEG',
                              '__start__stack', '__sdcc_program_startup', '___sdcc_external_startup'},
                'New library reference')
        results[name] = dict(sha256=hashlib.sha256(body).hexdigest(), references=refs)
    return results


def validate(control, previous, build, *, final=False):
    ids = [verify(control, path)[1] for path in (previous, build)]
    ledger = 'copy-ledger.json' if final else 'tight-ledger.json'
    require(ids[1]['ihx_sha256'] == load_json(Path(__file__).with_name(ledger))['identity']['ihx_sha256'],
            'Unreviewed compact image')
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    libs = libraries(build, tools)
    require(libs == libraries(previous, tools), 'Different runtime')
    old, new = [load_json(p / 'dce/reachability.json') for p in (previous, build)]

    def removed(report):
        # The generated keyboard unit embeds the build directory.
        items = [re.sub(r'^\.build/.+/final/obj_ajazz_ak820_vial/src/default_keyboard\.asm:',
                        'default_keyboard.asm:', entry) for entry in report['removed']]
        require(len(items) == len(set(items)) == report['removed_count'], 'Duplicate removed function')
        return set(items)

    require(removed(new) == removed(old) | REMOVED and
            set(old['roots']) >= REMOVED and not (set(new['roots']) & REMOVED) and
            'protocol/host.asm:_host_get_driver' in new['removed'], 'Unreviewed reachability change')
    code = short.ihx_bytes(build / 'ajazz_ak820_vial.ihx')
    modules = short.modules(build / 'dce', code)
    refs = Counter()
    for name, module in modules.items():
        for line in module.source:
            asm = line.split(';')[0].strip()
            require(not re.search(r'\b_host_get_driver\b', asm), 'Getter present')
            for symbol in re.findall(r'\b(?:_driver|_ch555_usb_stack_driver)\b', asm):
                if not asm.startswith('.globl') and not asm.endswith(':'):
                    require(asm.split() == ['mov', 'dptr,#' + symbol], 'Indirect driver reference')
        for row in module.instructions.values():
            if row.operand in ('dptr,#_driver', 'dptr,#_ch555_usb_stack_driver'):
                refs[name + ':' + row.function] += 1
    require(refs == Counter({'ch555_ak820.asm:protocol_post_init': 1, 'protocol/host.asm:host_set_driver': 1,
                             'protocol/host.asm:host_keyboard_send': 1, 'protocol/host.asm:host_extra_send': 1}),
            f'Unknown driver access {refs}')
    sources = ['tmk_core/protocol/host.c', 'tmk_core/protocol/ch555/ch555_ak820.c',
               'keyboards/ajazz/ak820/ak820_mousekey.c', 'util/ak820_dce.py']
    return dict(format='ak820-main-roots-1', runner_sha256=sha(Path(__file__)), identities=ids,
                sources={p: sha(QMK / p) for p in sources}, libraries=libs,
                additional_removed=sorted(REMOVED), driver_references=refs, hardware_validated=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'previous', 'build', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--final', action='store_true')
    args = parser.parse_args()
    result = validate(args.generator, args.previous, args.build, final=args.final)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
