Русский перевод: [Каталог возможностей](ru/CAPABILITY-CATALOG.md).

# Development capability catalog

`tools/build_capability_catalog.py` creates an offline capability catalog
from qualified development builds. It never opens a device.

```sh
python tools/build_capability_catalog.py \
  --build-dir qmk-8051-ak820/.build/example \
  --toolchain /path/to/pinned-toolchain --output /tmp/capabilities.json
```

Repeat `--build-dir` to include several images. Build directories must be beneath
the QMK source root. Run the configured builder's complete qualification first.
Generation reads local files and never opens a device. A missing, stale, changed,
unknown or incomplete input stops generation. An existing output is replaced only
after every selected build passes verification.

The verifier repeats configured-build inspection: compiler input hashes, named
profile, actual linked feature symbols and instruction bytes, IHX/MAP/MEM hashes,
startup, memory windows and resources. It reconstructs runtime safety from the
foreground, startup and IRQ reports, checks their current checker identities,
and compares the summary and configuration report. The required base and
supplemental suites must pass for that image. Retained base logs must stay inside
the build directory and match their SHA256 and parsed test counts, including
aggregate counts. Supplemental logs and current test sources must match. These are local build and host/CPU evidence, not independent
release approval or physical measurements.

JSON uses `ak820-development-capability-catalog-1`. Each image records the model
`ajazz/ak820`, saved-settings schema, features, fixed limits from bound compiler
source, fixed profile timing, linked resources and artifact/evidence hashes.
The linked CODE fingerprint covers `[0x28a0,0x3000)` and
`[0x3027,0xd700)`, including gaps. This gives 44,601 bytes to hash. The
[code budget](../../docs/RESOURCE-BUDGET.md) counts the bytes available
for linked sections separately.

For `sha256-code-windows-zero-v1` start with the ASCII string
`ak820-code-windows-zero-v1` and a NUL byte. For each range in order,
append its start and exclusive end as four-byte big-endian integers,
then every byte of the range. Fill missing IHX addresses with zeros.
The SHA256 of this sequence is `code_identity.sha256`. An explicit zero
and an omitted byte give the same result. A nonzero byte in a gap changes
the hash. Duplicate fingerprints are rejected.

This hash excludes startup and interrupt code added by the packer,
settings and protected regions. It cannot identify a complete installed
image. Verify the packed image and the source of the catalog separately.
Reports and hashes alone do not authenticate a release.

The checked-in catalog sets `release_approved`, `flashing_authorized`,
`settings_writes_authorized` and `hardware_validated` to false. The
[release process](../../docs/CI.md) can approve an exact image for beta
installation. This does not confer settings permissions or establish
physical validation. See [image checks and installation](FIRMWARE-HANDOFF.md).
