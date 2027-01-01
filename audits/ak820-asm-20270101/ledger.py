#!/usr/bin/env python3
"""Attribute each occupied CODE byte to one verified listing or a CRT interval."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from survey import ROOT, require, short, sha, load_json
sys.path.insert(0, str(ROOT / 'audits/ak820-ralloc-20270101'))
from rgb_usb import verify


def ledger(control, build):
    identity = verify(control, build)[1]
    code = short.ihx_bytes(build / 'ajazz_ak820_vial.ihx')
    modules = short.modules(build / 'dce', code)
    symbols = short.code_symbols(build / 'ajazz_ak820_vial.map')
    stack = load_json(build / 'runtime-stack.json')
    roots = {k: set(v['reachable']) for k, v in stack['roots'].items()}
    roots['startup'] = set(load_json(build / 'startup.json')['reachable'])
    remaining = set(code)
    ownership, counts, outside, ops = Counter(), Counter(), Counter(), Counter()
    indirect, units = [], {}
    for module, data in sorted(modules.items()):
        functions = defaultdict(Counter)
        listing = (build / 'dce' / module).with_suffix('.rst')
        units[module] = dict(asm_sha256=sha(build / 'dce' / module), rst_sha256=sha(listing),
                             functions=functions, directives=Counter())
        for row in data.instructions.values():
            span = set(range(row.address, row.address + len(row.data)))
            require(span <= remaining, 'Overlapping instruction')
            remaining -= span
            func = row.function or '<unattributed>'
            owners = [name for name, pcs in roots.items() if row.address in pcs]
            ownership[','.join(sorted(owners)) or 'outside'] += len(span)
            if not owners:
                outside[f'{module}/{row.area}/{func}'] += len(span)
            if row.opcode == 'jmp' or '@a+pc' in row.operand.lower():
                indirect.append(dict(module=module, function=func, pc=row.address,
                                     instruction=row.opcode + ' ' + row.operand))
            counts['instructions'] += len(span)
            ops[row.opcode] += 1
            functions[func]['bytes'] += len(span)
            functions[func]['instructions'] += 1
            if row.opcode in ('push', 'pop', 'movx', 'movc', 'lcall', 'acall'):
                functions[func][row.opcode] += 1
    for module, unit in units.items():
        listing = (build / 'dce' / module).with_suffix('.rst')
        for line in listing.read_text().splitlines():
            if not re.match(r'^      [A-F0-9]{6} [A-F0-9]{2}', line):
                continue
            pc = int(line[6:12], 16)
            if pc not in remaining:
                continue
            data = bytes.fromhex(line[13:31].strip())
            directive = re.sub(r'^\d+\s+', '', line[34:].strip()).split()[0]
            require(directive in ('.db', '.byte'), f'Unknown directive {line}')
            for i, b in enumerate(data):
                require(code[pc + i] == b, 'Directive mismatch')
                remaining.remove(pc + i)
            counts['directives'] += len(data)
            unit['directives'][directive] += len(data)
    crt = {}
    for begin, end in [('s_GSINIT0', 's_GSINIT3'), ('s_GSINIT4', 's_GSINIT'),
                       ('___sdcc_external_startup', 's_CONST')]:
        span = set(range(symbols[begin], symbols[end]))
        require(span and span <= remaining, 'Unexpected CRT layout')
        remaining -= span
        crt[begin] = dict(start=symbols[begin], end_exclusive=symbols[end],
                          data=bytes(code[i] for i in sorted(span)).hex())
        counts['crt'] += len(span)
    require(not remaining and sum(counts.values()) == len(code), 'Unassigned CODE bytes')
    require(sum(ownership.values()) == counts['instructions'], 'Root accounting')
    return dict(format='ak820-ledger-1', runner_sha256=sha(Path(__file__)), identity=identity,
                occupied=len(code), bytes=counts, static_instruction_counts=ops,
                listed_bytes_by_root_set=ownership, listed_bytes_outside_roots=outside,
                computed_transfers=indirect, crt=crt, modules=units)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'build', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = ledger(args.generator.resolve(), args.build.resolve())
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(len(result['modules']), sum(result['static_instruction_counts'].values()), result['bytes'])
    print(result['listed_bytes_outside_roots'], result['computed_transfers'])
