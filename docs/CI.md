Русский перевод: [CI и выпуски](ru/CI.md).

# CI and releases

The [release workflow](../.github/workflows/windows-installer.yml) runs for
branch pushes, pull requests, version tags and manual launches. `main` is its
only release profile and includes all 17 selectable modules. Other profile
compositions are development-only. CI does not access a keyboard or private OEM
ROM.

## Firmware and installer jobs

The Linux shared job checks Python and shell syntax, workflow syntax, selected
Python correctness errors, host unit tests, compiler contracts, and host power
loss models. Its dependencies and GitHub Actions are pinned.

The `Qualify firmware (main)` job creates a fresh bootstrap, derives a
source/IRQ context, builds the exact release image with SDCC 4.6.0 and runs its
memory, stack, interrupt and offline regression gates. It preserves the complete
final and bootstrap evidence. `Revalidate and assemble release profiles`
restores that evidence and rechecks exact-image policy, review and packaging
inputs before assembling the approved bundle. A missing input, changed source,
unknown path, overflow, test failure or skipped required gate stops assembly.

Branch and main pushes produce version packages and Actions artifacts after
the gates pass. Their companion catalog is read-only with
`flashing_authorized=false` and settings writes disabled. Publication uses a
separate check for the exact version tag and verifies that its commit is an
ancestor of `main`. Package creation and artifact availability do not by
themselves publish a release or authorize device operations.

The Actions artifact includes `SHA256SUMS` for its archives and unpacked
catalog files. After tag approval, CI stages the exact publication files and
generates a separate `SHA256SUMS` for that directory. The catalog archive
also contains a manifest for its internal files.

Host and CPU models are distinct from live protocol and physical checks. CI
does not establish keyboard behavior or durable storage after power loss.

## Validation time

Release assembly runs the exact-image validators again against the preserved
CI build trees. Parallel validation workers may reuse successful results only
within the current assembly process and only after checking the complete input
snapshot. Changed inputs require fresh validation. This does not skip the
other image, source, memory, runtime, test-log or release-policy checks.

## Catalogs and evidence

The installer catalog contains one release profile, `main`. The firmware
matrix and capability catalog are generated from the exact qualified CI build.
Do not copy identities from another image. Installer approval binds the image,
its source commit and its measured artifacts. A catalog entry does not prove
physical behavior or authorize writes.

Live settings backup, export, restore and update with transfer are blocked for
v3 and v4 settings, including NVM schema `0x082004`. No earlier-image
compatibility, backward migration or cross-version transfer is supported.
Installer settings operations require the exact current image identity. A
shared profile name or NVM schema does not establish compatibility.

## Publication and local checks

The workflow names its required jobs `Linux syntax and shared host checks`,
`Qualify firmware (main)`, `Revalidate and assemble release profiles` and
`Package fresh beta.7 artifacts`.
Only the separate exact-tag and `main` ancestry check allows the tagged
publication step. Manual artifact reuse is limited to a completed successful
qualification run with matching source ancestry and allowed changes.

For local syntax and documentation checks, run these commands.

```sh
python tools/ci_checks.py
python tools/check_docs.py
```

To build and qualify the current release profile locally, follow [Build](BUILD.md).
A local pass does not establish a successful GitHub run, publication or
physical behavior.
