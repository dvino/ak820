"""Generate the relocatable 8051 Vial action validators or run as a library."""
from itertools import groupby
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'qmk-8051-ak820/util'))
import ak820_extension_settings as codec

OUTPUT = 'ak820_output_valid'
OVERRIDE = 'ak820_key_override_valid'
MODULE = {OUTPUT: 'ak820_combo.asm', OVERRIDE: 'ak820_key_override.asm'}
UNIT = 'ak820_vial_actions.asm'
DOMAINS = ('combo_and_tap_dance', 'override_replacement')


def truth():
    return (bytes(codec.generated_output_valid(i) for i in range(65536)),
            bytes(codec.output_valid(i, False) for i in range(65536)))


def spans(values):
    """Half-open runs, in increasing order."""
    start = 0
    for value, items in groupby(values):
        stop = start + sum(1 for _ in items)
        yield start, stop, value
        start = stop


def classes(plane):
    """Factor equal rows and columns. Keep one two-bit answer per class pair."""
    def partition(items):
        groups = {}
        ids = bytes(groups.setdefault(key, len(groups)) for key in items)
        return ids, [ids.index(k) for k in range(len(groups))]

    high, rows = partition(plane[i:i+256] for i in range(0, 65536, 256))
    low, cols = partition(plane[i::256] for i in range(256))
    cells = [plane[256 * h + l] for h in rows for l in cols]
    if len(cells) > 256 or any(n > 3 for n in cells):
        raise ValueError('Matrix will not fit the byte index')
    packed = sum(n << (2*i) for i, n in enumerate(cells)).to_bytes((len(cells)+3)//4, 'little')
    return bytes(x * len(cols) for x in high), low, packed


# DPTR walks the XDATA row without assuming page alignment.
# Validate trigger (zero or 4..164), then load replacement low into R5, high into A.
ROW = [
    'movx a,@dptr', 'jz 00101$', 'add a,#-4', 'add a,#-161', 'jc 00102$',
    '00101$:', 'inc dptr', 'movx a,@dptr', 'jnz 00102$',
    'inc dptr', 'movx a,@dptr', 'mov r5,a', 'inc dptr', 'movx a,@dptr',
]
OPTIONS = ['inc dptr'] * 6 + ['movx a,@dptr']
REJECT = ['00102$:', 'clr c', 'ret']


def matrix(planes):
    """Shared MOVC classifier. R5/R6 are low/high, R7 selects the result bit."""
    high, low, packed = classes(bytes(x | y << 1 for x, y in zip(*planes, strict=True)))
    def endpoints(values):
        return bytes(b for _, end, k in spans(values) for b in (end - 1, k))

    tables = {'_action_high': endpoints(high), '_action_low': endpoints(low),
              '_action_bits': packed}
    # The output validator must preserve DPTR, B and all bank-zero registers.
    saved = ('dpl', 'dph', 'ar5', 'ar6', 'ar7')
    combo = [f'push {r}' for r in saved] + [
        'mov r5,dpl', 'mov r6,dph', 'mov r7,#0', 'lcall _action_matrix',
        *(f'pop {r}' for r in reversed(saved)), 'ret',
        '_action_matrix::',
        'mov dptr,#_action_high', 'lcall _action_class', 'xch a,r5', 'mov r6,a',
        'mov dptr,#_action_low', 'lcall _action_class', 'add a,r5',
        'mov r5,a', 'anl a,#3', 'rl a', 'add a,r7', 'inc a', 'mov r7,a',
        'mov a,r5', 'rr a', 'rr a', 'anl a,#63',
        'mov dptr,#_action_bits', 'movc a,@a+dptr',
        '00003$:', 'rrc a', 'djnz r7,00003$', 'ret',
        # Read pairs (last byte in run, class). The final limit is always 255.
        '_action_class:', '00001$:', 'clr a', 'movc a,@a+dptr', 'inc dptr',
        'clr c', 'subb a,r6', 'jnc 00002$', 'inc dptr', 'sjmp 00001$',
        '00002$:', 'clr a', 'movc a,@a+dptr', 'ret',
    ]
    for name, data in tables.items():
        combo.append(name + ':')
        for i in range(0, len(data), 5):
            combo.append('.db ' + ','.join(str(x) for x in data[i:i+5]))
    override = ['.globl _action_matrix'] + ROW + ['mov r6,a'] + OPTIONS + [
        'jb acc.6,00102$', 'mov r7,#1', 'ljmp _action_matrix',
    ] + REJECT
    return {OUTPUT: combo, OVERRIDE: override}, tables


def subtract(n):
    return [f'add a,#{-n}'] if n else []


def prefix(plane, override, folded=False):
    """Specialize the regular modifier pages and the one exceptional high byte."""
    pages = [plane[h*256:(h+1)*256] for h in range(256)]
    limit = pages.index(bytes(256))
    exceptions = [h for h in range(limit) if pages[h] != pages[0]]
    if exceptions != [16] or limit != 32:
        raise ValueError('Modifier prefix shape changed')
    regular, special = pages[0], pages[16]
    if any(b > a for a, b in zip(regular, special)):
        raise ValueError('Unexpected exceptional-only key')
    tests = [(i, j, b) for i, j, b in spans(bytes(a+b for a, b in zip(regular, special))) if b]
    if tests[0] != (0, 1, 1) or tests[-1][2] != (1 if override else 2):
        raise ValueError('Unexpected end ranges')
    if override:
        asm = ROW + ['add a,#-32', 'jc 00102$', 'mov a,r5']
    else:
        asm = ['mov a,dph', 'add a,#-32', 'jc 00105$', 'mov a,dpl']
    asm.append('jz 00103$')
    previous = 0
    for start, end, value in tests[1:-1]:
        asm += subtract(start - previous) + subtract(end - start)
        asm.append('jnc 00103$' if value == 1 else 'jnc 00104$')
        previous = end
    start, end, _ = tests[-1]
    if override:
        asm += subtract(start - previous) + subtract(end - start) + ['jc 00102$']
        asm += ['00103$:', 'movx a,@dptr', 'cjne a,#16,00104$'] + REJECT
        asm += ['00104$:'] + OPTIONS + ['mov c,acc.6', 'cpl c', 'ret']
        if any(plane[256*limit:]):
            raise ValueError('Key Override has non-modifier pages')
    else:
        # The preceding JNC fell through, so carry is one. SUBB includes it.
        if previous != start:
            raise ValueError('Expected adjacent final spans')
        asm += [f'subb a,#{end-start-1}', 'ret',
                '00103$:', 'mov a,dph', 'cjne a,#16,00104$'] + REJECT
        asm += ['00104$:', 'setb c', '00106$:', 'ret', '00105$:']
        if not folded:
            asm.append('mov a,dph')
    return asm


def page(values):
    """CJNE equality leaves C=0. Fold ignored bits or test consecutive intervals."""
    intervals = [(i, j) for i, j, passed in spans(values) if passed]
    if len(intervals) == 1 and not intervals[0][0]:
        return [f'subb a,#{intervals[0][1]}', 'ret']
    mask = sum(1 << bit for bit in range(8)
               if any(v != values[i ^ (1 << bit)] for i, v in enumerate(values)))
    cutoff = intervals[0][1]
    if all(((i & mask) < cutoff) == v for i, v in enumerate(values)):
        return [f'anl a,#{mask}', f'subb a,#{cutoff}', 'ret']
    asm = []
    previous = 0
    for start, end in intervals[:-1]:
        if not start:
            asm += [f'subb a,#{end}', 'jc 00106$']
        else:
            asm += subtract(start-previous) + subtract(end-start) + ['jnc 00104$']
        previous = end
    # Rotate the final interval to the top of the byte. The addition returns
    # the result directly in carry, with no conditional branch.
    start, end = intervals[-1]
    return asm + subtract(end-previous) + [f'add a,#{end-start}', 'ret']


def ranges(planes, folded=False):
    output, override = planes
    # In the folded form, A still holds the high byte minus 32 at dispatch.
    asm = prefix(output, False, folded)
    active = {h: output[h*256:(h+1)*256] for h in range(32, 256) if any(output[h*256:(h+1)*256])}
    # Retain the baseline order of special pages when comparing cycle counts.
    order = [0x50, 0x52, 0x77, 0x70, 0x78, 0x7c]
    if set(active) != set(order):
        raise ValueError('Special pages changed')
    for i, high in enumerate(order):
        last = i == len(order)-1
        skip = '00102$' if last else f'{110 + i:05d}$'
        asm += [f'cjne a,#{high - 32 if folded else high},{skip}', 'mov a,dpl'] + page(active[high])
        if not last:
            asm.append(skip + ':')
    return {OUTPUT: asm, OVERRIDE: prefix(override, True)}, {}


def generate(kind):
    planes = truth()
    if kind == 'matrix':
        return matrix(planes)
    if kind == 'override':
        return {OVERRIDE: prefix(planes[1], True)}, {}
    if kind in ('ranges', 'folded', 'unit'):
        return ranges(planes, folded=kind != 'ranges')
    raise ValueError('Unknown generator: ' + kind)


def lines(program):
    return [('' if s.endswith(':') else '\t') + s + '\n' for s in program]


def standalone(assembly):
    """A plain CSEG object may move independently of every XDATA allocation."""
    text = ['; Generated by generate.py for the AK820 main profile.\n',
            '\t.module ak820_vial_actions\n', '\t.area CSEG (CODE)\n']
    abi = {OUTPUT: 'DPTR = action. Preserve DPTR, B and R0..R7. Return validity in carry.',
           OVERRIDE: 'DPTR = ten-byte XDATA row. Uses A, R5 and DPTR. Return validity in carry.'}
    for fn, program in assembly.items():
        text.extend([f'; {abi[fn]}\n', f'\t.globl _{fn}\n', f'; function {fn}\n', f'_{fn}:\n'])
        text.extend(lines(program))
    return text


if __name__ == '__main__':
    sys.stdout.writelines(standalone(generate('unit')[0]))
