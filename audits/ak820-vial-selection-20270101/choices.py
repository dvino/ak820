"""Generate independent, ABI-compatible alternatives from the beta.1 action rules."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'ak820-actions-20270101'
sys.path.insert(0, str(PARENT))
import generate
from generate import OUTPUT, OVERRIDE, UNIT, standalone


def replace_once(program, old, new):
    hits = [i for i in range(len(program)) if program[i:i+len(old)] == old]
    if len(hits) != 1:
        raise ValueError(f'Unrecognized instruction sequence {old!r}')
    i = hits[0]
    return program[:i] + new + program[i+len(old):]


def outputs(stock, plane):
    yield 'stock', stock
    # Rotate [4,165) to the top of the byte. The addition now returns true
    # in carry. On a miss A is low-4, so the next endpoint is 195-4 away.
    direct = replace_once(stock,
        ['add a,#-4', 'add a,#-161', 'jnc 00104$', 'add a,#-30'],
        ['add a,#-165', 'add a,#161', 'jc 00106$', 'add a,#-191'])
    actions = plane[0x7c00:0x7d00]
    spans = [(lo, hi) for lo, hi, valid in generate.spans(actions) if valid]
    if spans != [(16, 22), (83, 88), (90, 96), (112, 116), (121, 124)]:
        raise ValueError('Unexpected 0x7c intervals')
    # A match can branch straight to RET on every interval. No SETB needed.
    before, runs = 0, []
    for lo, hi in spans[:-2]:
        runs += [f'add a,#{before-hi}', f'add a,#{hi-lo}', 'jc 00106$']
        before = lo
    tail = [f'add a,#{before-116}', 'add a,#4', 'jc 00106$',
            'add a,#-12', 'add a,#3', 'ret']
    yield 'carry', replace_once(direct, generate.page(actions), runs + tail)
    # After the first three misses A = low - 90. At low=112 the ADD
    # produces zero with carry set. For the six remaining valid values
    # (low - 113) & 0xf7 is 0..2. DEC and ANL preserve the ADD's carry,
    # so SUBB compares against 3 on both bands.
    fold = [f'add a,#{before-112}', 'jz 00106$', 'dec a', 'anl a,#247',
            'subb a,#2', 'ret']
    yield 'mask', replace_once(direct, generate.page(actions), runs + fold)
    # Reverse the last two bands to 0..2 and 8..11. Bit 3 distinguishes
    # the longer band. SUBB uses that bit to compare with 3 or 4.
    bits = [f'add a,#{before-124}', 'cpl a', 'mov c,acc.3', 'anl a,#247',
            'subb a,#3', 'ret']
    yield 'bit', replace_once(direct, generate.page(actions), runs + bits)


def overrides(stock):
    yield 'stock', stock
    # Every reject path now reaches RET with carry clear. CJNE against
    # zero clears even the caller's incoming carry for an empty trigger.
    checked = replace_once(stock,
        ['add a,#-4', 'add a,#-161', 'jc 00102$'],
        ['add a,#-165', 'add a,#161', 'jnc 00102$'])
    checked = replace_once(checked, ['jnz 00102$'], ['cjne a,#0,00102$'])
    checked = replace_once(checked, ['add a,#-32', 'jc 00102$'],
                           ['subb a,#32', 'jnc 00102$'])
    checked = replace_once(checked, ['add a,#-59', 'add a,#-8', 'jc 00102$'],
                           ['add a,#-67', 'add a,#8', 'jnc 00102$'])
    checked = replace_once(checked, generate.REJECT, ['00102$:', 'ret'])
    yield 'borrow', checked
    # Skip from row offset 3 to 9, including when the low address wraps.
    address = ['mov a,dpl', 'add a,#6', 'mov dpl,a', 'jnc 00105$',
               'inc dph', '00105$:', 'movx a,@dptr']
    yield 'skip', replace_once(checked, generate.OPTIONS, address)


def variants():
    planes = generate.truth()
    original, _ = generate.ranges(planes, folded=True)
    for o, left in outputs(original[OUTPUT], planes[0]):
        for k, right in overrides(original[OVERRIDE]):
            yield o + '-' + k, {OUTPUT: left, OVERRIDE: right}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    choices = dict(variants())
    parser.add_argument('variant', choices=choices)
    args = parser.parse_args()
    sys.stdout.writelines(standalone(choices[args.variant]))
