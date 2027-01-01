"""Link the chosen module order and validate all relocated instructions."""
from bisect import bisect_right
import hashlib
import os
import subprocess

from choices import HERE, UNIT, standalone
import link
from link import IMAGE, config, load_json, placement, replay, require, sha, short, xdata


def compile_search(directory):
    binary = directory / 'search'
    command = ['rustc', '--edition=2021', '-O', str(HERE / 'search.rs')]
    subprocess.run(command + ['--test', '-o', directory / 'tests'], check=True)
    subprocess.run([directory / 'tests'], check=True)
    subprocess.run(command + ['-o', binary], check=True)
    return binary


def assemble(tree, image, tools, order=None):
    """Use the beta.1 experiment's assembler, memory windows and strict final limit."""
    env = dict(cwd=replay.ex.QMK, env=config.build_environment(os.environ), timeout=60, check=True)
    for asm in sorted(tree.rglob('*.asm')):
        subprocess.run([tools / 'bin/sdas8051', '-plosgffw', asm.with_suffix('.rel'), asm], **env)
    command = [tools / 'bin/sdcc', '-mmcs51', '--model-large', '--iram-size', '0x100',
               '--xram-loc', '0x440', '--xram-size', '0xbc0', '--code-loc', '0x3027',
               '--code-size', '0xd700' if order else '0x10000', '--opt-code-size', '-Wl-j',
               '-Wl-bAK820LOW=0x28a0', *placement.objects(tree, order), '-o', image]
    log = image.with_suffix('.log')
    with log.open('wb') as stream:
        subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, **env)
    require(not log.read_bytes().strip(), f'Unexpected linker diagnostics: {log}')


def moves(sizes, movable, order):
    """Replay only the legal insertions in the order expected by placement.objects."""
    original = list(sizes)
    def fixed(names):
        return [key for key in names if key not in movable]

    require(sorted(order) == sorted(original) and order[0] == original[0] and
            fixed(order) == fixed(original), 'Changed fixed object order')
    return [dict(module=name, after=order[i-1]) for i, name in enumerate(order) if i and name in movable]


class Graph:
    def __init__(self, source, modules, symbols, seed):
        self.sizes, self.starts, movable = placement.segments(source, modules)
        names = list(self.sizes)
        self.movable = [name for name in movable if name != names[0]]
        moves(self.sizes, self.movable, seed)
        self.seed = seed
        self.bounds = list(self.starts.values())
        self.end = self.bounds[-1] + self.sizes[names[-1]]

        def owner(pc):
            require(pc >= self.bounds[0], 'Transfer outside CSEG')
            return names[bisect_right(self.bounds, pc)-1] if pc < self.end else None

        candidates, self.excluded = short.select(modules, symbols, include_crosspage=True)
        self.by_pc = {c['baseline_site']: c for c in candidates}
        require(len(self.by_pc) == len(candidates), 'Duplicate transfer sites')
        # Fixed low-window targets are always outside the page of a CSEG site.
        self.edges = [(p, t, owner(p), owner(t)) for p, c in sorted(self.by_pc.items())
                      if (t := c['baseline_target']) >= 0x3000]
        rows = [[self.bounds[0], *self.sizes.values()], list(map(names.index, self.movable)),
                list(map(names.index, seed)), *[(p, t) for p, t, _, _ in self.edges]]
        self.text = ''.join(' '.join(map(str, row)) + '\n' for row in rows)
        self.key = hashlib.sha256(self.text.encode()).hexdigest()

    def score(self, binary, order):
        """Recompute all shifted addresses using the original optimizer binary."""
        moves(self.sizes, self.movable, order)
        pc, shift = self.bounds[0], {None: 0}
        for name in order:
            shift[name] = pc - self.starts[name]
            pc += self.sizes[name]
        rows = sorted((p+shift[m], t+shift[n], p) for p, t, m, n in self.edges)
        stream = ''.join(f'{p:04x} {t:04x}\n' for p, t, _ in rows)
        original = {p: pc for p, _, pc in rows}
        require(len(original) == len(rows), 'Overlapping transfers')
        return sorted(original[p] for p in placement.solve(binary, stream))

    def search(self, search, binary, directory):
        (directory / 'graph.txt').write_text(self.text)
        result = subprocess.run([search], input=self.text, text=True, capture_output=True,
                                timeout=600, check=True)
        stats, indices = result.stdout.splitlines()
        count, trials = map(int, stats.split())
        names = list(self.sizes)
        ids = list(map(int, indices.split()))
        require(sorted(ids) == list(range(len(names))), 'Invalid permutation')
        order = [names[i] for i in ids]
        require(count == len(self.score(binary, order)), 'Wrong solver score')
        return dict(order=order, transfers=count, layouts=trials)


def stage(build, unit, assembly, reference, tools, seed):
    build.mkdir()
    source = build / 'shortcalls-input'
    short.write_tree(unit / 'shortcalls-input', source, [])
    (source / UNIT).write_text(''.join(standalone(assembly)))
    raw = build / 'shortcalls/baseline.ihx'
    raw.parent.mkdir()
    assemble(source, raw, tools)
    data = short.ihx_bytes(raw)
    modules = short.modules(source, data)
    symbols = short.code_symbols(raw.with_suffix('.map'))
    old, old_symbols = reference
    relocated = short.verify(old, link.unchanged(modules, assembly, symbols), old_symbols, symbols, [])
    require(xdata(source) == xdata(unit / 'shortcalls-input'), 'Changed XDATA placement')
    return Graph(source, modules, symbols, seed), relocated


def finish(build, graph, order, binary, tools):
    source = build / 'shortcalls-input'
    dest = build / 'dce'
    raw = build / 'shortcalls/baseline.ihx'
    selected = [graph.by_pc[pc] for pc in graph.score(binary, order)]
    layout = dict(order=order, moves=moves(graph.sizes, graph.movable, order))
    plan = dict(candidates=selected, excluded=graph.excluded,
                selector='ak820-vial-order-search-1', placement=layout,
                baseline_image_sha256=sha(raw), baseline_occupied_bytes=len(short.ihx_bytes(raw)),
                input_sources_sha256=short.source_snapshot(source))
    short.write_tree(source, dest, selected)
    assemble(dest, build / IMAGE, tools, layout)
    calls = short.finish(source, dest, raw, build / IMAGE, plan, build / 'short-calls.json')
    require(xdata(source) == xdata(dest), 'Changed final XDATA placement')
    return calls


def qualify(name, build, unit, main, tools, edits, calls, relocated):
    file = build / IMAGE
    code = short.ihx_bytes(file)
    modules = short.modules(build / 'dce', code)
    sizes = link.sizes(modules)
    parent = load_json(unit / 'build-report.json')
    gross = sum(parent['code_by_function'].values()) - sum(sizes.values())
    original = load_json(unit / 'short-calls.json')
    saved = original['final_occupied_bytes'] - len(code)
    require(gross == original['baseline_occupied_bytes'] - calls['baseline_occupied_bytes']
            and saved == gross + calls['saved_bytes'] - original['saved_bytes'], 'Wrong CODE accounting')
    sites = {r.address for fn in sizes for r in link.rows_for(modules, fn)}
    for edit in edits:
        row = modules[edit['module']].instructions[edit['line']-1]
        require(row.data.hex() == edit['new'], 'Earlier register edit changed')
        sites.add(row.address)
    for path, line, *_ in replay.REMOVALS:
        sites.add(modules[path].instructions[line-1].address)
    resources = config.memory_report(code, config.linked_symbols(file.with_suffix('.map')),
                                     file.with_suffix('.mem').read_text())
    require(resources['xram'] == parent['resources']['xram'] and
            resources['internal_ram']['initial_sp'] == parent['resources']['internal_ram']['initial_sp'],
            'RAM allocation differs from unit')
    files = [file.with_suffix('.' + ext) for ext in ('ihx', 'map', 'mem')]
    identity = {p.suffix[1:] + '_sha256': sha(p) for p in files}
    report = dict(format='ak820-vial-selection-1', variant=name, configuration=parent['configuration'],
                  resources=resources, identity=identity, unchanged_relocation=relocated,
                  control=sha(unit / IMAGE), code_by_function=sizes, gross_bytes=gross, net_bytes=saved,
                  artifacts=[dict(path=p.name, sha256=sha(p), size=p.stat().st_size) for p in files],
                  hardware_validated=False, physical_device_commands=0, release_approved=False)
    (build / 'build-report.json').write_bytes(config.canonical(report))
    safety = link.runtime(build, tools, identity, resources, main, sites)
    require(safety['passed'] and all(sha(p) == identity[p.suffix[1:] + '_sha256'] for p in files),
            'Changed experimental image or failed safety checks')
    return report, safety
