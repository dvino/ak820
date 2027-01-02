Русский перевод: [CI и выпуски](ru/CI.md).

# CI and releases

The [firmware workflow](../.github/workflows/firmware.yml) runs on branch
pushes, pull requests, version tags and manual launches. The release
profile `main` includes all 17 modules. CI uses no keyboard or private
factory ROM.

## Checks

Linux workers check source and workflow syntax, host unit tests, compiler
contracts and models of interrupted flash writes. The build uses SDCC 4.6.0
and checks memory, startup, stack and all enabled interrupts on the linked
image before running the firmware regressions.

Assembly rechecks the image, symbols, configuration, schema, catalog and
reviewed input files. Changed inputs invalidate the corresponding checks.
The packaging job runs `verify` from the manual command line and stages
the same five files used for publication. The release catalog and the
manifest inside the ZIP must match the firmware and its checksums.

A manual run can reuse an eligible completed qualification run by its
`qualified_run_id`. It can check the package without publishing a release.

## Publication

Only a push of the tag `v0.7.0-beta.2` starts publication. The tagged
commit must be in the history of `origin/main`. The workflow checks the
tag, stages the files again and verifies the hashes before creating a
GitHub prerelease.

- `firmware-bundle.zip` contains the Main program and build metadata.
- `firmware-matrix.json`, `capability-catalog.json` and
  `release-catalog.json` describe that build.
- `SHA256SUMS` lists the checksums of the four files.

Host and CPU tests do not establish physical keyboard behavior or data
retention after a power loss. Matching schema numbers alone do not make
settings from an earlier image compatible. Installation resets settings.

## Local checks

Run these commands from the repository root.

```sh
python3 tools/ci_checks.py
python3 tools/check_docs.py
```

For the local build and controller checks, see [Build](BUILD.md).
