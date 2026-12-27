Русский перевод: [Каталог возможностей](ru/DEVELOPMENT-CATALOG.md).

# Development capability catalog

`tools/build_capability_catalog.py` describes exact qualified development images.
Each entry needs the image's foreground, startup and interrupt proof, base logs
and profile tests. Source presence and passing unit tests do not supply that
qualification or authorize installation, settings writes or publication.

The [matrix](../web/firmware-matrix.json) and the
[capability catalog](../web/capability-catalog.json) describe one beta.6
image, `main`, with all 17 selectable modules. The repository and branch
artifacts keep a read-only catalog. A branch package can already list `main`
in `installable_profiles` and mark the matrix row as `installable`. These
flags do not authorize a device write.

The [release step](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.6)
sets `flashing_authorized` in the release descriptor, capability catalog and
image entry. Check all three and match the profile and both IHX and CODE
hashes in `flashing_authorized_images`. Installation still requires fresh
confirmation in the app. Settings writes remain unauthorized.

Join qualified records by exact IHX SHA256. Profile names are display labels.
The linked-window `code_identity` does not replace the permanent packed CODE
identity used for settings restoration. Packing includes entry, callbacks and
the native erase helper absent from the sparse linked windows.

`module_storage` uses `ak820-module-storage-contract-1`. Schema03 reserves eight
Tap Dance rows and eight Key Override rows. Use `enabled_entries` for available
rows. Schema02 has no extension storage. See the [module matrix](MODULE-MATRIX.md)
for current composition.

Read standard Vial fields from `runtime_qmk_settings` and
`modules.qmk_settings.enabled_qsids`. Read AK820 fields from
`runtime_ak820_settings` and `modules.ak820_settings.enabled_selectors`.
Keep these lists separate when sending commands. Standard fields use `qsid`
and AK820 fields use `selector`. Each group declares its own `wire_prefix`
and `wire_commands`. Each field lists its width, encoding, range, NVM offset
and consumers. See the [record format](MODULE-STORAGE.md).

AK820 selector 22 defaults to Russian Caps Word rules (1). Selector 23 requires
the marker in the exact linked image. In `main` it sets a 300 ms Leader timeout.
A zero Tap Dance term selects 200 ms independently of QSID 7.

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
