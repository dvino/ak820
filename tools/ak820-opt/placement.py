"""Try code-only object placements. The Rust solver scores each exact page layout."""
from bisect import bisect_right
from pathlib import Path
import re
import subprocess

from optimizer import require


def sections(text):
    """Only plain CSEG plus the existing overlaid register bank may move."""
    size = None
    movable = True
    for line in text.splitlines():
        if not line.startswith('A '):
            continue
        match = re.fullmatch(r'A (\S+) size ([\da-fA-F]+) flags ([\da-fA-F]+) addr ([\da-fA-F]+)', line)
        require(match, 'Unrecognized ASlink section')
        name, length, flags, addr = match.groups()
        length, flags, addr = map(lambda x: int(x, 16), (length, flags, addr))
        if name == 'CSEG':
            require(size is None and flags == 0x20 and not addr, 'Unexpected CSEG area')
            size = length
        elif length and (name, length, flags, addr) != ('REG_BANK_0', 8, 4, 0):
            movable = False
    return size or 0, bool(movable and size)


def segments(source, modules):
    sizes, starts, movable = {}, {}, []
    end = None
    for path in sorted(source.rglob('*.rel')):
        name = path.relative_to(source).with_suffix('.asm').as_posix()
        length, free = sections(path.read_text())
        rows = [r for r in modules[name].instructions.values() if r.area == 'CSEG']
        if not length:
            require(not rows, 'Unexpected empty segment')
            continue
        # A changed neighbor must not change a fall-through destination.
        require(rows and rows[-1].opcode in ('ret', 'reti', 'ljmp', 'ajmp', 'sjmp'),
                'Unproved segment exit in ' + name)
        begin = rows[-1].address + len(rows[-1].data) - length
        require(begin >= 0 and (end is None or begin == end), 'Noncontiguous CSEG in ' + name)
        sizes[name], starts[name] = length, begin
        end = begin + length
        if free:
            movable.append(name)
    require(sizes, 'Missing linked CSEG objects')
    return sizes, starts, movable


def solve(binary, stream):
    reply = subprocess.run([binary, 'pages'], input=stream, text=True, capture_output=True,
                           timeout=30, check=True)
    sites = [int(x, 16) for x in reply.stdout.splitlines()]
    require(sites and sites == sorted(set(sites)), 'Invalid short transfer selection')
    return sites


def place(source, modules, by_pc, binary, out):
    sizes, starts, movable = segments(source, modules)
    order = list(sizes)
    bounds = list(starts.values())
    end = bounds[-1] + sizes[order[-1]]

    def owner(addr):
        require(addr >= bounds[0], 'Transfer outside CSEG')
        return order[bisect_right(bounds, addr) - 1] if addr < end else None

    edges = [(pc, c['baseline_target'], owner(pc), owner(c['baseline_target']))
             for pc, c in by_pc.items() if c['baseline_target'] >= 0x3000]

    def score(seq):
        addr = bounds[0]
        shift = {None: 0}  # Library code follows all objects.
        for name in seq:
            shift[name] = addr - starts[name]
            addr += sizes[name]
        rows = sorted((p + shift[m], t + shift[n], p) for p, t, m, n in edges)
        stream = ''.join(f'{p:04x} {t:04x}\n' for p, t, _ in rows)
        selected = solve(binary, stream)
        original = {p: pc for p, _, pc in rows}
        return sorted(original[p] for p in selected), stream

    best, stream = score(order)
    (out / 'transfers.txt').write_text(stream)
    initial = len(best)
    moves = []
    # One deterministic sweep. Keep the first object fixed for ASlink's
    # area order. On ties retain the current layout, then prefer later slots.
    for name in movable:
        if order[0] == name:
            continue
        rest = [item for item in order if item != name]
        original_score = len(best)
        for i in range(len(rest), 0, -1):
            seq = rest[:i] + [name] + rest[i:]
            if seq == order:
                continue
            sites, candidate = score(seq)
            if len(sites) > len(best):
                best, stream, order = sites, candidate, seq
        if len(best) > original_score:
            moves.append(dict(module=name, after=order[order.index(name)-1], savings=len(best)-original_score))
    (out / 'placed-transfers.txt').write_text(stream)
    return best, dict(initial=initial, moves=moves, order=order)


def objects(tree, placement):
    files = sorted(tree.rglob('*.rel'))
    if placement:
        for move in placement['moves']:
            path, anchor = [tree / Path(move[k]).with_suffix('.rel') for k in ('module', 'after')]
            require(sections(path.read_text())[1], 'Placement changed a non-code area')
            files.remove(path)
            files.insert(files.index(anchor) + 1, path)
        require([p.relative_to(tree).with_suffix('.asm').as_posix() for p in files
                 if sections(p.read_text())[0]] == placement['order'], 'Wrong final object order')
    return files
