"""Reproduce the two offline main builds with fresh, per-compiler stack proofs."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from check import QMK, IMAGE, config, load_json, require, run, sha, spills


def measure(directory, compiler, qmk_bin, control=None):
    seed = directory / 'seed'
    final = directory / 'final'
    rust = directory / 'rust'

    def build(where, *options):
        command = [sys.executable, '-s', QMK / 'util/build_ak820.py', '--profile', 'main',
                   '--toolchain', compiler, '--qmk-bin', qmk_bin, '--build-dir', where,
                   '--compress-default-keymap', '--short-calls', '--nvm-update-block-asm',
                   '--nvm-read-block-asm', '--keymap-words-asm', '--trim-register-saves',
                   '--tail-share', '--outline-max-helpers', '400', *options]
        subprocess.run(command, cwd=QMK, check=True, env=config.build_environment(os.environ))
        print(where, load_json(where / 'build-report.json')['code_bytes'], flush=True)

    # The larger link window is used only to discover the interrupt context.
    build(seed, '--code-end', '0xe000')
    identity = {ext + '_sha256': sha((seed / IMAGE).with_suffix('.' + ext)) for ext in ('ihx', 'map')}
    config.run_runtime_analysis(seed, identity)
    certificate = seed / 'parameter-spills-context.json'
    spills.make_context_certificate(QMK, seed, seed / 'runtime-stack.json', compiler, certificate)
    build(final, '--trim-parameter-spills', '--parameter-spills-context', certificate,
          '--tail-share-xmod')
    run(final, rust, compiler, control=control)
    return rust


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compilers', type=Path, help='directory created by build.sh')
    parser.add_argument('output', type=Path, help='fresh directory under qmk-8051-ak820/.build')
    args = parser.parse_args()
    home = args.compilers.resolve()
    out = args.output.resolve()
    qmk_bin = shutil.which('qmk')
    require(qmk_bin and __debug__ and not os.getenv('PYTHONOPTIMIZE'), 'Need qmk and Python assertions')
    require(out.is_relative_to(QMK / '.build') and out != QMK / '.build', 'Expected a QMK build path')
    for name in ('stock', 'patched'):
        require((home / name / 'bin/sdcc').is_file(), 'Missing compiler: ' + name)
    require(sha(home / 'stock/bin/sdcc') != sha(home / 'patched/bin/sdcc'), 'Identical compilers')
    out.mkdir(parents=True)
    control = measure(out / 'stock', home / 'stock', qmk_bin)
    measure(out / 'patched', home / 'patched', qmk_bin, control)


if __name__ == '__main__':
    main()
