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

After the regular build, use this command from the project root to verify
XRAM allocation. It recreates the unshared link in a temporary directory
and checks addresses, branches and hashes. The intermediate image uses
virtual addresses and is never executed.

```sh
python3 -B audits/beta0701-20270101/replay.py qmk-8051-ak820/.build/local/profiles/main
```

## Source for the experiments

The experiments below start from version 0.6.0 (`4a8f0604`). To reproduce
them, use a separate copy of that source with `tools/ak820-opt`,
`tools/ak820-sdcc` and `audits/ak820-*-20270101` from the current revision.
Repeat the initial build steps in that copy. The instructions above are
sufficient to build 0.7.0-beta.1.

## Test the 8051 optimizer

After the `main` build, the [Rust optimizer](OPTIMIZATION-RESEARCH.md) can be
tested separately with Cargo and rustc. Tested with Rust 1.99.1. This produces
no installer. Run from the repository root in the QMK build environment.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
base=qmk-8051-ak820/.build/local/profiles/main
out=qmk-8051-ak820/.build/local/opt
python3 -B tools/ak820-opt/experiment.py "$base" "$out" &&
python3 -B tools/ak820-opt/compare.py "$base" "$out"
```

Choose a fresh `out` for each run. The first command builds the optimizer
offline, relinks the firmware and checks the stack and interrupt bounds.
The second runs tests and compares modeled input times. Check `passed` in
both `safety.json` and `profile-tests/results.json`.

## Test the SDCC patch

Use the build environment above, Cargo, Bash, G++, Flex, Bison, Gawk,
`patch`, `bzip2` and the Boost and GMP headers. Download `sdcc-src-4.6.0.tar.bz2`
from [SDCC 4.6.0](https://sourceforge.net/projects/sdcc/files/sdcc/4.6.0/).
The script checks the archive SHA-256 and builds two MCS51 compilers in a
separate directory. Both use the pinned assembler, linker, libraries and
simulator. Choose fresh paths without spaces for `cc` and `out` each time.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
cc="$HOME/ak820-sdcc-test"
out=qmk-8051-ak820/.build/sdcc-test
bash tools/ak820-sdcc/build.sh "$HOME/Downloads/sdcc-src-4.6.0.tar.bz2" "$cc" &&
python3 -B tools/ak820-sdcc/probe.py "$cc" &&
bash tools/ak820-sdcc/regress.sh "$cc" &&
python3 -B tools/ak820-sdcc/groups.py "$cc" > "$cc/groups.json" &&
python3 -B tools/ak820-sdcc/layout.py "$cc" > "$cc/layout.json" &&
python3 -B tools/ak820-sdcc/measure.py "$cc" "$out" &&
python3 -B tools/ak820-opt/compare.py "$out/stock/rust" "$out/patched/rust"
```

The compiler probes and the SDCC suite run before the `main` build.
Each compiler gets its own preliminary build to determine the interrupt
context. Both images after Rust optimization must pass startup, stack and
interrupt checks. The comparison writes `$out/patched/rust/profile-tests/results.json`.
The [experiment](OPTIMIZATION-RESEARCH.md) leaves the pinned compiler in place
and produces no installation package.

## Test the register allocator

Use the archive and environment in the previous section. Choose fresh
`cc` and `out` directories. The first step builds the original compiler
and the version with the generator patch. The second adds the allocator
patch and a rule for the result of `OR`. Both patches apply only inside `cc`.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
cc="$HOME/ak820-sdcc-allocator"
out=qmk-8051-ak820/.build/allocator-test
bash tools/ak820-sdcc/build.sh "$HOME/Downloads/sdcc-src-4.6.0.tar.bz2" "$cc" &&
bash tools/ak820-sdcc/allocator.sh "$cc" &&
python3 -B tools/ak820-sdcc/probe.py "$cc" --allocator > "$cc/probe.json" &&
bash tools/ak820-sdcc/regress.sh "$cc" --allocator &&
python3 -B tools/ak820-sdcc/groups.py "$cc" --allocator > "$cc/groups.json" &&
python3 -B tools/ak820-sdcc/measure.py "$cc" "$out/base" &&
python3 -B tools/ak820-sdcc/allocator.py "$cc/allocator" "$out/base/patched/rust" "$out/trial" &&
python3 -B tools/ak820-sdcc/slots.py "$out/base/patched/rust" "$out/trial/rust" > "$cc/slots.json" &&
python3 -B tools/ak820-opt/compare.py "$out/base/patched/rust" "$out/trial/rust" &&
audit=audits/ak820-ralloc-20270101 &&
python3 -B "$audit/rgb_usb.py" "$out/base/patched/rust" "$out/trial/rust" "$cc/mixed" &&
python3 -B "$audit/backlog.py" "$out/base/patched/rust" "$out/trial/rust" "$cc/repeat" &&
python3 -B qmk-8051-ak820/tests/ak820_rgb/run.py --output "$cc/host-rgb.json" &&
python3 -B qmk-8051-ak820/tests/ak820_usb/run.py --os-indicators --mac-pc --gui-lock
```

The reference is the verified 43,451-byte image. Both sides use the same Rust
optimizer. Before building the firmware, `allocator.py` repeats the checks for
argument passing and sign extension. Check `passed` in `safety.json` and
`profile-tests/results.json` below `$out/trial/rust`. See `$cc/mixed/rgb-usb.json`
for input, RGB and USB timings. The repeat test in `$cc/repeat/backlog.json`
expects both images to lose the intermediate release after a prolonged USB
stall. All checks run without a device.

## Test the assembly changes

Use a separate source copy with the experimental tools and reports. Run the
allocator test above first and keep its variables. The following patches are
temporary. They change the firmware sources and the check for calls to shared
assembly routines. Each check accepts only its own list of 29 jumps and verifies
their linked bytes. The last steps undo the patches. If a command fails,
discard the test copy after saving the logs.

```sh
set -eu
n=audits/ak820-asm-20270101
audit=audits/ak820-ralloc-20270101
base="$out/base/patched/rust"
ref="$out/trial/rust"
asm="$out/asm/rust"
tails="$out/tails/rust"
fixed="$out/copy-fixed/rust"
final="$out/final/rust"
python3 -B "$n/survey.py" "$ref" > "$cc/allocator-survey.json"
git apply "$n/foreground.patch"
python3 -B tools/ak820-sdcc/allocator.py "$cc/allocator" "$base" "$out/asm"
python3 -B "$n/survey.py" "$asm" > "$cc/asm-survey.json"
python3 -B tools/ak820-opt/compare.py "$base" "$asm"
python3 -B "$n/tails.py" "$asm" "$tails"
git apply "$n/tail-check.patch"
python3 -B tools/ak820-opt/compare.py "$base" "$tails"
python3 -B "$n/ledger.py" "$base" "$tails" "$cc/ledger.json"
git apply -R "$n/tail-check.patch"
git apply "$n/light.patch" "$n/copy.patch"
python3 -B tools/ak820-sdcc/allocator.py "$cc/allocator" "$base" "$out/copy"
python3 -B "$n/compact.py" "$base" "$tails" "$out/copy/rust" "$fixed" --final
git apply "$n/last-check.patch"
python3 -B tools/ak820-opt/compare.py "$base" "$fixed"
git apply -R "$n/last-check.patch"
python3 -B "$n/saves.py" "$base" "$fixed" "$cc/saves.json"
python3 -B "$n/trim.py" "$base" "$tails" "$out/copy/rust" "$fixed" "$final"
python3 -B "$n/reads.py" "$base" "$fixed" "$final" "$cc/reads"
git apply "$n/save-check.patch"
python3 -B tools/ak820-opt/compare.py "$base" "$final"
python3 -B "$n/ledger.py" "$base" "$final" "$cc/final-ledger.json"
python3 -B "$n/helpers.py" "$base" "$final" "$cc/helper-tests"
python3 -B "$n/paths.py" "$base" "$ref" "$final" "$cc/paths"
python3 -B "$n/linked-angle.py" "$base" "$tails" "$final" "$cc/pulse"
python3 -B "$audit/rgb_usb.py" "$base" "$final" "$cc/final-mixed"
python3 -B "$audit/backlog.py" "$base" "$final" "$cc/final-repeat"
python3 -B qmk-8051-ak820/tests/ak820_rgb/run.py --output "$cc/final-rgb.json"
python3 -B qmk-8051-ak820/tests/ak820_usb/run.py --os-indicators --mac-pc --gui-lock
git apply -R "$n/save-check.patch" "$n/copy.patch" "$n/light.patch"
git apply -R "$n/foreground.patch"
```

Builds with the compact driver are restricted to the exact `main`
images in the [survey](../audits/ak820-asm-20270101/summary.json).
`compact.py` checks the driver references, runtime library members and image
hash after linking. Do not apply the driver or dead-code changes on their own.
For the intermediate 43,063-byte image omit `copy.patch` and `--final`,
use `tight-check.patch` instead of `last-check.patch` and use fresh output
directories. Stop after the comparison of `$fixed` and undo the applied patches.

## Reproduce the journal and keymap experiment

Keep the compiler and both controls from the assembly experiment. Run in
the same disposable copy after the previous patches have been undone.
Install the `patch` utility if needed. The script leaves the experimental
sources in this copy for inspection.

```sh
set -eu
next=audits/ak820-next-20270101
compiler=$(realpath "$cc/allocator")
generator=$(realpath "$base")
parent=$(realpath "$final")
bash "$next/replay.sh" "$compiler" "$generator" "$parent"
bash "$next/qualify.sh" "$generator" "$parent"
```

The build and reports use `qmk-8051-ak820/.build/next04/`. The replay
checks the IHX hash, startup, stack and interrupts before regression.
See `delta.json` for the comparison with the 42,980-byte image. The command
count check uses a separate copy of the controller test. No device is needed.

## Reproduce the Vial action experiment

Keep the compiler and generator from the previous step. Save the absolute
path to its 42,705-byte output before changing directories. Start a fresh
disposable copy with the same dependencies and the unmodified QMK sources
and tests. The script applies all three sets of patches there. It leaves the
sources and reports in that copy. The installed keyboard is never accessed.

```sh
set -eu
control=$(realpath qmk-8051-ak820/.build/next04/output/rust)
cd "$fresh_copy"
plus=audits/ak820-vialplus-20270101
bash "$plus/replay.sh" "$compiler" "$generator" "$control"
bash "$plus/qualify.sh" "$generator" "$control"
```

Set `fresh_copy` to the new project root. Under
`qmk-8051-ak820/.build/plus07/`, `output/rust/` contains the checked image
and `delta.json` compares the two experiments. The
[results](OPTIMIZATION-RESEARCH.md#vial-actions-and-recording) apply only
to that experimental main image. Keep the release catalog and installer
on their original action set.

## XRAM allocation

Keep the complete Vial build from the previous step, including
`plus07/final/parameter-spills-context.json`. Set `fresh_copy` to another
disposable source copy with the same dependencies and unmodified QMK
sources. Keep `generator` set to the absolute path of the 43,451-byte
control. From the Vial project root, run the following commands offline.

```sh
set -eu
vial_parent=$(realpath qmk-8051-ak820/.build/plus07/output/rust)
cd "$fresh_copy"
ram=audits/ak820-xram-20270101
bash "$ram/replay.sh" "$generator" "$vial_parent"
bash "$ram/qualify.sh" "$generator" "$vial_parent"
```

The first script applies the experiment patches, reuses the Vial assembly
and runs the byte lifetime check through `link.py`. It checks startup,
stack and interrupts after each link. Under `qmk-8051-ak820/.build/ram09/`,
`output/rust/allocation.json` contains the memory map, `placed/rust/`
holds the final image and `audit.json` records the [independent address
checks](OPTIMIZATION-RESEARCH.md#xram-allocation). The second script runs
the offline suites and writes the timing comparison to `delta.json`.

## More Vial actions

From the XRAM project root, keep the same absolute paths in `generator`
and `vial_parent`. Set `fresh_copy` to another disposable copy with
unmodified QMK sources, the project tools and all preceding experiment
directories. The scripts need GNU patch and the same offline dependencies.

```sh
set -eu
ram_parent=$(realpath qmk-8051-ak820/.build/ram09/placed/rust)
cd "$fresh_copy"
more=audits/ak820-vialmore-20270101
build=qmk-8051-ak820/.build/more01
bash "$more/replay.sh" "$generator" "$vial_parent"
bash "$more/qualify.sh" "$generator" "$ram_parent"
python3 -B "$more/sweep.py" "$generator" "$(realpath "$build/placed/rust")" "$build/sweep" --jobs 6
```

The first script verifies the input assembly, applies the new action rules
and repeats the XRAM allocation. It checks startup, stack and interrupts
at each link. The second runs the offline tests against the previous
XRAM result. The last command checks every new modifier and usage pair
through Combo and Tap Dance. See [the results](OPTIMIZATION-RESEARCH.md#more-vial-actions).
For two clean copies that completed the first script, compare their
absolute project paths with
`python3 -B "$more/reproduce.py" "$first_root" "$second_root" "$report"`.

## Published source releases

For a published source release, use a clean checkout of its exact tag and the
instructions shipped with that tag. Do not mix its approved bundle with source
or installer files from another commit. A source build by itself does not
create an approved release bundle.
