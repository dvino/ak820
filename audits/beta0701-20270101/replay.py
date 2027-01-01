#!/usr/bin/env python3
"""Reconstruct the static, unshared XDATA link. Never run or package that link."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from layout import ROOT, HERE, QMK, IMAGE, config, short, load_json, require, canonical, sha
from generate import generate
from check_layout import check
import ak820_main_layout


def replay(build, tmp):
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin'
    report = load_json(HERE / 'relocations.json')
    recipe = load_json(QMK / 'util/ak820_storage_recipe.json')
    require(sha(build / IMAGE) == report['ihx'], 'Wrong final link')
    source = build / 'layout-input'
    require(ak820_main_layout.snapshot(source) == recipe['assembly'], 'Wrong unshared input')
    short.write_tree(source, tmp / 'shortcalls-input', [])
    short.write_tree(build / 'dce-input', tmp / 'dce-input', [])
    shutil.copyfile(build / 'parameter-spills.json', tmp / 'parameter-spills.json')
    plan = load_json(build / 'short-calls.json')
    short.write_tree(source, tmp / 'dce', plan['candidates'])
    (tmp / 'short-calls.json').write_bytes(canonical(
        dict(input_sources_sha256=short.source_snapshot(tmp / 'shortcalls-input'))))
    for folder in ('shortcalls-input', 'dce'):
        rels = []
        for asm in sorted((tmp / folder).rglob('*.asm')):
            rel = asm.with_suffix('.rel')
            subprocess.run([tools / 'sdas8051', '-plosgffw', rel, asm], check=True, cwd=tmp)
            rels.append(rel)
        subprocess.run([tools / 'sdcc', '-mmcs51', '--model-large', '--iram-size', '0x100',
                        '--xram-loc', '0xe000', '--xram-size', '0x1000', '--code-loc', '0x3027',
                        '--code-size', '0x10000', '--opt-code-size', '-Wl-j', '-Wl-bAK820LOW=0x28a0',
                        *rels, '-o', tmp / IMAGE], check=True, cwd=tmp)
    require(sha(tmp / IMAGE) == report['diagnostic'], 'Changed unshared image')
    subprocess.run([sys.executable, '-B', QMK / 'tests/ak820_stack/analyze.py',
                    '--build-dir', tmp, '--output', tmp / 'runtime-stack.json'], check=True)
    evidence = tmp / 'allocation.json'
    require(generate(tmp, evidence) == recipe, 'Changed allocation')
    require(evidence.read_bytes() == (HERE / 'allocation.json').read_bytes(), 'Lifetime evidence differs')
    result = check(tmp, build, load_json(evidence))
    require(canonical(result) == (HERE / 'relocations.json').read_bytes(), 'Relocation evidence differs')
    print('PASS', result['ihx'], len(result['changes']), result['graph']['reachable'])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ak820-layout-') as scratch:
        replay(Path(sys.argv[1]).resolve(), Path(scratch))
