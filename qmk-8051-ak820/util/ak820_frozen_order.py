"""Replay a trusted, source-bound short-transfer placement without a solver binary."""
from bisect import bisect_left, bisect_right
import hashlib
import json
from pathlib import Path
import re

import ak820_shortcalls as short

SELECTOR = 'ak820-frozen-order-1'
ORIGIN = 'ak820-vial-order-search-1'
IMAGE = 'ajazz_ak820_vial.ihx'
_KEY = '.build/<generated>/src/default_keyboard.asm'
_SEND_STRING = 'quantum/send_string/send_string.asm'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _portable_send_string(source, report, toolchain):
    """Bind the raw file first. Only the in-memory recipe comparison is portable."""
    records = [row for row in report['input_output_hashes'] if row['path'] == _SEND_STRING]
    require(len(records) == 1, 'Expected one send_string record')
    assembly = source.parent.resolve() / 'obj_ajazz_ak820_vial' / _SEND_STRING
    require(assembly.resolve() == assembly and assembly.is_file(), 'Missing or redirected original assembly')
    raw = assembly.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == records[0]['before_sha256'],
            'Changed original assembly for send_string')

    # SDCC 4.6.0 emits this single source annotation in a body removed by DCE.
    # Keep every other byte, including the header name, line and C expression.
    prefix = (str(Path(toolchain).resolve()) + '/').encode('utf-8')
    require(b'\n' not in prefix and b'\r' not in prefix, 'Invalid SDCC path')
    line = (b"share/sdcc/include/ctype.h:62: "
            b"return ((unsigned char)c >= '0' && (unsigned char)c <= '9');\n")
    marker = b';\t' + prefix + line
    require(raw.count(marker) == 1 and b'\n' + marker in raw, 'Expected the selected SDCC ctype.h annotation once')
    portable = raw.replace(marker, b';\t' + line, 1)
    records[0]['before_sha256'] = hashlib.sha256(portable).hexdigest()


def snapshot(source, toolchain):
    """Match all assembly and the semantic JSON content in an arbitrary build directory."""
    from ak820_compact import generated, digest, normalize, read
    generated_path = generated(source)
    result = {}
    for key, value in short.source_snapshot(source).items():
        if key.endswith('.json'):
            require(key in ('reachability.json', 'outlining.json'), 'Unknown report in short-call input')
            report = read(source / key)
            if key == 'reachability.json':
                _portable_send_string(source, report, toolchain)
                report.update(input='obj_ajazz_ak820_vial', output='dce-input')
            value = digest(normalize(report, generated_path))
        key = _KEY if key == generated_path else key
        require(key not in result, 'Duplicate normalized source path')
        result[key] = value
    return result


def sections(text):
    size, movable = None, True
    for line in text.splitlines():
        if not line.startswith('A '):
            continue
        m = re.fullmatch(r'A (\S+) size ([\da-fA-F]+) flags ([\da-fA-F]+) addr ([\da-fA-F]+)', line)
        require(m is not None, 'Unrecognized ASlink section')
        name = m[1]
        length, flags, addr = (int(x, 16) for x in m.groups()[1:])
        if name == 'CSEG':
            require(size is None and flags == 0x20 and not addr, 'Unexpected CSEG area')
            size = length
        elif length and (name, length, flags, addr) != ('REG_BANK_0', 8, 4, 0):
            movable = False
    return size or 0, bool(movable and size)


def segments(source, modules):
    sizes, starts, movable, end = {}, {}, [], None
    for path in sorted(source.rglob('*.rel')):
        name = path.relative_to(source).with_suffix('.asm').as_posix()
        require(name in modules, 'Object without assembly')
        length, free = sections(path.read_text())
        rows = [r for r in modules[name].instructions.values() if r.area == 'CSEG']
        if not length:
            require(not rows, 'Unexpected empty segment')
            continue
        require(rows and rows[-1].opcode in ('ret', 'reti', 'ljmp', 'ajmp', 'sjmp'), 'Unproved segment exit: ' + name)
        begin = rows[-1].address + len(rows[-1].data) - length
        require(begin >= 0 and (end is None or begin == end), 'Noncontiguous CSEG: ' + name)
        sizes[name], starts[name] = length, begin
        end = begin + length
        if free:
            movable.append(name)
    require(bool(sizes), 'Missing linked CSEG objects')
    return sizes, starts, movable


def layout(source, modules, order):
    sizes, starts, movable = segments(source, modules)
    original = list(sizes)
    movable = set(movable) - {original[0]}
    require(isinstance(order, list) and all(isinstance(n, str) for n in order), 'Invalid order')
    require(len(order) == len(original) and len(set(order)) == len(order) and set(order) == set(original), 'Unknown or duplicate object')
    require(order[0] == original[0] and [n for n in order if n not in movable] == [n for n in original if n not in movable], 'Changed fixed object order')
    moves = [dict(module=n, after=order[i-1]) for i, n in enumerate(order) if i and n in movable]
    return sizes, starts, moves


def objects(tree, recipe):
    check_recipe(recipe)
    tree = Path(tree)
    order = recipe['order']
    files = sorted(tree.rglob('*.rel'))
    require(all(not p.is_symlink() and p.resolve().is_relative_to(tree.resolve()) for p in files), 'Object path escapes tree')
    by_name = {p.relative_to(tree).with_suffix('.asm').as_posix(): p for p in files}
    require(len(by_name) == len(files), 'Duplicate object')
    original = [n for n, p in by_name.items() if sections(p.read_text())[0]]
    require(isinstance(order, list) and len(order) == len(original) and len(set(order)) == len(order) and set(order) == set(original), 'Unknown or duplicate object')
    movable = {n for n in original if sections(by_name[n].read_text())[1]} - {original[0]}
    require(order[0] == original[0] and [n for n in order if n not in movable] == [n for n in original if n not in movable], 'Changed fixed object order')
    for i, name in enumerate(order):
        if i and name in movable:
            path, anchor = by_name[name], by_name[order[i-1]]
            files.remove(path)
            files.insert(files.index(anchor) + 1, path)
    require([p.relative_to(tree).with_suffix('.asm').as_posix() for p in files if sections(p.read_text())[0]] == order, 'Wrong final object order')
    return files


def choose(edges):
    """Equivalent deterministic page dynamic program, including tie order."""
    reachable, history = [0], []
    sites = [p for p, _ in edges]
    for page in range(0, 65536, 2048):
        parent = [None] * (len(edges)+1)
        limit = page + 2048 + reachable[-1] + 1024
        pool = sorted((max(p+4, t+1), min(p, t)) for p, t in edges[bisect_left(sites, page):bisect_left(sites, limit)] if min(p,t) >= page and max(p+4,t+1) <= limit)
        for k in reversed(reachable):
            if parent[k] is None:
                parent[k] = k
            i = 0
            for need, left in pool:
                if left < page+k:
                    continue
                i += 1
                m = k+i
                if need <= page+2048+m and parent[m] is None:
                    parent[m] = k
        reachable = [i for i, p in enumerate(parent) if p is not None]
        history.append((page, parent))
    m, result = reachable[-1], []
    for page, parent in reversed(history):
        k = parent[m]
        matches = [p for p,t in edges if min(p,t) >= page+k and max(p+4,t+1) <= page+2048+m]
        result.extend(matches[:m-k])
        m = k
    return sorted(result)


def derive(source, baseline, order):
    image = short.ihx_bytes(baseline)
    modules = short.modules(source, image)
    symbols = short.code_symbols(baseline.with_suffix('.map'))
    candidates, excluded = short.select(modules, symbols, include_crosspage=True)
    sizes, starts, moves = layout(source, modules, order)
    names, bounds = list(sizes), list(starts.values())
    end = bounds[-1] + sizes[names[-1]]
    def owner(addr):
        require(addr >= bounds[0], 'Transfer outside CSEG')
        return names[bisect_right(bounds, addr)-1] if addr < end else None
    shift, pc = {None: 0}, bounds[0]
    for name in order:
        shift[name] = pc-starts[name]
        pc += sizes[name]
    rows = sorted((c['baseline_site'] + shift[owner(c['baseline_site'])], c['baseline_target'] + shift[owner(c['baseline_target'])], c) for c in candidates if c['baseline_target'] >= 0x3000)
    require(all(rows[i][0]+3 <= rows[i+1][0] for i in range(len(rows)-1)), 'Overlapping transfers')
    chosen = set(choose([(p,t) for p,t,_ in rows]))
    selected = sorted((c for p,_,c in rows if p in chosen), key=lambda c: c['baseline_site'])
    return selected, excluded, moves, len(image)


def seal(recipe):
    return hashlib.sha256(json.dumps({k:v for k,v in recipe.items() if k != 'seal'}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def check_recipe(recipe):
    require(isinstance(recipe, dict) and recipe.get('seal') == seal(recipe), 'Frozen recipe changed')


def freeze(build, toolchain):
    build = Path(build)
    report = json.loads((build/'short-calls.json').read_text())
    require(report.get('selector') == ORIGIN, 'Unexpected origin selector')
    short.validate_saved(build, build/IMAGE, report)
    source, baseline = build/'shortcalls-input', build/'shortcalls/baseline.ihx'
    selected, excluded, moves, count = derive(source, baseline, report['placement']['order'])
    require(selected == report['candidates'] and excluded == report['excluded'] and moves == report['placement']['moves'], 'Origin selection or placement differs')
    recipe = dict(format=SELECTOR, origin_selector=ORIGIN, order=report['placement']['order'], sites=[c['baseline_site'] for c in selected], sources=snapshot(source, toolchain), baseline_sha256=short.digest(baseline), baseline_occupied_bytes=count, final_sha256=report['final_image_sha256'], final_occupied_bytes=report['final_occupied_bytes'], saved_bytes=report['saved_bytes'])
    recipe['seal'] = seal(recipe)
    return recipe


def prepare(source, baseline_image, recipe, toolchain):
    source, baseline_image = Path(source), Path(baseline_image)
    check_recipe(recipe)
    require(set(recipe) == {'seal','format','origin_selector','order','sites','sources','baseline_sha256','baseline_occupied_bytes','final_sha256','final_occupied_bytes','saved_bytes'} and recipe['format'] == SELECTOR and recipe['origin_selector'] == ORIGIN, 'Invalid recipe')
    require(snapshot(source, toolchain) == recipe['sources'] and short.digest(baseline_image) == recipe['baseline_sha256'], 'Frozen input differs')
    selected, excluded, moves, count = derive(source, baseline_image, recipe['order'])
    require([c['baseline_site'] for c in selected] == recipe['sites'] and count == recipe['baseline_occupied_bytes'] and recipe['saved_bytes'] == len(selected) and recipe['final_occupied_bytes'] == count-len(selected), 'Frozen selection or totals differ')
    return dict(candidates=selected, excluded=excluded, selector=SELECTOR, placement=dict(order=recipe['order'], moves=moves), baseline_image_sha256=short.digest(baseline_image), baseline_occupied_bytes=count, input_sources_sha256=short.source_snapshot(source))


def verify(build, recipe, toolchain):
    build = Path(build)
    report = json.loads((build/'short-calls.json').read_text())
    short.validate_saved(build, build/IMAGE, report)
    plan = prepare(build/'shortcalls-input', build/'shortcalls/baseline.ihx', recipe, toolchain)
    for key in ('candidates','excluded','placement','baseline_image_sha256','baseline_occupied_bytes','input_sources_sha256'):
        require(report.get(key) == plan[key], 'Saved plan differs: ' + key)
    require(report.get('selector') == SELECTOR and report.get('final_image_sha256') == recipe['final_sha256'] and report.get('final_occupied_bytes') == recipe['final_occupied_bytes'] and report.get('saved_bytes') == recipe['saved_bytes'], 'Saved output differs')
    return True
