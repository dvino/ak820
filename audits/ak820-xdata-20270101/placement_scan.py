#!/usr/bin/env python3
"""Project short runs of private XSEG declarations through the existing optimizer."""
import argparse
from dataclasses import replace
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/ak820-opt'))
import optimizer as opt

LOCAL = ROOT / 'qmk-8051-ak820/.build/local'
BINARY = LOCAL / 'selection/cargo/release/ak820-opt'
IMAGE_SHA256 = 'e38b1693879fc66fa7d5b8fdda0ce04e04b78b6e20f32c5d836c796e51b61525'
RUN_CAP = 4
DECL = re.compile(r'^\s*(_\w+):\s*$')
SIZE = re.compile(r'^\s*\.ds\s+(\d+)\s*$')
AREA = re.compile(r'^\s*\.area\s+(\w+)\b')


def candidates(name, module, labels, protected):
    if not opt.short.eligible(name) or name in protected:
        return []
    source = module.source
    area = ''
    decls = []
    for i, line in enumerate(source):
        code = line.split(';', 1)[0].strip()
        match = AREA.match(code)
        if match:
            area = match[1]
        match = DECL.fullmatch(code)
        if area == 'XSEG' and match and i + 1 < len(source):
            size = SIZE.fullmatch(source[i + 1].split(';', 1)[0].strip())
            symbol = match[1]
            if (size and int(size[1]) > 0 and not symbol.startswith(opt.GUARDS)
                    and not re.search(r'_\d+_\d+$', symbol)):
                decls.append((i, symbol, int(size[1])))
    result = []
    for a, b in zip(decls, decls[1:]):
        i, x, sx = a
        j, y, sy = b
        if j != i + 2 or (name, x) not in labels or (name, y) not in labels:
            continue
        ax, ay = labels[name, x], labels[name, y]
        if ay != ax + sx or not (0x440 <= ax and ay + sy <= 0x1000):
            continue
        # All textual uses must be a recognized local DPTR load, apart from
        # the two declarations. Reject aliases, address tables and expressions.
        valid = True
        for symbol, decl in ((x, i), (y, j)):
            pattern = re.compile(r'(?<!\w)' + re.escape(symbol) + r'(?!\w)')
            for k, line in enumerate(source):
                if k == decl or not pattern.search(line.split(';', 1)[0]):
                    continue
                ins = module.instructions.get(k)
                match = opt.LOAD.fullmatch(ins.operand) if ins else None
                offset = int(match[3] or '0', 0) if match else -1
                size = sx if symbol == x else sy
                if not match or (match[1] or match[2]) != symbol or offset >= size or not opt.data_load(name, ins, labels):
                    valid = False
                    break
        if valid:
            result.append(dict(module=name, first=x, second=y, first_line=i+1,
                               second_line=j+1, first_size=sx, second_size=sy,
                               old_first=ax, old_second=ay,
                               new_first=ax+sy, new_second=ax))
    return result


def shifted(groups, candidate):
    mapping = {(candidate['module'], candidate[k]): (candidate['old_' + k], candidate['new_' + k])
               for k in ('first', 'second')}
    return shifted_mapping(groups, mapping)


def shifted_mapping(groups, mapping):
    result = []
    for group in groups:
        updated = []
        for name, line, ins in group:
            match = opt.LOAD.fullmatch(ins.operand) if ins.opcode == 'mov' else None
            symbol = (match[1] or match[2]) if match else None
            change = mapping.get((name, symbol))
            if change:
                value = int.from_bytes(ins.data[1:], 'big') + change[1] - change[0]
                ins = replace(ins, data=b'\x90' + value.to_bytes(2, 'big'))
            updated.append((name, line, ins))
        result.append(updated)
    return result


def runs_from_pairs(pairs):
    """Partition validated consecutive pairs into disjoint runs of at most four."""
    runs = []
    for pair in sorted(pairs, key=lambda p: (p['module'], p['first_line'])):
        first = (pair['first'], pair['old_first'], pair['first_size'], pair['first_line'])
        second = (pair['second'], pair['old_second'], pair['second_size'], pair['second_line'])
        if runs and runs[-1][0] == pair['module'] and runs[-1][1][-1] == first:
            if len(runs[-1][1]) < RUN_CAP:
                runs[-1][1].append(second)
            # Skip the crossing pair at the cap: spans must not overlap.
        else:
            runs.append((pair['module'], [first, second]))
    return runs


def permutation_mapping(name, declarations, order):
    address = declarations[0][1]
    result = {}
    for symbol, old, size, line in order:
        result[name, symbol] = (old, address, size, line)
        address += size
    assert address == declarations[-1][1] + declarations[-1][2]
    return result


def proposal_changes(old, new):
    before = {e['pc']: e for e in old}
    after = {e['pc']: e for e in new}
    return ([e for pc, e in after.items() if before.get(pc) != e],
            [e for pc, e in before.items() if after.get(pc) != e])


def measure(groups, binary):
    stream = ''.join(''.join(f'{r.address:04x} {r.data.hex()}\n' for _, _, r in g) + '\n' for g in groups)
    reply = subprocess.run([str(binary)], input=stream, text=True, capture_output=True, timeout=30, check=True)
    edits = opt.check_plan(groups, reply.stdout)
    return sum(len(bytes.fromhex(e['old'])) - len(bytes.fromhex(e['new'])) for e in edits), edits


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project(base, binary):
    source = base / 'shortcalls-input'
    image = base / 'shortcalls/baseline.ihx'
    if digest(image) != IMAGE_SHA256:
        raise ValueError('baseline IHX does not match the v0.7.0-beta.1 input identity')
    mapfile = image.with_suffix('.map')
    noi = image.with_suffix('.noi')
    modules = opt.short.modules(source, opt.short.ihx_bytes(image))
    labels = opt.xdata(source)
    protected = set(json.loads((base / 'parameter-spills-context.json').read_text())['protected_modules'])
    groups = opt.blocks(modules, opt.short.code_symbols(mapfile), protected, labels)
    baseline, old = measure(groups, binary)
    variants = []
    for name, module in sorted(modules.items()):
        for candidate in candidates(name, module, labels, protected):
            # Refuse ambiguous identities and any cross-module symbolic use.
            names = (candidate['first'], candidate['second'])
            if any(sum(sym == target for _, sym in labels) != 1 for target in names):
                continue
            pattern = re.compile(r'(?<!\w)(?:' + '|'.join(map(re.escape, names)) + r')(?!\w)')
            if any(pattern.search(line.split(';', 1)[0]) for other, m in modules.items()
                   if other != name for line in m.source):
                continue
            score, edits = measure(shifted(groups, candidate), binary)
            gained, lost = proposal_changes(old, edits)
            variants.append(dict(**candidate, optimizer_bytes=score, net_bytes=score-baseline,
                                 changed_proposals_added=gained, changed_proposals_removed=lost))
    variants.sort(key=lambda c: (-c['net_bytes'], c['module'], c['first_line']))
    selected = {}
    run_results = []
    current_score = baseline
    for name, declarations in runs_from_pairs(variants):
        best_score, best_mapping = current_score, {}
        for order in itertools.permutations(declarations):
            mapping = permutation_mapping(name, declarations, order)
            trial = {**selected, **mapping}
            score, _ = measure(shifted_mapping(groups, trial), binary)
            if score > best_score:
                best_score, best_mapping = score, mapping
        if best_mapping:
            selected.update(best_mapping)
            run_results.append(dict(module=name, prior_optimizer_bytes=current_score,
                                    optimizer_bytes=best_score))
            current_score = best_score
    # Explicit final end-to-end optimizer invocation and check_plan validation.
    final_score, final_edits = measure(shifted_mapping(groups, selected), binary)
    opt.require(final_score == current_score, 'Combined score changed')
    added, removed = proposal_changes(old, final_edits)
    mapping = {}
    for (name, symbol), (old_addr, new_addr, size, line) in sorted(selected.items()):
        mapping.setdefault(name, []).append([symbol, old_addr, new_addr, size, line])
    report = dict(format='ak820-xdata-run-scan-2', baseline_optimizer_bytes=baseline,
                  inputs={'shortcalls/baseline.ihx': digest(image),
                          'shortcalls/baseline.map': digest(mapfile),
                          'shortcalls/baseline.noi': digest(noi),
                          'parameter-spills-context.json': digest(base / 'parameter-spills-context.json'),
                          'optimizer_binary': digest(binary)},
                  input_identity='v0.7.0-beta.1 baseline IHX SHA256',
                  source_snapshot=opt.short.source_snapshot(source), candidate_count=len(variants),
                  assumptions=['Projection only; no relink or hardware test.',
                               'Disjoint runs of at most four validated adjacent private XSEG declarations; greedy sequential selection is not a global optimum.',
                               'Only recognized local symbolic DPTR references are modeled; external numeric aliases are not proven absent.',
                               'CODE addresses and eligible blocks are held at baseline; post-link and branch relaxation effects are unmeasured.'],
                  variants=variants, selected_runs=run_results,
                  mapping_columns=['symbol', 'old_address', 'new_address', 'size', 'one_based_declaration_line'],
                  selected_mapping=mapping, combined_optimizer_bytes=final_score,
                  combined_net_bytes=final_score-baseline,
                  combined_proposals_added=added, combined_proposals_removed=removed,
                  combined_added_bytes=sum(len(bytes.fromhex(e['old']))-len(bytes.fromhex(e['new'])) for e in added),
                  combined_removed_bytes=sum(len(bytes.fromhex(e['old']))-len(bytes.fromhex(e['new'])) for e in removed))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path, help='profile main directory')
    parser.add_argument('optimizer', type=Path, help='existing ak820-opt executable')
    args = parser.parse_args()
    print(json.dumps(project(args.main.resolve(), args.optimizer.resolve()), indent=2, sort_keys=True))
