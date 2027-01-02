"""Source-bound register allocation and XDATA layout of the main profile."""
from hashlib import sha256
import json
from pathlib import Path


def registers(tree):
    """Apply the inspected SDCC allocator differences to exact stock emission.

    The auxiliary compiler is needed to regenerate, never to consume the
    recipe. Keep the three interrupt modules on the pinned stock compiler.
    """
    recipe = json.loads(Path(__file__).with_name('ak820_register_recipe.json').read_bytes())
    for module, row in recipe.items():
        path = tree / module
        if (module in ('ak820_board.asm', 'ak820_timer.asm', 'protocol/ch555/usb_ak820.asm')
                or not path.resolve().is_relative_to(tree.resolve()) or path.suffix != '.asm'):
            raise ValueError('Unexpected register allocation target ' + module)
        source = path.read_bytes()
        if sha256(source).hexdigest() != row['before']:
            raise ValueError('Recheck register allocation for ' + module)
        lines = source.decode('utf-8').splitlines(keepends=True)
        for start, old, new in reversed(row['edits']):
            end = start + len(old.splitlines())
            if ''.join(lines[start:end]) != old:
                raise ValueError('Changed register allocation preimage ' + module)
            lines[start:end] = new.splitlines(keepends=True)
        output = ''.join(lines).encode('utf-8')
        if sha256(output).hexdigest() != row['after']:
            raise ValueError('Register allocation differs for ' + module)
        path.write_bytes(output)


def snapshot(tree):
    """Bind all ASM, including the generated unit under the private build path."""
    result = {}
    for path in sorted(tree.rglob('*.asm')):
        name = path.relative_to(tree).as_posix()
        if path.name == 'default_keyboard.asm':
            if not name.endswith('/obj_ajazz_ak820_vial/src/default_keyboard.asm'):
                raise ValueError('Unexpected generated keyboard module')
            name = 'generated/default_keyboard.asm'
        if name in result:
            raise ValueError('Duplicate assembly module ' + name)
        result[name] = sha256(path.read_bytes()).hexdigest()
    return result


def storage(source, target):
    """Overlay proven foreground temporaries and keep page-local USB/RGB buffers."""
    import ak820_shortcalls as short
    plan = json.loads(Path(__file__).with_name('ak820_storage_recipe.json').read_bytes())
    if snapshot(source) != plan['assembly']:
        raise ValueError('Recheck foreground lifetimes for changed assembler output')
    short.write_tree(source, target, [])
    modules = {}
    pool = {}
    for name, line, label, size, offset in plan['objects']:
        if name not in plan['assembly']:
            raise ValueError('Unexpected XDATA module ' + name)
        if name not in modules:
            modules[name] = (target / name).read_bytes().decode('utf-8').splitlines(keepends=True)
        lines = modules[name]
        i = line - 1
        if (lines[i].strip() not in (label + ':', label + '::')
                or lines[i+1].split() != ['.ds', str(size)]):
            raise ValueError('Changed XDATA allocation ' + label)
        lines[i:i+2] = ['\t.globl ' + label + '\n', '; Relocated XDATA.\n']
        if offset is not None:
            if offset < 0 or offset + size > plan['bytes']:
                raise ValueError('Foreground pool overflow ' + label)
            pool.setdefault(offset, []).append(label)
    rgb = modules['quantum/vialrgb.asm']
    rgb.extend(['\n\t.area XSEG (XDATA)\n', '\t.ds 8\n'])
    starts = sorted(pool) + [plan['bytes']]
    for begin, end in zip(starts, starts[1:]):
        rgb.extend(label + '::\n' for label in sorted(pool[begin]))
        rgb.append(f'\t.ds {end - begin}\n')
    for _, _, label, size, offset in plan['objects']:
        if offset is None:
            rgb.extend([label + '::\n', f'\t.ds {size}\n'])
    usb = 'protocol/ch555/usb_ak820.asm'
    lines = (target / usb).read_bytes().decode('utf-8').splitlines(keepends=True)
    first, start = plan['usb']
    if (lines[start].strip() != '_raw_buffer::' or lines[start+2].strip() != '_input_snapshot:'
            or usb in modules):
        raise ValueError('USB storage order changed')
    lines[first:start+4] = lines[start:start+4] + lines[first:start]
    modules[usb] = lines
    for name, lines in modules.items():
        (target / name).write_bytes(''.join(lines).encode('utf-8'))
