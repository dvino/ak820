#!/usr/bin/env python3
"""Screen the linked image for possible follow-ups. This script makes no edits."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preserved
import measure
import optimizer
from link import IMAGE, config, load_json, require, sha, short, xdata


def straight_body(index, key, start, limit):
    """Use the linked helper, excluding jumps to shared tails and stack operations."""
    pc = start
    result = []
    while pc in index and pc <= start + limit:
        row = index[pc][2]
        if row.data == b'\x22':
            return result
        if (row.function != key[1:] or short.edge(row) is not None
                or row.opcode in ('jmp', 'reti', 'push', 'pop')
                or re.search(r'\bsp\b|@r[01]|@a\+|\b0x81\b', row.operand, re.I)):
            break
        result.append(row)
        pc += len(row.data)
    return []


def pointer(body, labels, index, entries, candidates):
    """Track only directly loaded XDATA pointers and simple register moves."""
    ptr = None
    for i, row in enumerate(body):
        if i and row.address in entries:
            ptr = None
        name, _, _ = index[row.address]
        if optimizer.data_load(name, row, labels):
            new = int.from_bytes(row.data[1:], 'big')
            if ptr is not None and new == ptr + 1 and short.eligible(name):
                candidates.append(row.address)
            ptr = new
        elif row.data == b'\xa3' and ptr is not None:
            ptr += 1
        elif len(row.data) == 1 and (row.data[0] in (0xe0, 0xf0, 0xe4)
                                     or 0xe8 <= row.data[0] <= 0xef or 0xf8 <= row.data[0] <= 0xff):
            continue
        else:
            ptr = None
    return ptr


def census(build):
    image = build / IMAGE
    before = load_json(build / 'build-report.json')['identity']
    measure.verify(build, before)
    short.validate_saved(build, image, load_json(build / 'short-calls.json'))
    code = short.ihx_bytes(image)
    symbols = short.code_symbols(image.with_suffix('.map'))
    modules = short.modules(build / 'dce', code)
    index = preserved._index(modules)
    entries = preserved._entries(modules, symbols, code)
    labels = xdata(build / 'dce')
    roots = load_json(build / 'runtime-stack.json')['roots']
    irq = set().union(*(v['reachable'] for k, v in roots.items() if k != '_main'))
    foreground = set(roots['_main']['reachable']) - irq
    manifest = load_json(build / 'dce/outlining.json')['selected_exact']
    calls = defaultdict(list)
    for pc, (_, _, row) in sorted(index.items()):
        if row.opcode in ('lcall', 'acall') and row.operand.startswith('_ak820_outline_'):
            require(short.edge(row) == symbols[row.operand], 'Unexpected helper target')
            calls[row.operand].append(row)
    require(set(calls) == {f'_ak820_outline_{i:04d}' for i in range(len(manifest))},
            'Outline inventory differs')

    def describe(pc, key):
        name, line, row = index[pc]
        return dict(module=name, line=line+1, caller=row.function, pc=pc, helper=key)

    tails, copies, inside, after = [], [], [], []
    count = 0
    for i, spec in enumerate(manifest):
        key = f'_ak820_outline_{i:04d}'
        body = straight_body(index, key, symbols[key], spec['body_bytes'])
        if not body or any(r.address in irq for r in body) or symbols[key] not in foreground:
            continue
        count += 1
        cost = sum(len(r.data) for r in body) + 1
        sites = [r for r in calls[key] if r.address in foreground and short.eligible(index[r.address][0])]
        pages = Counter((r.address + 2) & 0xf800 for r in sites if r.opcode == 'lcall')
        for page, long_calls in sorted(pages.items()):
            if long_calls > cost:
                copies.append(dict(helper=key, page=page, long_calls=long_calls,
                                   copy_bytes=cost, gross_bytes=long_calls-cost))
        loads = []
        end = pointer(body, labels, index, entries, loads)
        inside.extend(describe(pc, key) for pc in loads if pc in foreground)
        for call in sites:
            pc = call.address + len(call.data)
            if pc not in index or pc not in foreground or pc in entries:
                continue
            name, _, row = index[pc]
            if row.data == b'\x22' and not entries.intersection(range(call.address, pc)):
                tails.append(describe(call.address, key))
            if (end is not None and optimizer.data_load(name, row, labels)
                    and int.from_bytes(row.data[1:], 'big') == end + 1):
                after.append(describe(pc, key))
    measure.verify(build, before)
    return dict(format='ak820-foreground-outline-screen-1', image=sha(image), scanner=sha(Path(__file__)),
                helpers=len(manifest), screened_helpers=count, direct_calls=sum(map(len, calls.values())),
                call_then_return=tails, page_copies=copies, pointer_inside=inside, pointer_after=after,
                gross_bytes=dict(tail=len(tails), copies=sum(c['gross_bytes'] for c in copies),
                                 inside=2*len(inside), after=2*len(after)),
                note='Static candidates can overlap. No edits, placement, stack proof or net savings were tested.',
                hardware_validated=False, physical_device_commands=0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path, help='selected linked variant directory')
    args = parser.parse_args()
    sys.stdout.buffer.write(config.canonical(census(args.build.resolve())))
