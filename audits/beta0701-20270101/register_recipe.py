"""Reproduce the register substitutions from two main SDCC 4.6.0 seed trees."""
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import sys

IRQ = {'ak820_board.asm', 'ak820_timer.asm', 'protocol/ch555/usb_ak820.asm'}

def generate(stock, allocator):
    result = {}
    for path in sorted(stock.rglob('*.asm')):
        name = path.relative_to(stock).as_posix()
        if name in IRQ or name.startswith('.build/'):
            continue
        left, right = path.read_bytes(), (allocator / name).read_bytes()
        if left == right:
            continue
        old, new = (text.decode('utf-8').splitlines(keepends=True) for text in (left, right))
        edits = [[i, ''.join(old[i:j]), ''.join(new[k:l])] for tag,i,j,k,l in
                 SequenceMatcher(None,old,new,autojunk=False).get_opcodes() if tag != 'equal']
        result[name] = dict(before=sha256(left).hexdigest(),after=sha256(right).hexdigest(),edits=edits)
    return result

if __name__ == '__main__':
    a,b = map(Path, sys.argv[1:])
    print(json.dumps(generate(a,b),indent=2,sort_keys=True))
