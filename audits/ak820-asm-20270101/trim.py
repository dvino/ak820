#!/usr/bin/env python3
"""Try removing verified caller saves from the exact post-tail main image."""
import argparse
from pathlib import Path
import shutil
from saves import scan
from roots import libraries, validate
from survey import short, ROOT, sha, load_json, config, require, check_image
from experiment import QMK, IMAGE, canonical, relink, runtime, xdata

HERE = Path(__file__).resolve().parent


def trial(generator, previous, parent, build, out):
    require(out.is_relative_to(QMK / '.build') and not out.is_relative_to(build)
            and not out.exists() and __debug__, 'Fresh output and assertions required')
    source = load_json(build / 'build-report.json')
    proof = validate(generator, previous, build, final=True)
    for key in ('sources', 'libraries', 'additional_removed', 'driver_references'):
        require(proof[key] == load_json(HERE / 'final-roots.json')[key], 'Wrong compact assumptions')
    require(source['tail_jumps']['source_report_sha256'] == sha(parent / 'build-report.json') and
            source['optimizer_input']['build_report_sha256'] == sha(parent.parent / 'final/build-report.json'),
            'Wrong parent')
    short.validate_saved(build, build / IMAGE, load_json(build / 'short-calls.json'))
    survey = scan(generator, build)
    pinned = load_json(HERE / 'saves.json')
    require(all(survey[k] == pinned[k] for k in ('runner_sha256', 'candidates', 'examined')), 'Changed analysis')
    protected = set(load_json(parent.parent / 'final/parameter-spills-context.json')['protected_modules'])
    changes = [r for r in survey['candidates'] if not r['exclusions']]
    require(changes and not any(r['module'] in protected for r in changes), 'Protected caller')
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0')
    before = build / 'shortcalls/baseline.ihx'
    data = short.ihx_bytes(before)
    tree = build / 'shortcalls-input'
    units = short.modules(tree, data)
    symbols = short.code_symbols(before.with_suffix('.map'))
    entries = set(symbols.values())
    for module in units.values():
        entries.update(module.labels.values())
        entries.update(short.edge(r) for r in module.instructions.values())
    dest = out / 'shortcalls-input'
    out.mkdir(parents=True)
    short.write_tree(tree, dest, [])
    for change in changes:
        unit = units[change['module']]
        call = unit.instructions[change['line'] - 1]
        require(call.opcode == 'lcall' and call.operand == change['target']
                and short.edge(call) == short.resolve(unit, call.function, call.operand, symbols),
                'Unexpected call')
        for side, opcode in [('push', 0xc0), ('pop', 0xd0)]:
            line = change[side + '_line'] - 1
            row = unit.instructions[line]
            require(row.data == bytes([opcode, change['register']]) and row.address not in entries
                    and row.function == call.function == change['caller'], 'Different register or entry')
            unit.source[line] = '; Callee leaves this register unchanged.\n'
            del unit.instructions[line]
    for name in {r['module'] for r in changes}:
        (dest / name).write_text(''.join(units[name].source))
    binary = out / 'cargo/release/ak820-opt'
    binary.parent.mkdir(parents=True)
    shutil.copy2(build / 'cargo/release/ak820-opt', binary)
    require(sha(binary) == source['optimizer_binary_sha256'], 'Wrong solver')
    calls = relink(out, tools, dest, binary)
    intermediate = out / 'shortcalls/baseline.ihx'
    raw = short.ihx_bytes(intermediate)
    relocation = short.verify(units, short.modules(dest, raw), symbols,
                              short.code_symbols(intermediate.with_suffix('.map')), [])
    require(len(data) - len(raw) == 4 * len(changes), 'Wrong unrelaxed size')
    image = out / IMAGE
    code = short.ihx_bytes(image)
    final = short.modules(out / 'dce', code)
    require(xdata(out / 'dce') == xdata(dest) == xdata(build / 'dce'), 'XDATA labels changed')
    after = short.code_symbols(image.with_suffix('.map'))
    for edit in changes + source['tail_jumps']['sites']:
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
    resources = config.memory_report(code, config.linked_symbols(image.with_suffix('.map')),
                                     image.with_suffix('.mem').read_text())
    saved = source['resources']['code_bytes'] - len(code)
    require(saved == 4 * len(changes) + calls['saved_bytes'] - source['short_calls_after']
            and resources['xram'] == source['resources']['xram']
            and resources['internal_ram'] == source['resources']['internal_ram'], 'Unexpected layout')
    files = [image.with_suffix(ext) for ext in ('.ihx', '.map', '.mem')]
    identity = {p.suffix[1:] + '_sha256': sha(p) for p in files}
    require(libraries(out, tools) == proof['libraries'], 'Changed library set')
    details = dict(source=source['identity'], source_report_sha256=sha(build / 'build-report.json'),
                   survey_sha256=sha(HERE / 'saves.py'), runner_sha256=sha(Path(__file__)),
                   sites=changes, gross_bytes=len(changes)*4, saved_bytes=saved,
                   short_before=source['short_calls_after'], relocation=relocation)
    report = dict(source, identity=identity, resources=resources, caller_saves=details,
                  artifacts=[dict(path=p.relative_to(QMK).as_posix(), sha256=sha(p), size=p.stat().st_size)
                             for p in files], short_calls_after=calls['saved_bytes'],
                  short_calls_sha256=sha(out / 'short-calls.json'), net_bytes=source['net_bytes'] + saved)
    (out / 'build-report.json').write_bytes(canonical(report))
    sites = {e['final_pc'] for e in changes + source['edits'] + source['tail_jumps']['sites']}
    safety = runtime(out, tools, identity, resources, parent.parent / 'final', sites)
    shutil.copytree(build / 'dce-input', out / 'dce-input')
    definition = Path('obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h')
    (out / definition).parent.mkdir(parents=True)
    shutil.copyfile(build / definition, out / definition)
    check_image(build, source['identity'])
    check_image(out, identity)
    print(len(changes), 'pairs,', len(code), 'CODE,', saved, 'saved, stack', safety['stack_bound'],
          identity['ihx_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'previous', 'parent', 'build', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    trial(*(p.resolve() for p in vars(args).values()))
