#!/usr/bin/env python3
"""Check all DPTR code-memory readers reached from shortened caller-save groups."""
from collections import Counter
import argparse
import json
from pathlib import Path
from saves import DIRECT, CALL, JUMP
from survey import short, ROOT, sha, load_json, config, require
from ledger import verify
from rgb_usb import emitted


def trace(build, changes, key):
    code = short.ihx_bytes(build / 'ajazz_ak820_vial.ihx')
    modules = short.modules(build / 'dce', code)
    pc = {r.address: (name, line, r) for name, m in modules.items() for line, r in m.instructions.items()}
    todo = [short.edge(pc[c[key]][2]) for c in changes]
    visited, rows, reads = set(), {}, Counter()
    require(not any(0xd700 <= a < 0xef80 for a in code), 'Unexpected NVM overlap')
    while todo:
        addr = todo.pop()
        if addr in visited:
            continue
        visited.add(addr)
        name, line, row = pc[addr]
        edge = short.edge(row)
        data = row.data
        op = data[0]
        if row.opcode == 'movc':
            require(data == b'\x93', 'Only DPTR-indexed MOVC expected')
            reads[row.function] += 1
        # Reject aliases of stack RAM and explicit SP operands, even if a
        # numeric direct address was used instead of the assembler name.
        direct = []
        if op in DIRECT or op in {0x25, 0x35, 0x45, 0x55, 0x65, 0x95, 0xb5, 0xc0, 0xe5} or 0xa8 <= op <= 0xaf:
            direct.append(data[1])
        if op == 0x85:
            direct.extend(data[1:])
        require(all(not (0x50 <= d <= 0x7f or d == 0x81) for d in direct), 'Direct stack access')
        if edge is not None:
            todo.append(edge)
        fallthrough = None
        if row.opcode not in JUMP | {'ret'}:
            fallthrough = addr + len(data)
            todo.append(fallthrough)
        def label(address):
            return pc[address][:2] if address is not None else None
        # Transfer widths can change. Every other operand, conditional
        # branch predicate and successor must agree instruction for instruction.
        operation = ('call' if row.opcode in CALL else 'jump' if row.opcode in JUMP
                     else data[:-1].hex() if edge is not None else data.hex())
        rows[name, line] = operation, label(edge), label(fallthrough)
    require(reads == {'read_offset': 1, 'eligible': 2, 'ak820_outline_0036': 1}, 'New code read')
    return rows, reads


def execute(fw):
    cases = {}
    require(not any(0x2000 <= a <= 0x2700 for a in fw.code), 'Scratch overlaps linked code')
    for shift in (0, 8):
        # The two observed bytes uniquely identify each valid offset.
        values = [(i >> shift) & 255 for i in range(0x1800)]
        cmd = fw.initialize() + fw.write('_page_valid', [0])
        for i in range(0, len(values), 32):
            cmd.append(emitted.memory('rom', 0xd700 + i, values[i:i+32]))
        offsets = [*range(0x1800), 0x1800, 0x1801, 0xffff]
        target = fw.address('_read_offset')
        for start in range(0, len(offsets), 32):
            program = []
            for index in range(start, min(start + 32, len(offsets))):
                offset, dest = offsets[index], 0x3000 + index
                program.extend([0x90, offset >> 8, offset & 255, 0x12, target >> 8, target & 255,
                                0xe5, 0x82, 0x90, dest >> 8, dest & 255, 0xf0])
            program.extend([0x02, 0x27, 0])
            for i in range(0, len(program), 32):
                cmd.append(emitted.memory('rom', 0x2000 + i, program[i:i+32]))
            cmd.append('run 0x2000 0x2700')
        cmd += fw.dump('offsets', 'xram', 0x3000, len(offsets))
        log, _ = fw.execute('offsets_' + str(shift), cmd)
        require(fw.extract(log, 'offsets', 0x3000, len(offsets)) == values + [0, 0, 0], 'READ offset')
        cases['offset_' + str(shift)] = len(offsets)
    # Isolate one row at a time. Exercise layer, required and forbidden
    # modifiers, single-modifier mode and the hide-on-deactivate option.
    cmd, expected = fw.initialize(), []
    target = fw.address('_eligible')
    for i in range(8):
        cmd.append('fill rom 0xde18 0xde67 0')
        for layer in range(6):
            for flags in (0, 8):
                row = [0, 0, 0, 0, 1 << layer, 0, 3, 4, 0, flags]
                cmd.append(emitted.memory('rom', 0xde18 + 10*i, row))
                for current, mods in [(layer, 3), (layer, 1), (layer, 7), ((layer + 1) % 6, 3), (6, 3)]:
                    cmd += fw.write('_current_layer', [current]) + fw.write('_current_mods', [mods])
                    dest = 0x3000 + len(expected)
                    expected.append(int(current == layer and (mods == 3 or (flags and mods == 1))))
                    cmd += [emitted.memory('rom', 0x2000, [0x90, 0, i, 0x12, target >> 8, target & 255,
                            0xe4, 0x33, 0x90, dest >> 8, dest & 255, 0xf0, 0x02, 0x27, 0]), 'run 0x2000 0x2700']
    cmd += fw.dump('rules', 'xram', 0x3000, len(expected))
    log, _ = fw.execute('rules', cmd)
    require(fw.extract(log, 'rules', 0x3000, len(expected)) == expected, 'Override field offset')
    cases['rules'] = len(expected)
    # There is a second local named _active in Combo. Use the actual
    # MOV DPTR operand in the override helper, never the first symbol match.
    ptr = fw.address('_ak820_outline_0149')
    require(fw.code[ptr] == 0x90, 'Unexpected _active load')
    active = (fw.code[ptr + 1] << 8) | fw.code[ptr + 2]
    cmd, expected = fw.initialize(), []
    for i in range(8):
        for hide in (0, 1):
            cmd.append('fill rom 0xde18 0xde67 0')
            cmd += [emitted.memory('rom', 0xde18 + 10*i + 9, [hide << 4]),
                    emitted.memory('xram', active, [i])]
            cmd += fw.write('_hidden', [0]) + fw.call('_deactivate')
            # Convert the bit flag to 0/1 and capture the cleared rule index.
            dest = 0x3000 + len(expected)
            stub = [0xa2, fw.address('_hidden'), 0xe4, 0x33, 0x90, dest >> 8, dest & 255, 0xf0,
                    0x90, active >> 8, active & 255, 0xe0, 0x90, dest >> 8, (dest + 1) & 255, 0xf0,
                    0x02, 0x27, 0]
            cmd += [emitted.memory('rom', 0x2000, stub), 'run 0x2000 0x2700']
            expected.extend([hide, 0xff])
    cmd += fw.dump('hidden', 'xram', 0x3000, len(expected))
    log, _ = fw.execute('hidden', cmd)
    require(fw.extract(log, 'hidden', 0x3000, len(expected)) == expected, 'Deactivate field offset')
    cases['deactivation'] = len(expected) // 2
    return cases


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'previous', 'build', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    sides = [args.previous.resolve(), args.build.resolve()]
    identities = [verify(args.generator, side)[1] for side in sides]
    details = load_json(args.build / 'build-report.json')['caller_saves']
    require(details['source'] == identities[0], 'Wrong parent')
    old, reads = trace(sides[0], details['sites'], 'call_pc')
    new, _ = trace(sides[1], details['sites'], 'final_pc')
    require(old == new, 'Callee code, successors or data operands changed')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    args.output.mkdir(parents=True)
    previous, actual = [execute(emitted.Firmware(b, sim, args.output / label))
                        for b, label in zip(sides, ('previous', 'current'))]
    require(previous == actual, 'Mismatched scenarios')
    result = dict(format='ak820-callee-check-1', runner_sha256=sha(Path(__file__)), simulator_sha256=sha(sim),
                  identities=identities, instructions=len(old), movc=reads, cases_per_image=actual,
                  hardware_validated=False, physical_device_commands=0, passed=True)
    (args.output / 'reads.json').write_text(json.dumps(result, indent=2) + '\n')
    print(len(old), reads, actual)
