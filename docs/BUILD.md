Русский перевод: [Сборка](ru/BUILD.md).

# Build firmware

Build on Linux x86-64 or Ubuntu WSL with Python 3.11+, Make and GCC. SDCC
4.6 and LUFA are pinned dependencies installed outside Git. From the repository
root, install them and create the QMK environment:

```sh
python3 tools/install_sdcc46_toolchain.py
python3 tools/install_lufa_dependency.py --fetch
python3 -m venv qmk-8051-ak820/.venv
qmk-8051-ak820/.venv/bin/python -m pip install -r qmk-8051-ak820/requirements-ak820-build.txt
```

Build `main` in fresh output directories. It is the release profile and
includes all 17 selectable modules. Development compositions do not qualify a
release image. See [Build profiles](BUILD-PROFILES.md).

```sh
python3 tools/build_ci_profiles.py --profile main \
  --toolchain toolchains/sdcc-4.6.0 \
  --qmk-bin qmk-8051-ak820/.venv/bin/qmk \
  --python qmk-8051-ak820/.venv/bin/python \
  --bootstrap-root qmk-8051-ak820/.build/local/bootstrap \
  --builds-root qmk-8051-ak820/.build/local/profiles \
  --report qmk-8051-ak820/.build/local/ci-builds.json
```

The build authenticates target-specific 8051 assembly against exact generated
source and replays transformations in this order: register allocation;
parameter and register spill handling; outlining; tail and cross-module
sharing; XRAM placement; compact assembly edits and outlined inline bodies;
the 32 authenticated `main_8051` edits; and frozen short-call selection and
object order. The final linked image is checked for its memory layout, symbols,
stack and enabled interrupts. Do not run builds concurrently in one source
tree; Make shares generated files. The build report records inputs, commands,
memory use and `hardware_validated: false`. See [Status](STATUS.md) for the
measured image and evidence limits.

The short-call check verifies the original `send_string.asm` against its
recorded SHA256 before comparing builds. For that comparison alone it removes
the selected SDCC directory from one `ctype.h:62` source comment. The
assembly, raw report and hashes saved with the build stay intact. Replay
the full build reports at the original checkout and toolchain paths.

To check the completed Main image and its XRAM placement against linked
listings and reports, set `AK820_BUILD` to its build directory and run from
the repository root. Choose a new output directory:

```sh
export AK820_BUILD=qmk-8051-ak820/.build/local/profiles/main
python3 -B audits/beta0702-20270102/check.py --build "$AK820_BUILD" --output /tmp/ak820-main-linked
python3 -B -m unittest discover -s audits/beta0702-20270102
```

The audit binds the image, symbols, compiler, configuration and memory map,
then checks assembly inputs, transfers, startup, stack, interrupts and direct
XRAM lifetimes. Build and CPU checks do not prove physical behavior or
authorize device writes.

From 0.7.0-beta.2, release assets are the firmware bundle, three catalogs and
`SHA256SUMS`; there are no standalone installers, OEM images or runtimes.
AK Configurator is maintained separately at
https://github.com/dvino/ak-configurator and handles installation and updates.
OEM backup is optional and is not required for installing or updating custom
firmware. The source-only manual CLI and optional backup commands are described
in [Manual](MANUAL.md). See [CI and releases](CI.md) for publication gates.
