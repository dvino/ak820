#!/usr/bin/env python3
"""Replay the measured AK820 offline link variants from an authenticated build."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOLS = ROOT / 'tools' / 'ak820-opt'
sys.path.insert(0, str(TOOLS))

import experiment as ex
from optimizer import apply, blocks, plan, require, short, xdata

BASE_IHX = '812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b'
RUST_IHX = '03adc0e5e0cc76fe63211958cf29038f565878cc1860fe31453ba1371d36a6e9'
DEAD_IHX = '0784992744cd894d3ff4911ea135b8b5f3747b11411c86a75d69714f3407c3f7'

# Each tuple fixes the measured call site and the exact surrounding register
# saves/restores. A removed restore must be followed by an overwrite first.
REMOVALS = (
    ('eeprom_driver.asm', 438, 'eeprom_update_byte', '_eeprom_write_byte', '01234567', '4567'),
    ('ak820_nvm.asm', 1204, 'ak820_eeprom_write_block_xdata', '_load_page', '1234567', '32'),
    ('ak820_macro.asm', 836, 'ak820_macro_write', '_parse_byte', '0123', '456732'),
    ('quantum/dynamic_keymap.asm', 1891, 'ak820_dynamic_read_buffer',
     '_ak820_eeprom_read_block_xdata', '67', '76'),
)


def authenticate(base, tools):
    image = base / ex.IMAGE
    require(ex.sha(image) == BASE_IHX, 'Input is not the measured v0.7.0-beta.1 image')
    saved = ex.load_json(base / 'short-calls.json')
    short.validate_saved(base, image, saved)
    inspected = ex.config.inspect(base, tools)
    require(inspected['identity']['ihx_sha256'] == BASE_IHX and
            inspected['configuration']['profile'] == 'main',
            'Input build identity or profile differs')
    return inspected


def build_optimizer(target):
    subprocess.run(['cargo', 'build', '--locked', '--offline', '--release',
                    '--target-dir', target], cwd=TOOLS, check=True)
    return target / 'release' / 'ak820-opt'


def rust_variant(base, out, tools, binary, before):
    source = base / 'shortcalls-input'
    old = base / 'shortcalls' / 'baseline.ihx'
    data = short.ihx_bytes(old)
    symbols = short.code_symbols(old.with_suffix('.map'))
    modules = short.modules(source, data)
    labels = xdata(source)
    protected = ex.load_json(base / 'parameter-spills-context.json')['protected_modules']
    edits = plan(blocks(modules, symbols, protected, labels), binary, out)
    gross = sum(len(bytes.fromhex(e['old'])) - len(bytes.fromhex(e['new'])) for e in edits)
    expected = apply(source, out / 'shortcalls-input', modules, edits)
    calls = ex.relink(out, tools, out / 'shortcalls-input', binary)
    require(calls['verified_control_flow_edges'] == 6025,
            'Rust-only short-call control-flow evidence differs')

    intermediate = out / 'shortcalls' / 'baseline.ihx'
    adjusted = short.ihx_bytes(intermediate)
    require(len(data) - len(adjusted) == gross, 'Unexpected Rust-only CODE delta')
    relocation = short.verify(expected, short.modules(out / 'shortcalls-input', adjusted),
                              symbols, short.code_symbols(intermediate.with_suffix('.map')), [])
    image = out / ex.IMAGE
    code = short.ihx_bytes(image)
    require(ex.sha(image) == RUST_IHX, 'Rust-only IHX differs from measured image')
    final = short.modules(out / 'dce', code)
    require(xdata(out / 'shortcalls-input') == xdata(out / 'dce') == labels,
            'Rust-only XDATA addresses changed')
    for edit in edits:
        row = final[edit['module']].instructions[edit['line'] - 1]
        require(row.data.hex() == edit['new'], 'Rust-only final instruction differs')
        edit['final_pc'] = row.address
    resources = ex.config.memory_report(
        code, ex.config.linked_symbols(image.with_suffix('.map')),
        image.with_suffix('.mem').read_text())
    require(resources['xram'] == before['resources']['xram'] and
            resources['internal_ram']['initial_sp'] == before['resources']['internal_ram']['initial_sp'],
            'Rust-only RAM allocation changed')
    net = before['resources']['code_bytes'] - len(code)
    require(net == gross + calls['saved_bytes'] - before['short_calls']['saved_bytes'],
            'Rust-only CODE accounting differs')
    identity = {p.suffix[1:] + '_sha256': ex.sha(p)
                for p in (image, image.with_suffix('.map'), image.with_suffix('.mem'))}
    proof = ex.runtime(out, tools, identity, resources, base,
                       {edit['final_pc'] for edit in edits})
    require(proof['passed'], 'Rust-only runtime proof failed')
    report = dict(identity=identity, resources=resources, relocation=relocation,
                  edits=edits, gross_bytes=gross, net_bytes=net,
                  short_calls_after=calls['saved_bytes'],
                  stack_bound=proof['stack_bound'], stack_capacity=proof['stack_capacity'])
    (out / 'replay.json').write_bytes(ex.config.canonical(report))
    return report


def remove_redundant_pairs(source, dest, modules, symbols):
    entries = set(symbols.values())
    for module in modules.values():
        entries.update(module.labels.values())
        entries.update(short.edge(ins) for ins in module.instructions.values())
    short.write_tree(source, dest, [])
    changes = []
    for name, lineno, function, callee, inner, later in REMOVALS:
        module = modules[name]
        lines = list(module.instructions)
        where = lines.index(lineno - 1)
        call = module.instructions[lineno - 1]
        require(call.opcode == 'lcall' and call.operand == callee and call.function == function and
                short.edge(call) == short.resolve(module, function, callee, symbols),
                'Measured call site changed: ' + name)
        sequence = lines[where - len(inner):where + 1 + len(inner)]
        previous = None
        for line in sequence:
            row = module.instructions[line]
            require(row.function == function and row.area == 'CSEG' and row.address not in entries and
                    (previous is None or previous == row.address),
                    'Measured call neighborhood changed: ' + name)
            previous = row.address + len(row.data)
        overwritten = {}
        for offset, register in enumerate(inner + later, 1):
            row = module.instructions[lines[where + offset]]
            require(row.data == bytes((0xd0, int(register))) and row.operand == 'ar' + register and
                    row.function == function and
                    row.address == module.instructions[lines[where + offset - 1]].address +
                    len(module.instructions[lines[where + offset - 1]].data),
                    'Measured register restore changed: ' + name)
            if offset > len(inner):
                overwritten[register] = lines[where + offset] + 1
        for offset, register in enumerate(inner, 1):
            push_line = lines[where - offset]
            push = module.instructions[push_line]
            require(push.data == bytes((0xc0, int(register))) and push.operand == 'ar' + register,
                    'Measured register save changed: ' + name)
            if register not in overwritten:
                continue
            pop_line = lines[where + offset]
            changes.append(dict(module=name, function=function, callee=callee,
                                register='R' + register, push_line=push_line + 1,
                                pop_line=pop_line + 1, overwritten_at=overwritten[register]))
            for line in (push_line, pop_line):
                module.source[line] = '; Offline dead restoration replay.\n'
                del module.instructions[line]
        (dest / name).write_text(''.join(module.source))
    require(len(changes) == 10, 'Expected exactly 10 redundant PUSH/POP pairs')
    return changes


def dead_variant(base, out, tools, binary, parent):
    require(ex.sha(base / ex.IMAGE) == BASE_IHX, 'Original beta.1 input changed')
    source = out.parent / 'rust' / 'shortcalls-input'
    old = out.parent / 'rust' / 'shortcalls' / 'baseline.ihx'
    data = short.ihx_bytes(old)
    symbols = short.code_symbols(old.with_suffix('.map'))
    modules = short.modules(source, data)
    labels = xdata(source)
    dest = out / 'shortcalls-input'
    changes = remove_redundant_pairs(source, dest, modules, symbols)
    calls = ex.relink(out, tools, dest, binary)
    intermediate = out / 'shortcalls' / 'baseline.ihx'
    adjusted = short.ihx_bytes(intermediate)
    require(len(data) - len(adjusted) == 4 * len(changes),
            'Unexpected dead-restoration CODE delta')
    relocation = short.verify(modules, short.modules(dest, adjusted), symbols,
                              short.code_symbols(intermediate.with_suffix('.map')), [])
    image = out / ex.IMAGE
    code = short.ihx_bytes(image)
    require(ex.sha(image) == DEAD_IHX, 'Rust plus dead-restoration IHX differs from measured image')
    final = short.modules(out / 'dce', code)
    require(xdata(dest) == xdata(out / 'dce') == labels, 'Final XDATA addresses changed')
    sites = set()
    for edit in parent['edits']:
        row = final[edit['module']].instructions[edit['line'] - 1]
        require(row.data.hex() == edit['new'], 'Rust edit differs in combined image')
        sites.add(row.address)
    for name, lineno, *_ in REMOVALS:
        sites.add(final[name].instructions[lineno - 1].address)
    resources = ex.config.memory_report(
        code, ex.config.linked_symbols(image.with_suffix('.map')),
        image.with_suffix('.mem').read_text())
    require(resources['xram'] == parent['resources']['xram'] and
            resources['internal_ram']['initial_sp'] == parent['resources']['internal_ram']['initial_sp'],
            'Combined RAM allocation changed')
    net = parent['resources']['code_bytes'] - len(code)
    require(net == 40 + calls['saved_bytes'] - parent['short_calls_after'],
            'Combined CODE accounting differs')
    identity = {p.suffix[1:] + '_sha256': ex.sha(p)
                for p in (image, image.with_suffix('.map'), image.with_suffix('.mem'))}
    proof = ex.runtime(out, tools, identity, resources, base, sites)
    require(proof['passed'], 'Combined runtime proof failed')
    report = dict(identity=identity, resources=resources, relocation=relocation,
                  removed_pairs=changes, net_bytes=net, short_calls_after=calls['saved_bytes'],
                  stack_bound=proof['stack_bound'], stack_capacity=proof['stack_capacity'])
    (out / 'replay.json').write_bytes(ex.config.canonical(report))
    return report


def show(label, report, out):
    resources = report['resources']
    ihx = out / ex.IMAGE
    print(f"{label}: CODE={resources['code_bytes']} IHX-file={ihx.stat().st_size} "
          f"XDATA={resources['xram']['start']:#x}-{resources['xram']['end_inclusive']:#x} "
          f"stack={report['stack_bound']}/{report['stack_capacity']} "
          f"IHX={report['identity']['ihx_sha256']}",
          flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path, help='existing v0.7.0-beta.1 main build directory')
    base = parser.parse_args().main.resolve()
    require(base.is_dir(), 'Main build directory does not exist')
    tools = ex.config.validate_tools(ex.ROOT / 'toolchains' / 'sdcc-4.6.0')
    before = authenticate(base, tools)
    with TemporaryDirectory(prefix='ak820-stack-layout-replay-') as temporary:
        temp = Path(temporary)
        source_hashes = ex.optimizer_sources()
        binary = build_optimizer(temp / 'cargo')
        binary_hash = ex.sha(binary)
        rust_out = temp / 'rust'
        rust_out.mkdir()
        rust = rust_variant(base, rust_out, tools, binary, before)
        require(ex.optimizer_sources() == source_hashes and ex.sha(binary) == binary_hash,
                'Optimizer source or binary changed during replay')
        dead_out = temp / 'dead'
        dead_out.mkdir()
        dead = dead_variant(base, dead_out, tools, binary, rust)
        require(ex.optimizer_sources() == source_hashes and ex.sha(binary) == binary_hash,
                'Optimizer source or binary changed during replay')
        show('Rust-only', rust, rust_out)
        show('Rust + 10 redundant PUSH/POP pairs removed', dead, dead_out)
    print('Replay outputs were removed with the temporary directory.', flush=True)


if __name__ == '__main__':
    main()
