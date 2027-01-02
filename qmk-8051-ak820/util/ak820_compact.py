"""Replay the source-bound main assembly transformations before page relaxation."""
import hashlib
import json
from pathlib import Path

import ak820_main_layout as layout
import ak820_shortcalls as short

HERE = Path(__file__).resolve().parent
RECIPE = HERE / 'ak820_compact_recipe.json'
UNIT = 'ak820_vial_actions.asm'
GENERATED = 'generated/default_keyboard.asm'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False).encode() + b'\n'


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def generated(tree):
    files = [p for p in tree.rglob('*.asm') if p.name == 'default_keyboard.asm']
    require(len(files) == 1, 'Expected one generated assembly file')
    name = files[0].relative_to(tree).as_posix()
    require(name.endswith('/obj_ajazz_ak820_vial/src/default_keyboard.asm') and
            files[0].resolve() == tree.resolve() / name,
            'Unexpected generated assembly path')
    report = read(tree / 'reachability.json')
    directory = Path(report['input']).parent
    require(directory.is_absolute() and Path(report['input']).name == 'obj_ajazz_ak820_vial'
            and Path(report['output']) == directory / 'dce-input'
            and Path(report['input']) / 'src/default_keyboard.asm' == HERE.parent / name,
            'Generated assembly differs from captured build directory')
    return name


def normalize(data, name):
    """Only the actual build's generated assembly key may vary between runs."""
    text = canonical(data).decode()
    encoded = json.dumps(name, ensure_ascii=False)[1:-1]
    require(GENERATED not in text and encoded in text, 'Missing or duplicate generated assembly key')
    return json.loads(text.replace(encoded, GENERATED))


def apply_edits(tree, stage):
    before = layout.snapshot(tree)
    require(before == stage['before'], 'Unexpected assembly input')
    for name, changes in stage['edits'].items():
        require(name in before and name != GENERATED and (tree / name).resolve().is_relative_to(tree.resolve()),
                'Unexpected module ' + name)
        path = tree / name
        lines = path.read_bytes().decode('utf-8').splitlines(keepends=True)
        end = len(lines)
        for pos, old, new in reversed(changes):
            length = len(old.splitlines())
            require(type(pos) is int and 0 <= pos <= pos+length <= end and
                    ''.join(lines[pos:pos+length]) == old, 'Wrong edit preimage: ' + name)
            lines[pos:pos+length] = new.splitlines(keepends=True)
            end = pos
        path.write_bytes(''.join(lines).encode('utf-8'))
    if UNIT in stage['after'] and UNIT not in before:
        require(not (tree / UNIT).exists(), 'Unexpected generated Vial assembly')
        (tree / UNIT).write_bytes((HERE / 'ak820_vial_actions.inc').read_bytes())
    require(layout.snapshot(tree) == stage['after'], 'Assembly replay output differs')


def outline(manifest, name, plan):
    """Project the original groups onto the verified bodies and actual call sites."""
    before = normalize(manifest, name)
    require(digest(before) == plan['before'], 'Unrecognized outliner result')
    result = dict(before)
    result.pop('selection')
    result['input_asm_sha256'] = plan['inputs']
    result['selected_exact'] = list(before['selected_exact'])
    for key, group in plan['groups'].items():
        result['selected_exact'][int(key)] = group
    result.update(plan['summary'])
    # Keep the original indices of all surviving labels. The shared mode
    # table and the saturated fade counter remove the last users of these
    # three bodies. Pointer and lifted-tail records still use the old IDs.
    retired = [i for i, group in enumerate(result['selected_exact']) if group is None]
    require(retired == result.get('retired_helpers') == [59, 160, 194],
            'Unexpected defunct helpers')
    require(len(result['selected_exact']) == len(before['selected_exact']) and
            digest(result) == plan['after'], 'Unexpected projected outline manifest')
    return json.loads(canonical(result).decode().replace(GENERATED, json.dumps(name, ensure_ascii=False)[1:-1]))


def assemble_inputs(source, target, original, inline):
    """Start with the exact post-storage tree and pre-outline register output."""
    recipe = read(RECIPE)
    require(recipe['format'] == 'ak820-main-compact-1', 'Wrong main assembly plan')
    name = generated(source)
    require(name == generated(original), 'Mismatched generated keyboard object')
    short.write_tree(source, target, [])
    apply_edits(target, recipe['compact'])
    short.write_tree(original, inline, [])
    apply_edits(inline, recipe['inline'])
    manifest = outline(read(source / 'outlining.json'), name, recipe['outline'])
    require(manifest['input_asm_sha256'] ==
            {p.relative_to(inline).as_posix(): short.digest(p) for p in inline.rglob('*.asm')},
            'Wrong inline assembly hashes')
    (target / 'outlining.json').write_bytes(canonical(manifest))
    return manifest
