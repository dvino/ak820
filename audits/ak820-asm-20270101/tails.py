#!/usr/bin/env python3
"""Offline tail jumps to straight-line helpers on the surveyed assembly image."""
import argparse
from dataclasses import replace
from pathlib import Path
import shutil

from survey import inventory, ROOT, require, config, load_json, sha, short, check_image
from experiment import QMK, IMAGE, canonical, optimizer_sources, relink, runtime, xdata
from ak820_outline_audit import allowed


def transform(build, dest, survey):
    source = build / 'shortcalls-input'
    baseline = build / 'shortcalls/baseline.ihx'
    data = short.ihx_bytes(baseline)
    modules = short.modules(source, data)
    symbols = short.code_symbols(baseline.with_suffix('.map'))
    entries = set(symbols.values())
    pc = {}
    for unit in modules.values():
        entries.update(unit.labels.values())
        for line, row in unit.instructions.items():
            require(row.address not in pc, 'Duplicate instruction')
            pc[row.address] = (unit, line, row)
            entries.add(short.edge(row))
    short.write_tree(source, dest, [])
    edits, skipped = [], []
    for item in survey['tails']:
        if item['exclusions']:
            continue
        name, i = item['module'], item['line'] - 1
        unit = modules[name]
        call = unit.instructions[i]
        owner, j, ret = pc[call.address + 3]
        require(call.opcode == 'lcall' and call.operand == item['helper'] and call.function == item['function']
                and owner is unit and ret.opcode == 'ret' and ret.function == call.function
                and ret.address not in entries and ret.data == b'\x22' and j > i
                and not any(l.split(';')[0].strip() for l in unit.source[i+1:j]), 'Changed candidate')
        if any(r.opcode == 'jmp' or 'pc' in r.operand.lower() for r in unit.instructions.values()
               if r.function == call.function):
            skipped.append(dict(module=name, line=i + 1, reason='computed or PC-relative caller'))
            continue
        target = short.edge(call)
        require(target == short.resolve(unit, call.function, call.operand, symbols), 'Wrong callee')
        cursor = target
        while True:
            ins = pc[cursor][2]
            require(ins.function == call.operand[1:] and ins.area == 'CSEG', 'Helper boundary')
            if ins.opcode == 'ret':
                require(ins.data == b'\x22' and cursor > target, 'Empty or invalid helper')
                break
            require(allowed(ins.opcode, ins.operand), 'Unexpected helper operation')
            cursor += len(ins.data)
        # Keep line numbers stable. The expected instruction map below is
        # derived from the verified old listing, before any new link.
        unit.source[i] = '\tljmp\t' + call.operand + '\n'
        unit.source[j] = '; Return through the outlined leaf.\n'
        unit.instructions[i] = replace(call, opcode='ljmp', data=b'\x02' + call.data[1:])
        del unit.instructions[j]
        edits.append(dict(module=name, function=call.function, line=i+1, deleted_ret_line=j+1,
                          target=call.operand, original_call_pc=item['pc'], original_ret_pc=item['return_pc']))
    require(edits, 'No tail jumps')
    for module in {e['module'] for e in edits}:
        (dest / module).write_text(''.join(modules[module].source))
    return modules, symbols, edits, skipped


def trial(build, out):
    require(out.is_relative_to(QMK / '.build') and not out.is_relative_to(build)
            and not out.exists() and __debug__, 'Fresh output and assertions required')
    source = load_json(build / 'build-report.json')
    survey = inventory(build)
    require(source['identity']['ihx_sha256'] == load_json(Path(__file__).with_name('asm.json'))['identity']['ihx_sha256']
            and source['configuration'] == config.profiles.configuration('main')
            and source['optimizer'] == optimizer_sources(), 'Different assembler trial')
    short.validate_saved(build, build / IMAGE, load_json(build / 'short-calls.json'))
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    out.mkdir(parents=True)
    binary = out / 'cargo/release/ak820-opt'
    binary.parent.mkdir(parents=True)
    shutil.copy2(build / 'cargo/release/ak820-opt', binary)
    require(sha(binary) == source['optimizer_binary_sha256'], 'Wrong solver')
    dest = out / 'shortcalls-input'
    expected, symbols, edits, skipped = transform(build, dest, survey)
    calls = relink(out, tools, dest, binary)
    intermediate = out / 'shortcalls/baseline.ihx'
    raw = short.ihx_bytes(intermediate)
    proof = short.verify(expected, short.modules(dest, raw), symbols,
                         short.code_symbols(intermediate.with_suffix('.map')), [])
    require(len(short.ihx_bytes(build / 'shortcalls/baseline.ihx')) - len(raw) == len(edits),
            'Wrong byte delta before relaxation')
    image = out / IMAGE
    code = short.ihx_bytes(image)
    final = short.modules(out / 'dce', code)
    require(xdata(out / 'dce') == xdata(dest) == xdata(build / 'dce'), 'XDATA labels changed')
    after = short.code_symbols(image.with_suffix('.map'))
    for edit in edits:
        module = final[edit['module']]
        row = module.instructions[edit['line'] - 1]
        require(row.opcode in ('ljmp', 'ajmp') and row.operand == edit['target']
                and edit['deleted_ret_line'] - 1 not in module.instructions
                and short.edge(row) == short.resolve(module, row.function, row.operand, after),
                'Wrong final tail encoding')
        edit.update(final_pc=row.address, final_bytes=row.data.hex())
    for edit in source['edits']:
        row = final[edit['module']].instructions[edit['line'] - 1]
        require(row.data.hex() == edit['new'], 'Rust edit changed')
        edit['final_pc'] = row.address
    resources = config.memory_report(code, config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    saved = survey['occupied'] - len(code)
    require(saved == len(edits) + calls['saved_bytes'] - source['short_calls_after']
            and resources['xram'] == source['resources']['xram']
            and resources['internal_ram'] == source['resources']['internal_ram'], 'Unexpected layout')
    files = [image.with_suffix(ext) for ext in ('.ihx', '.map', '.mem')]
    identity = {p.suffix[1:] + '_sha256': sha(p) for p in files}
    details = dict(source=source['identity'], source_report_sha256=sha(build / 'build-report.json'),
                   runner_sha256=sha(Path(__file__)), survey_sha256=sha(Path(__file__).with_name('survey.py')),
                   sites=edits, skipped=skipped, gross_bytes=len(edits), saved_bytes=saved,
                   short_before=source['short_calls_after'], relocation=proof)
    report = dict(source, identity=identity, resources=resources, tail_jumps=details,
                  artifacts=[dict(path=p.relative_to(QMK).as_posix(), sha256=sha(p), size=p.stat().st_size)
                             for p in files], short_calls_after=calls['saved_bytes'],
                  short_calls_sha256=sha(out / 'short-calls.json'), net_bytes=source['net_bytes'] + saved)
    # The Rust stage precedes tail conversion. Its original relocation
    # evidence and savings refer to the unmodified parent assembly image.
    (out / 'build-report.json').write_bytes(canonical(report))
    sites = {e['final_pc'] for e in edits + source['edits']}
    safety = runtime(out, tools, identity, resources, build.parent / 'final', sites)
    shutil.copytree(build / 'dce-input', out / 'dce-input')
    definition = Path('obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h')
    (out / definition).parent.mkdir(parents=True)
    shutil.copyfile(build / definition, out / definition)
    check_image(build, source['identity'])
    check_image(out, identity)
    print(len(edits), 'tails,', len(skipped), 'excluded,', len(code), 'CODE,', saved,
          'saved, stack', safety['stack_bound'], identity['ihx_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    trial(args.assembly.resolve(), args.output.resolve())
