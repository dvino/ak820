"""Reproduce the exact sequences at all sites, including the ones lifted into jumps."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import sys

import run_layout
from link import config, load_json, replay, require, sha, short
from generate import ROOT

sys.path.insert(0, str(ROOT / 'qmk-8051-ak820/tests/ak820_optimization'))
import outline

HEADER = 'obj_ajazz_ak820_vial/src/vial_generated_keyboard_definition.h'


def key_by_location(groups):
    by_key = defaultdict(list)
    for i, group in enumerate(groups):
        symbol = f'_ak820_outline_{i:04d}'
        for loc in group['locations']:
            by_key[loc['module'], loc['function'], symbol].append(loc)
    return {k: sorted(v, key=lambda x: x['line']) for k, v in by_key.items()}


def identify(groups, modules):
    """Match nth call within a function, never an address inferred after relaxation."""
    recorded = key_by_location(groups)
    seen = defaultdict(list)
    for name, mod in modules.items():
        for i, row in mod.instructions.items():
            if row.opcode == 'lcall' and row.operand.startswith('_ak820_outline_'):
                seen[name, row.function, row.operand].append(i+1)
    require(set(recorded) == set(seen), 'Outline call inventory changed')
    return {(key[0], line): loc for key, sites in seen.items()
            for line, loc in zip(sorted(sites), recorded[key], strict=True)}


def lookup(tree):
    blocks, _ = outline.outlining.parse_dce(tree, '.lst')
    return {(row.module, row.line+1): (block, i)
            for block in blocks for i, row in enumerate(block)}


def sequence(positions, loc, body):
    block, start = positions[loc['module'], loc['line']]
    rows = block[start:start+len(body)]
    require(rows[0].function == loc['function'] and [r.assembly for r in rows] == body,
            'Wrong pre-outline block')
    return rows


def stage(main, fixture, tools, modules, path, changes):
    """Reassemble the inline equivalents on a private pre-outline input.

    The stock outline check still consumes every original inline site except the
    individually recorded tail jumps. No changes are made to its procedure.
    """
    before = load_json(path)
    groups = before['selected_exact']
    sites = identify(groups, modules)
    require(len(sites) == 1484 and len(groups) == 213, 'Unexpected control outlines')
    edits = defaultdict(list)
    for change in changes:
        name, function = change['module'], change['function']
        index = int(function.rsplit('_', 1)[1])
        group = groups[index]
        rows = [i+1 for i, row in modules[name].instructions.items() if row.function == function]
        require(len(rows) == len(group['body'])+1 and group['owner'] == name,
                'Unexpected pointer helper')
        offset = rows.index(change['line'])
        require(group['body'][offset] == 'mov\t'+change['operand'], 'Pointer source differs')
        edits[index].append(offset)
    source = main / 'dce-input'
    tree = fixture / 'dce-input'
    require(all(sha(source / name) == digest for name, digest in before['input_asm_sha256'].items()),
            'Wrong pre-outline source')
    target = deepcopy(before)
    touched, inline = {}, []
    positions = lookup(source)
    for i, offsets in edits.items():
        group = groups[i]
        replacement = target['selected_exact'][i]
        for offset in offsets:
            replacement['body'][offset] = 'inc\tdptr'
            replacement['instruction_bytes'][offset] = 'a3'
            replacement['body_bytes'] -= 2
        for loc in group['locations']:
            rows = sequence(positions, loc, group['body'])
            name = loc['module']
            if name not in touched:
                touched[name] = (source / name).read_text().splitlines(keepends=True)
            for offset in offsets:
                row = rows[offset]
                require(row.data[0] == 0x90 and len(row.data) == 3 and
                        touched[name][row.line].strip().startswith('mov'), 'Bad inline pointer')
                touched[name][row.line] = '\tinc\tdptr\n'
                inline.append([name, row.line+1, i, offset])
    require(len(inline) == 15 and len(set((a, b) for a, b, _, _ in inline)) == len(inline),
            'Wrong number of pre-outline pointer loads')
    shutil.copytree(source, tree)
    for name in ('configuration-report.json', HEADER):
        (fixture / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(main / name, fixture / name)
    for name, lines in touched.items():
        asm = tree / name
        asm.write_text(''.join(lines))
        subprocess.run([tools / 'bin/sdas8051', '-plosgffw', asm.with_suffix('.rel'), asm],
                       cwd=replay.ex.QMK, check=True, timeout=60)
        target['input_asm_sha256'][name] = sha(asm)
    moved = lookup(tree)
    for group in target['selected_exact']:
        for loc in group['locations']:
            rows = sequence(moved, loc, group['body'])
            loc['address'] = rows[0].address
            require(sum(len(r.data) for r in rows) == group['body_bytes'], 'Wrong inline size')
    target['pointer_rewrites'] = inline
    target['original_outline_sha256'] = sha(path)
    return target


def project(original, modules, tails, pointer_manifest):
    groups = original['selected_exact']
    sites = identify(groups, modules)
    out = deepcopy(pointer_manifest or original)
    lifted = []
    for edit in tails:
        name, line = edit['module'], edit['line']
        loc = sites[name, line]
        i = int(edit['helper'].rsplit('_', 1)[1])
        require(loc['function'] == edit['function'] and loc in groups[i]['locations'],
                'Jump location changed')
        group = out['selected_exact'][i]
        match, = [v for v in group['locations'] if (v['module'], v['line']) == (name, loc['line'])]
        group['locations'].remove(match)
        require(group['locations'], 'No ordinary outline site left')
        lifted.append(dict(input=match, jump=edit))
    for group in out['selected_exact']:
        n = len(group['locations'])
        group.update(occurrences=n, nominal_net_bytes=(n-1)*group['body_bytes'] -
                     n*group['call_bytes_per_site'] - group['return_bytes'])
    out['selected_nominal_net_bytes'] = sum(g['nominal_net_bytes'] for g in out['selected_exact'])
    out['tail_jumps'] = lifted
    require(sum(len(g['locations']) for g in out['selected_exact'])+len(lifted) == 1484,
            'Missing outline sites')
    return out


def prove(build, fixture, sim, control, changes):
    """Check all ordinary sites using the stock verifier and all lifted sites separately."""
    manifest = load_json(build / 'dce/outlining.json')
    machine = outline.Firmware(build, sim, build / 'inline-check')
    tree = fixture / 'dce-input'
    helpers = outline.integrity(machine, tree, manifest, '.lst')
    require({h['name'] for h in helpers} ==
            {n for n in machine.symbols if n.startswith('_ak820_outline_')}, 'Unknown outline symbol')
    positions = lookup(tree)
    symbols = outline.linked_locals(machine)
    index = {v['name']: v for v in helpers}
    for item in manifest['tail_jumps']:
        loc, jump = item['input'], item['jump']
        helper = jump['helper']
        group = manifest['selected_exact'][int(helper.rsplit('_', 1)[1])]
        rows = sequence(positions, loc, group['body'])
        raw = b''.join(outline.relocate(r, symbols[loc['module']]) for r in rows)
        require(index[helper]['body'] == raw, 'Different tail helper')
    require([v['jump'] for v in manifest['tail_jumps']] == changes['tail'],
            'Wrong lifted-site inventory')
    if changes['pointer']:
        original = load_json(control / 'shortcalls-input/outlining.json')
        positions = lookup(control / 'dce-input')
        seen = []
        wanted = {(e['function'], e['operand']): e for e in changes['pointer']}
        for name, line, i, offset in manifest['pointer_rewrites']:
            body = original['selected_exact'][i]['body']
            group = manifest['selected_exact'][i]
            key = f'ak820_outline_{i:04d}'
            origins = original['selected_exact'][i]['locations']
            candidates = [sequence(positions, loc, body)[offset] for loc in origins if loc['module'] == name]
            r, = [r for r in candidates if r.line+1 == line]
            edit = wanted[key, r.operands]
            require(outline.relocate(r, symbols[name]).hex() == edit['old'] and
                    group['body'][offset] == 'inc\tdptr', 'Different inline address')
            seen.append((key, r.operands))
        require(set(seen) == set(wanted) and len(seen) == 15, 'Missing inline equivalence')
    return dict(helpers=len(helpers), normal=sum(h['sites'] for h in helpers),
                tail=len(manifest['tail_jumps']), inline_loads=len(manifest.get('pointer_rewrites', [])))
