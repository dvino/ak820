#!/usr/bin/env python3
"""Inventory all relocated instruction rows and screen return sites. No rewriting."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/ak820-sdcc'))
from check import check_image, config, load_json, require, sha, short

LEAF_OPS = set('mov movx movc inc dec add addc subb clr cpl anl orl xrl rl rr rlc rrc swap mul div xch'.split())


def inventory(build):
    report = load_json(build / 'build-report.json')
    identity = report['identity']
    check_image(build, identity)
    stack = load_json(build / 'runtime-stack.json')
    proof = config.combine_runtime_safety(stack, load_json(build / 'startup.json'),
                                          load_json(build / 'irq/results.json'), identity,
                                          report['resources']['internal_ram'], config.runtime_source_snapshot())
    require(proof['passed'] and proof == load_json(build / 'safety.json'), 'Stale stack proof')
    code = short.ihx_bytes(build / 'ajazz_ak820_vial.ihx')
    modules = short.modules(build / 'dce', code)
    entries = set(short.code_symbols(build / 'ajazz_ak820_vial.map').values())
    irq = set().union(*(set(row['reachable']) for root, row in stack['roots'].items() if root != '_main'))
    protected = set(load_json(build.parent / 'final/parameter-spills-context.json')['protected_modules'])
    counts, groups, sizes = Counter(), defaultdict(Counter), Counter()
    seen, lines, sources, targets = set(), {}, {}, Counter()
    for module, data in modules.items():
        entries.update(data.labels.values())
        sources[module] = sha(build / 'dce' / module)
        for line, row in sorted(data.instructions.items()):
            span = set(range(row.address, row.address + len(row.data)))
            require(not (span & seen), 'Overlapping listing rows')
            seen.update(span)
            lines[row.address] = module, line + 1, row
            edge = short.edge(row)
            if edge is not None:
                entries.add(edge)
            if row.opcode in ('lcall', 'acall'):
                targets[edge] += 1
            counts[row.opcode] += 1
            sizes[module] += len(row.data)
            groups[module][row.function or '<unattributed>'] += len(row.data)
    # This is a conservative shortlist, not proof of interchangeability.
    # An indirect entry or a computed jump can still require the original RET.
    tails = []
    for pc, (module, line, row) in sorted(lines.items()):
        ret = pc + len(row.data)
        if row.opcode not in ('acall', 'lcall') or ret not in lines:
            continue
        owner, _, following = lines[ret]
        if module != owner or following.opcode != 'ret':
            continue
        target = short.edge(row)
        reasons = []
        if ret in entries:
            reasons.append('return_has_entry')
        if module in protected or not short.eligible(module) or row.area != 'CSEG':
            reasons.append('module_or_section')
        if pc in irq or ret in irq or target in irq:
            reasons.append('interrupt_reachable')
        if not re.fullmatch(r'_ak820_outline_\d+', row.operand):
            reasons.append('other_callee')
        pos = target
        while pos in lines:
            item = lines[pos][2]
            if item.function != row.operand[1:] or item.area != 'CSEG':
                break
            if item.opcode == 'ret':
                pos = None
                break
            if item.opcode not in LEAF_OPS or 'sp' in item.operand.split(',') or '@a+pc' in item.operand:
                break
            pos += len(item.data)
        if pos is not None:
            reasons.append('not_simple_leaf')
        tails.append(dict(module=module, function=row.function, line=line, pc=pc, opcode=row.opcode,
                          target=target, helper=row.operand, return_pc=ret, exclusions=reasons))
    require(len(code) == report['resources']['code_bytes'] and sum(sizes.values()) == len(seen), 'Byte count')
    uncovered = sorted(set(code) - seen)
    other = []
    for pc in uncovered:
        if other and other[-1][1] == pc:
            other[-1][1] += 1
        else:
            other.append([pc, pc + 1])
    require(sum(end - start for start, end in other) == len(uncovered), 'Unattributed bytes')
    check_image(build, identity)
    return dict(format='ak820-asm-survey-1', runner_sha256=sha(Path(__file__)), identity=identity,
                profile=report['configuration']['profile'], occupied=len(code), modules=len(modules),
                asm_sha256=sources, instructions=len(lines), instruction_bytes=len(seen), opcodes=counts,
                per_module={k: dict(instruction_bytes=sizes[k], functions=dict(groups[k].most_common()))
                            for k in sorted(modules)},
                unclassified_bytes=len(uncovered), unclassified_half_open_ranges=other,
                call_sites=[dict(target=k, sites=v, function=lines[k][2].function if k in lines else None)
                            for k, v in targets.most_common()],
                tail_count=len(tails), tail_shortlist=sum(not t['exclusions'] for t in tails), tails=tails,
                limits=['Static call sites, not execution frequencies. Source headings group listing rows.',
                        'Unclassified bytes may include constants, tables and library or startup code.',
                        'A tail candidate still needs control-flow, stack, relocation and timing checks.'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    args = parser.parse_args()
    print(json.dumps(inventory(args.build.resolve()), indent=2))
