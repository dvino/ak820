Русский перевод: [Каталог возможностей](ru/DEVELOPMENT-CATALOG.md).

# Development capability catalog

`tools/build_capability_catalog.py` describes exact qualified development images.
Each entry needs the image's foreground, startup and interrupt proof, base logs
and profile tests. Source presence and passing unit tests do not supply that
qualification or authorize installation, settings writes or publication.

The [matrix](../web/firmware-matrix.json) and the
[capability catalog](../web/capability-catalog.json) describe one beta.6
candidate, `main`, with all 17 selectable modules. The companion reads this
catalog. A branch build or a package from Actions on `main` remains a candidate
until a tagged release is published.

Join qualified records by exact IHX SHA256. Profile names are display labels.
The linked-window `code_identity` does not replace the permanent packed CODE
identity used for settings restoration. Packing includes entry, callbacks and
the native erase helper absent from the sparse linked windows.

`module_storage` uses `ak820-module-storage-contract-1`. Schema03 reserves eight
Tap Dance rows, eight Key Override rows and the QMK Settings record even when
those commands are disabled. Use `enabled_entries` and `enabled_qsids` to show
controls. Historical schema02 has no extension storage. See the
[module matrix](MODULE-MATRIX.md) for current composition; missing measurements
remain unknown.

Each setting lists its QSID, width, encoding, range, NVM offset and consumers.
QSID 22 defaults to Russian Caps Word rules (1). For QSID 23 the catalog
requires the marker in the exact linked image. In `main` it sets a 300 ms
Leader timeout. Tap-code delays apply only to the listed helpers. A zero
Tap Dance term selects 200 ms independently of QSID 7.

Current builds require the audited pass30 chain and a fresh source/IRQ context;
see [Build profiles](BUILD-PROFILES.md). Qualification checks exact sources,
pinned tools, transform proofs and image before full regressions. Catalog
export preserves these distinctions and does not promote a successful host
model to physical behavior or power-loss persistence.

For `main`, `accepted_record_versions` contains only 3. The only entry in
`accepted_source_schemas` is `0x082003`. Offline planning also requires the
exact current image hashes. A matching schema alone cannot identify a supported
backup. Beta.5 backups are unsupported. Live v3 backup, export, restore and
update with settings transfer remain blocked. See
[module storage](MODULE-STORAGE.md) for initial OEM installation.
