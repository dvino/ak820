#!/usr/bin/env python3
"""Use the normal Rust page solver once overlay-only relocation has passed."""
import argparse
from pathlib import Path
import shutil
from layout import (ROOT, QMK, IMAGE, canonical, short, config, load_json,
                    require, runtime, verify, sha, xdata, PARENT)
from experiment import relink


def build(generator, frozen, out):
    require(out.is_relative_to(QMK/'.build') and not out.exists(), 'Fresh output required')
    source = load_json(frozen/'build-report.json')
    require(verify(generator, frozen)[1] == source['identity']
            and source['xram_overlay']['parent']['ihx_sha256']==PARENT, 'Wrong predecessor')
    tools = config.validate_tools(ROOT/'toolchains/sdcc-4.6.0')
    source_dir = out/'shortcalls-input'
    binary = out/'cargo/release/ak820-opt'
    binary.parent.mkdir(parents=True)
    shutil.copyfile(frozen/'cargo/release/ak820-opt', binary)
    binary.chmod(0o700)
    require(sha(binary) == source['optimizer_binary_sha256'], 'Wrong Rust optimizer')
    short.write_tree(frozen/'shortcalls-input',source_dir,[])
    calls = relink(out,tools,source_dir,binary)
    image = out/IMAGE
    code = short.ihx_bytes(image)
    saved = source['resources']['code_bytes'] - len(code)
    print('Saved',saved,'bytes,',calls['saved_bytes'],'short transfers',flush=True)
    require(short.ihx_bytes(frozen/'shortcalls/baseline.ihx') ==
            short.ihx_bytes(out/'shortcalls/baseline.ihx'), 'Changed unrelaxed image')
    require(short.source_snapshot(frozen/'shortcalls-input') == short.source_snapshot(source_dir)
            and xdata(out/'dce') == xdata(frozen/'dce') == xdata(source_dir), 'Changed XRAM')
    final = short.modules(out/'dce',code)
    after = short.code_symbols(image.with_suffix('.map'))
    for edit in source['caller_saves']['sites'] + source['tail_jumps']['sites']:
        module = final[edit['module']]
        row = module.instructions[edit['line'] - 1]
        kinds = ('lcall', 'acall') if 'register' in edit else ('ljmp', 'ajmp')
        require(row.opcode in kinds and row.operand == edit['target'] and
                short.edge(row) == short.resolve(module, row.function, row.operand, after), 'Wrong transfer')
        edit.update(final_pc=row.address, final_bytes=row.data.hex())
    for edit in source['edits']:
        row = final[edit['module']].instructions[edit['line'] - 1]
        require(row.data.hex() == edit['new'], 'Changed Rust edit')
        edit['final_pc'] = row.address
    resources = config.memory_report(code,config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    require(saved == calls['saved_bytes'] - source['short_calls_after'] and saved > 0
            and resources['xram'] == source['resources']['xram']
            and resources['internal_ram']==source['resources']['internal_ram'], 'No gain or bad memory')
    files = [image.with_suffix(ext) for ext in ('.ihx','.map','.mem')]
    identity = {p.suffix[1:]+'_sha256':sha(p) for p in files}
    bindings = dict(frozen=source['identity'], frozen_report_sha256=sha(frozen/'build-report.json'),
                    runner_sha256=sha(Path(__file__)), saved=saved)
    report = dict(source, identity=identity, resources=resources, repack=bindings,
                  artifacts=[dict(path=p.relative_to(QMK).as_posix(),sha256=sha(p),size=p.stat().st_size)
                             for p in files], short_calls_after=calls['saved_bytes'],
                  short_calls_sha256=sha(out/'short-calls.json'), net_bytes=source['net_bytes']+saved)
    (out/'build-report.json').write_bytes(canonical(report))
    sites = {e['final_pc'] for e in source['caller_saves']['sites']+source['edits']+source['tail_jumps']['sites']}
    safety = runtime(out,tools,identity,resources,frozen/'spill-input',sites)
    shutil.copytree(frozen/'dce-input', out/'dce-input')
    definition = Path('obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h')
    (out/definition).parent.mkdir(parents=True)
    shutil.copyfile(frozen/definition,out/definition)
    require(verify(generator,out)[1] == identity and verify(generator,frozen)[1] == source['identity'], 'Image drift')
    print(len(code),'CODE,', resources['xram']['bytes'],'XRAM, stack',
          safety['stack_bound'],identity['ihx_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator','frozen','out'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    build(args.generator.resolve(), args.frozen.resolve(), args.out.resolve())
