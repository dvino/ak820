Русский перевод: [Профили сборки](ru/BUILD-PROFILES.md).

# Build profiles

`main` is the only release profile. It enables all 17 selectable modules in
one image. The other named compositions remain available for development and
feature-guard comparisons. They are not installer choices or release targets.
See the [profile catalog](profiles/README.md) and [module matrix](MODULE-MATRIX.md).

Run `python3 tools/configure_firmware.py list` in the repository root to
inspect the available configurations. The [build guide](https://github.com/dvino/ak820/blob/main/docs/BUILD.md)
shows how to build `main` with SDCC 4.6.0 and generate its interrupt analysis
inputs. Use only inputs from the exact image being checked.

The release profile uses the audited build transformations recorded in the
build report. Qualification checks the exact linked image, its memory layout,
foreground and startup paths, and every enabled interrupt before running the
offline regression suites. A source composition or an unmeasured catalog row
does not qualify an image. See [Testing](https://github.com/dvino/ak820/blob/main/docs/TESTING.md) and [Status](STATUS.md).

Settings compatibility is current-image-only. No compatibility with an earlier
image is implied. The installer and settings catalog must identify the exact
current image. A profile name or shared NVM schema alone does not establish
compatibility. Development compositions do not inherit release qualification.
