Русский перевод: [Сборка](ru/BUILD.md).

# Build firmware

Build on Linux x86-64 or Ubuntu WSL with Python 3.11+, Make and GCC. SDCC 4.6
and LUFA are pinned dependencies installed outside Git. From the repository
root, install them and create the QMK build environment.

```sh
python3 tools/install_sdcc46_toolchain.py
python3 tools/install_lufa_dependency.py --fetch
python3 -m venv qmk-8051-ak820/.venv
qmk-8051-ak820/.venv/bin/python -m pip install -r qmk-8051-ak820/requirements-ak820-build.txt
```

Build the release profile in fresh directories. The script generates a
temporary image for interrupt analysis, then builds and qualifies the final
image using that analysis. The output is in
`qmk-8051-ak820/.build/local/profiles/main/`.

```sh
python3 tools/build_ci_profiles.py --profile main \
  --toolchain toolchains/sdcc-4.6.0 \
  --qmk-bin qmk-8051-ak820/.venv/bin/qmk \
  --python qmk-8051-ak820/.venv/bin/python \
  --bootstrap-root qmk-8051-ak820/.build/local/bootstrap \
  --builds-root qmk-8051-ak820/.build/local/profiles \
  --report qmk-8051-ak820/.build/local/ci-builds.json
```

`main` is the only release profile and includes all 17 selectable modules.
Other compositions remain available for development comparisons and do not
qualify a release image. See [Build profiles](BUILD-PROFILES.md).

Use a fresh build directory for every attempt. The report records compiler and
source inputs, commands, memory allocation, linked artifacts and
`hardware_validated: false`. Check linked memory usage in the report. The IHX
contains the linked application. Approved packaging creates the complete image.
Packing and release approval are separate gates handled by CI. See
[CI and releases](CI.md) and
[Status](STATUS.md) for measured results and evidence state.

The settings contract applies to the exact current image. No compatibility with
an earlier image is implied. A matching schema or profile name alone does not
establish settings compatibility. The installer catalog binds the image identity.

Do not run builds concurrently in one source tree. Make shares generated files.
A local build or qualification does not prove physical keyboard behavior or
authorize a device write.

## Published source releases

For a published source release, use a clean checkout of its exact tag and the
instructions shipped with that tag. Do not mix its approved bundle with source
or installer files from another commit. A source build by itself does not
create an approved release bundle.
