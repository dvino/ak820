#!/usr/bin/env python3
"""Relink the Vial main image with only verified XDATA operand changes."""
import argparse
from pathlib import Path
import shutil
import re
from layout import (ROOT, QMK, IMAGE, HERE, canonical, short, config, load_json,
                    require, runtime, verify, sha, xdata, BASE)
from pack import prepare
import os
import subprocess
import placement


def relink(out, tools, source, parent):
    def link(tree, image, label, limit, order=None):
        for asm in sorted(tree.rglob('*.asm')):
            subprocess.run([tools / 'bin/sdas8051', '-plosgffw', asm.with_suffix('.rel'), asm],
                           check=True, cwd=QMK, timeout=60, env=config.build_environment(os.environ))
        cmd = [tools / 'bin/sdcc', '-mmcs51', '--model-large', '--iram-size', '0x100',
               '--xram-loc', '0x440', '--xram-size', '0xbc0', '--code-loc', '0x3027',
               '--code-size', limit, '--opt-code-size', '-Wl-j', '-Wl-bAK820LOW=0x28a0',
               *placement.objects(tree, order), '-o', image]
        run = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             cwd=QMK, timeout=60, env=config.build_environment(os.environ))
        (out / (label + '.log')).write_text(run.stdout)
        require(not run.stdout.strip() and not run.returncode,
                f'Link failed or produced diagnostics in {label}')

    original = short.source_snapshot(source)
    image = out / 'shortcalls/baseline.ihx'
    image.parent.mkdir()
    link(source, image, 'pre-relaxation', '0x10000')
    data = short.ihx_bytes(image)
    modules = short.modules(source, data)
    candidates, excluded = short.select(modules, short.code_symbols(image.with_suffix('.map')),
                                        include_crosspage=True)
    # All sites move in CSEG. Fixed low-window targets cannot share a
    # page with any CSEG site and are outside the solver's address model.
    by_pc = {c['baseline_site']: c for c in candidates}
    require(len(by_pc) == len(candidates), 'Duplicate transfer site')
    previous = load_json(parent/'short-calls.json')
    order = previous['placement']
    sites = [c['baseline_site'] for c in previous['candidates']]
    require([by_pc[pc] for pc in sites] == previous['candidates'], 'Changed transfer plan')
    layout = dict(candidates=[by_pc[pc] for pc in sites], excluded=excluded,
                  selector='ak820-opt-pages-v2', placement=order, baseline_image_sha256=sha(image),
                  baseline_occupied_bytes=len(data), input_sources_sha256=original)
    dest = out / 'dce'
    short.write_tree(source, dest, layout['candidates'])
    link(dest, out / IMAGE, 'link', '0xd700', order)
    return short.finish(source, dest, out / 'shortcalls/baseline.ihx', out / IMAGE,
                        layout, out / 'short-calls.json')


def compare(parent, out, objects, slots):
    before, after = [short.ihx_bytes(d/IMAGE) for d in (parent,out)]
    require(before.keys() == after.keys(), 'CODE address changed')
    left, right = [short.modules(d/'dce',c) for d,c in [(parent,before),(out,after)]]
    expected = {(o['module'],o['symbol']):o for o in objects}
    external = {o['symbol']:o for o in objects}
    actual = xdata(out/'dce')
    require(actual == xdata(out/'shortcalls-input'), 'Relaxation moved XDATA')
    for o in objects:
        module = 'quantum/vialrgb.asm' if o['address'] in slots else o['module']
        require(actual[module,o['symbol']] == o['after'], 'Wrong allocation '+o['symbol'])
    changed, differences = set(), []
    for name, unit in left.items():
        new = right[name]
        require(unit.instructions.keys() == new.instructions.keys(), 'Instruction rows changed')
        for line,row in unit.instructions.items():
            r = new.instructions[line]
            require((r.address,r.opcode,r.operand) == (row.address,row.opcode,row.operand), 'Changed op or PC')
            if r.data == row.data:
                continue
            width = 2 if row.data[0] == 0x90 else 1
            require('#' in row.operand, 'Unexpected instruction change')
            expr = row.operand.split('#')[1].split(',')[0].replace('(','').replace(')','')
            match = re.fullmatch(r'([<>]?)(_\w+|s_XISEG)(?:\+(0x[0-9a-fA-F]+|\d+))?(>>8)?', expr)
            require(match, 'Unrecognized relocation '+expr)
            prefix, sym, off, high = match.groups()
            item = expected.get((name,sym),external.get(sym))
            if sym == 's_XISEG':
                item = next(o for o in objects if o['kind']=='initialized')
            require(item and int(off or '0',0)<=item['size'], 'Unexpected object '+expr)
            start = len(row.data) - width - int(row.opcode=='cjne')
            require(start >= 1, 'Immediate offset')
            for k, ins in (('address',row), ('after',r)):
                value = (item[k] + int(off or '0',0)) >> (8 if high or prefix == '>' else 0)
                require(value & (256**width-1) == int.from_bytes(ins.data[start:start+width], 'big'), 'Bad XRAM immediate')
            changed.update(range(r.address+start,r.address+start+width))
            differences.append([r.address,sym,row.data.hex(),r.data.hex()])
    # Startup uses three immediate bytes to clear the uninitialized area.
    # The R0/R1 loop encodes the low byte, high byte and rounded page count.
    for image, key in [(before,'address'),(after,'after')]:
        size = min(o[key] for o in objects if o['kind']=='initialized') - BASE
        loop = bytes([0x78,size&255,0xe8,0x44,size>>8,0x60,12,0x79,(size+255)>>8,
                      0x90,4,0x40,0xe4,0xf0,0xa3,0xd8,0xfc,0xd9,0xfa])
        require(bytes(image[i] for i in range(0x30c5,0x30d8)) == loop, 'Wrong XSEG clear sequence')
    changed.update((0x30c6,0x30c9,0x30cd))
    left_over = [[k,before[k],after[k]] for k in before if before[k]!=after[k] and k not in changed]
    require(not left_over, f'Unverified CODE changes {left_over[:24]}')
    return after, differences


def build(generator, parent, out, pad):
    require(out.is_relative_to(QMK/'.build') and not out.is_relative_to(parent) and not out.exists(),
            'Fresh output below QMK .build required')
    source = load_json(parent/'build-report.json')
    tools = config.validate_tools(ROOT/'toolchains/sdcc-4.6.0')
    out.mkdir(parents=True)
    plan = prepare(generator,parent,out,pad)
    binary = out/'cargo/release/ak820-opt'
    binary.parent.mkdir(parents=True)
    shutil.copyfile(parent/'cargo/release/ak820-opt',binary)
    binary.chmod(0o700)
    require(sha(binary) == source['optimizer_binary_sha256'], 'Wrong Rust optimizer')
    calls = relink(out,tools,out/'shortcalls-input',parent)
    code, differences = compare(parent,out,plan['objects'],plan['plan']['offsets'])
    (out/'relocations.json').write_bytes(canonical(differences))
    image = out/IMAGE
    resources = config.memory_report(code,config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    require(resources['xram']['bytes']==plan['plan']['end']-BASE and
            resources['internal_ram']==source['resources']['internal_ram'] and
            resources['code_bytes']==43658, 'Unexpected resources')
    files = [image.with_suffix(ext) for ext in ('.ihx','.map','.mem')]
    identity = {p.suffix[1:]+'_sha256':sha(p) for p in files}
    bindings = dict(parent=source['identity'], parent_report_sha256=sha(parent/'build-report.json'),
                    allocation_sha256=sha(out/'allocation.json'), relocations_sha256=sha(out/'relocations.json'),
                    scripts={k:sha(HERE/k) for k in ('layout.py','flow.py','pack.py','link.py')})
    report = dict(source, identity=identity, resources=resources, xram_overlay=bindings,
                  artifacts=[dict(path=p.relative_to(QMK).as_posix(),sha256=sha(p),size=p.stat().st_size)
                             for p in files], short_calls_after=calls['saved_bytes'],
                  short_calls_sha256=sha(out/'short-calls.json'))
    (out/'build-report.json').write_bytes(canonical(report))
    parent_input = out/'spill-input'
    parent_input.mkdir()
    shutil.copyfile(parent.parent.parent/'final/parameter-spills-context.json',
                    parent_input/'parameter-spills-context.json')
    shutil.copyfile(parent/'parameter-spills.json',parent_input/'parameter-spills.json')
    sites = {e['final_pc'] for e in source['caller_saves']['sites']+source['edits']+source['tail_jumps']['sites']}
    safety = runtime(out,tools,identity,resources,parent_input,sites)
    shutil.copytree(parent/'dce-input', out/'dce-input')
    definition = Path('obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h')
    (out/definition).parent.mkdir(parents=True)
    shutil.copyfile(parent/definition,out/definition)
    require(verify(generator,out)[1] == identity and verify(generator,parent)[1] == source['identity'], 'Image drift')
    print(len(differences), 'relocations,',len(code),'CODE,', resources['xram']['bytes'],'XRAM, stack',
          safety['stack_bound'],identity['ihx_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator','parent','out'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--pad',type=int,default=0)
    args = parser.parse_args()
    build(args.generator.resolve(), args.parent.resolve(), args.out.resolve(), args.pad)
