#!/usr/bin/env python3
"""Read-only shortlist of simple caller saves with no visible callee write."""
import argparse
from collections import Counter
import json
from pathlib import Path
from survey import short, require, load_json, sha
from ledger import verify

CALL = {'acall', 'lcall'}
JUMP = {'sjmp', 'ajmp', 'ljmp'}
# Direct writes. MOV direct,direct encodes the destination last.
DIRECT = {0x05, 0x15, 0x42, 0x43, 0x52, 0x53, 0x62, 0x63, 0x75, 0x86, 0x87,
          *range(0x88, 0x90), 0xc5, 0xd0, 0xd5, 0xf5}
INDIRECT = {0x06, 0x07, 0x16, 0x17, 0x76, 0x77, 0xa6, 0xa7,
            0xc6, 0xc7, 0xd6, 0xd7, 0xf6, 0xf7}


def scan(generator, build):
    identity = verify(generator, build)[1]
    code = short.ihx_bytes(build / 'ajazz_ak820_vial.ihx')
    modules = short.modules(build / 'dce', code)
    pc, owners = {}, {}
    entries = set(short.code_symbols(build / 'ajazz_ak820_vial.map').values())
    for module, data in modules.items():
        entries.update(data.labels.values())
        for line, row in data.instructions.items():
            pc[row.address] = row
            owners[row.address] = (module, line + 1)
            entries.add(short.edge(row))
    roots = load_json(build / 'runtime-stack.json')['roots']
    irq = set().union(*(set(d['reachable']) for k, d in roots.items() if k != '_main'))
    main = set(roots['_main']['reachable'])

    def effects(start):
        pending, seen, writes = [start], set(), set()
        while pending:
            addr = pending.pop()
            if addr in seen:
                continue
            if addr not in pc or addr in irq or addr not in main:
                return None
            seen.add(addr)
            row = pc[addr]
            data = row.data
            op = data[0]
            if op in INDIRECT or row.opcode in ('jmp', 'reti') or '@a+pc' in row.operand:
                return None
            # Reject aliases of the stack or register bank, including reads
            # through internal RAM pointers. MOVX addresses external RAM.
            if (op in (0x26, 0x27, 0x36, 0x37, 0x46, 0x47, 0x56, 0x57,
                       0x66, 0x67, 0x86, 0x87, 0x96, 0x97, 0xb6, 0xb7, 0xe6, 0xe7)
                    or 'sp' in row.operand.lower().split(',')):
                return None
            if (op in (0x25, 0x35, 0x45, 0x55, 0x65, 0x85, 0x95, 0xb5, 0xc0, 0xe5)
                    or 0xa8 <= op <= 0xaf) and data[1] == 0x81:
                return None
            if op in DIRECT or op == 0x85:
                dest = data[2] if op == 0x85 else data[1]
                if dest in (0x81, 0xd0):
                    return None
                if dest < 32:
                    writes.add(dest % 8)
            if op in (0x10, 0x92, 0xb2, 0xc2, 0xd2) and data[1] in (0xd3, 0xd4):
                return None
            if op & 0xf8 in (0x08, 0x18, 0x78, 0xa8, 0xc8, 0xd8, 0xf8):
                writes.add(op & 7)
            dest = short.edge(row)
            if dest is not None:
                pending.append(dest)
            if row.opcode not in JUMP | {'ret'}:
                pending.append(addr + len(data))
        return sorted(writes), len(seen)

    found, calls, covered = [], Counter(), 0
    for addr, row in sorted(pc.items()):
        if row.opcode not in CALL or addr not in main or addr in irq or not short.eligible(owners[addr][0]):
            continue
        left, right, pairs = addr - 2, addr + len(row.data), []
        while left in pc and right in pc and pc[left].opcode == 'push' and pc[right].opcode == 'pop':
            if pc[left].data[1] != pc[right].data[1] or pc[left].data[1] >= 8:
                break
            if (left + 2 in entries or right in entries or
                    pc[left].function != row.function or pc[right].function != row.function):
                break
            pairs.append((left, right, pc[left].data[1]))
            left -= 2
            right += 2
        if not pairs:
            continue
        calls['simple_call_sites'] += 1
        calls['paired_registers'] += len(pairs)
        result = effects(short.edge(row))
        if result is None:
            calls['unresolved_sites'] += 1
            continue
        writes, count = result
        covered += len(pairs)
        for push, pop, reg in pairs:
            if reg not in writes:
                module, line = owners[addr]
                reasons = []
                if push in entries:
                    reasons.append('entry_at_push')
                if any(r.opcode == 'jmp' or 'pc' in r.operand.lower()
                       for r in modules[module].instructions.values() if r.function == row.function):
                    reasons.append('computed_or_pc_relative_caller')
                found.append(dict(module=module, line=line, caller=row.function, exclusions=reasons,
                                  push_line=owners[push][1], pop_line=owners[pop][1],
                                  target=row.operand, register=reg, push_pc=push, pop_pc=pop,
                                  call_pc=addr, visible_writes=writes, visited_instructions=count))
    require(identity == verify(generator, build)[1], 'Changed image')
    return dict(format='ak820-save-survey-1', runner_sha256=sha(Path(__file__)), identity=identity,
                examined=calls, resolved_pairs=covered, candidates=found, candidate_pairs=len(found),
                limits='Static filter only. Does not prove stack, ABI, IRQ safety or realized savings.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'build', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = scan(args.generator, args.build)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(result['examined'], result['resolved_pairs'], result['candidate_pairs'])
    print(Counter(r['target'] for r in result['candidates']).most_common(10))
