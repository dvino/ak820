Русский перевод: [Каталог возможностей](ru/DEVELOPMENT-CATALOG.md).

# Development capability catalog

`tools/build_capability_catalog.py` describes exact qualified development images.
Each entry needs the image's foreground, startup and interrupt proof, base logs
and profile tests. Source presence and passing unit tests do not supply that
qualification or authorize installation, settings writes or publication.

The checked-in [matrix](../web/firmware-matrix.json) and
[capability catalog](../web/capability-catalog.json) describe the 0.7.0-beta.2
`main` image with all 17 modules. Its IHX SHA256 is
`e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661` and its
packed CODE size is 44,579 bytes. Catalog status fields do not authorize a
device write. The beta.2 package has five public files, `firmware-bundle.zip`,
`firmware-matrix.json`, `capability-catalog.json`, `release-catalog.json` and
`SHA256SUMS`. There is no packaged installer.

AK Configurator verifies the selected image and requires fresh confirmation
before flashing. Supplying an OEM backup is not required to install or update
custom firmware. See [installation](INSTALL.md) and the [source manual](MANUAL.md).

Join qualified records by exact IHX SHA256. Profile names are display labels.
The linked-window `code_identity` does not replace the permanent packed CODE
identity used for settings restoration. Packing includes entry, callbacks and
the native erase helper absent from the sparse linked windows.

`module_storage` uses `ak820-module-storage-contract-1`. Schema04 reserves eight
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
the marker in the exact linked image. In the 0.7.0-beta.2 `main` image it sets a
300 ms Leader timeout. A zero Tap Dance term expires once at least 1 ms
has elapsed.

`FE 0C` resets public QMK settings and preserves the four private AK820
settings. `VIA 06` separately resets the saved default layer to layer 0, clears
active layers and enables One Shot after a successful save. See
[Build profiles](BUILD-PROFILES.md). Catalog export does not promote a host
model to physical behavior or power-loss persistence.

In the checked-in 0.7.0-beta.2 catalog, `accepted_record_versions` contains only 4
and `accepted_source_schemas` contains only `0x082004`. Offline
planning also requires exact image hashes; a matching schema alone cannot
identify a supported backup. Settings are not migrated from earlier firmware
images. An optional OEM backup is only needed to restore the owner's OEM image.
See [module storage](MODULE-STORAGE.md) for the storage contract.
