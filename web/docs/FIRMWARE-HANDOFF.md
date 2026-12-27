Русский перевод: [Передача для разработки приложения](ru/FIRMWARE-HANDOFF.md).

# Desktop development handoff

The current release configuration has one selectable image profile, `main`, containing all 17 selectable modules. The repository and branch builds provide read-only catalogs. For beta.7, require the published [v0.6.0-beta.7](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.7) catalog and explicit installation authorization for the exact `main` image. If either is missing, block installation. The app must still check the keyboard, image and recovery copy and request fresh confirmation. The catalog does not authorize settings writes or establish hardware behavior. [Firmware status](../../docs/STATUS.md) records the current release state.

## Firmware and profile contract

Beta.7 has one selectable `main` profile with all 17 modules. Its storage schema is `0x082004` and its settings record is version 4. A Vial layer cannot enable a module absent from the exact image. Determine capabilities from a catalog generated for that image and the runtime protocol, not from stale beta.6 catalogs or the profile name.

## Direct v1

Direct v1 exposes an 82-entry HSV8 palette (246 bytes), using Vial LED indices. Negotiate capabilities before use; do not infer support from the profile name. `direct_snapshot()` reads a coherent palette generation. `set_direct_frame()` sends all entries in sequential chunks of at most eight LEDs, then commits once against the snapshot generation. The host clamps V to 160. An unfinished upload expires after 1000 ms; incomplete, malformed or conflicting uploads do not replace the active palette. A committed frame advances generation. Conversion and scan-boundary publication can still be pending when the commit returns.

The palette is RAM-only. Snapshot and frame operations do not select Direct, enable RGB, or write EEPROM. Suspend or USB keyboard reset cancels pending work. Physical LED and DMA behavior still needs device validation. See the [Direct guide](../../docs/DIRECT.md) for packet fields and the complete API.

The checked-in [matrix](../firmware-matrix.json) and [capability catalog](../capability-catalog.json) describe an earlier build and do not establish v4 capabilities or authorize a device write. Match entries by exact image identity, and negotiate runtime support with Direct before using it. Do not infer capabilities from a profile name.

A branch package can list `main` in `installable_profiles`. Require `flashing_authorized=true` in the release descriptor, capability catalog and selected image. Match the profile, IHX SHA256 and CODE SHA256 against the entry in `flashing_authorized_images` before offering installation. See the [catalog checks](../../docs/DEVELOPMENT-CATALOG.md).

The `guide.en` and `guide.ru` paths are relative to `web/`. During development, resolve them against the current checkout; a published companion package must include matching guides for offline help. Match every catalog to its exact image hashes.

## Typed settings and validation

Keep six layers, both encoder directions, macros, Combo and RGB. Enable editors only for modules supported by the exact image.

- **Tap Dance** has eight ten-byte entries at NVM offsets `0x6c4`–`0x713`. Actions support basic and modified keys, unmodified Mouse Keys `0xcd`–`0xdf`, consumer keys `0xa8`–`0xc2`, Caps Word toggle, and supported layer actions. Each entry has its own term. A new entry defaults to 200 ms. An explicit zero resolves at the first elapsed millisecond greater than zero. The third press immediately emits three single-tap pulses. Each later press in the same series emits one more pulse. See [Tap Dance](../../docs/COMPACT-TAP-DANCE.md).
- **Combo** has eight ten-byte entries at `0x658`–`0x6a7`. Two to four distinct basic inputs are required for an active slot. Partial entries are allowed. Outputs include basic or modified keys, modifiers, unmodified Mouse Keys `0xcd`–`0xdf`, consumer keys `0xa8`–`0xc2` and Caps Word toggle. The shared term is QSID 2.
- **Key Override** has eight ten-byte rows at `0x718`–`0x767`. The trigger is zero or `0x04`–`0xa4`. The replacement is `KC_NO` or a supported modified basic key. The layer mask is 16 bits. Incomplete rows can be stored but do not activate without a valid trigger, activation option and available layer. Reject reserved option bit `0x40` and invalid entries, even if disabled.
- **Alt Repeat** has eight six-byte entries at `0x7c0`–`0x7ef`. Each stores two keycodes, modifiers and options. Each keycode is zero or below `0x5000` with a basic low byte `0x04`–`0xa4`. Reject the high four option bits. Use the typed codec for all fields.
- **QMK Settings v4** supports standard QSID 1–7 and 9–27, with 8 absent. Query with `FE 09`, Get and Set with `FE 0A` and `FE 0B`, and reset standard fields with `FE 0C`. The 52-byte record starts at `0x780`. Standard selectors 22 and 23 are distinct from AK820 private `FD` selectors 22 and 23. Private selectors set Caps Word language and Leader timeout. Read the latter default from the exact image marker. Private selectors 24 and 25 address the default layer mask and One Shot enable bit in the NVM header. Standard reset preserves all four private settings. See [ranges and defaults](../../docs/QMK-SETTINGS.md).
- **Mouse Keys** support four cursor directions, eight buttons, four wheel directions and three acceleration keys. Mouse timing and speed fields use QSID 9–17. Layer actions include `MO`, `TG`, `TO`, `DF`, `LM`, `TT` and `OSL` for the six layers. Validate each action against the exact image. Magic QSID 21 contains ten options, including NKRO and modifier swaps.

Use the shared typed codec for row ranges, reserved bytes and CRC. A write must check the response, getter and full NVM readback including adjacent bytes. Stop at the first error or mismatch. Do not retry or blindly restore. Preserve blank default storage when the effective value is unchanged. See [Key Overrides](../../docs/COMPACT-KEY-OVERRIDES.md) and [Mouse Keys](../../docs/COMPACT-MOUSE-KEYS.md).

## Image matching, connection, and backups

Validate the selected source and exact image identity against a matching catalog before enabling a write path. Unknown or ambiguous device identity blocks mutation. Connect explicitly in read-only mode first. A user action is required for each change. Disconnect, timeout, storage fault or readback mismatch stops the operation without retry or automatic continuation. These requirements do not authorize device operations.

The offline codec uses backup format `ak820-settings-backup-2` for schema 04, extension JSON version 1 and settings version 4. Previous formats may be decoded offline. Migration to or from v4 is forbidden. Settings source and target must be the same exact current image, including a source candidate when that is the current image. A shared schema, profile name or transition record does not permit migration between images. The identity includes IHX and packed CODE hashes, definition hash, schema, features and supported keycodes.

Live backup, export, update transfer and restore remain blocked for v4. Offline `load_profile(bundle, native_backup, trusted_catalog=matrix)` and candidate catalogs do not provide a live path or prove device behavior. Initial OEM installation is separate. OEM recovery requires source ownership and protected-region checks. A filename or USB VID/PID alone does not establish ownership. See [backup requirements](REQUIREMENTS.md#5-settings-backups-and-oem-firmware).

Validate matrix and encoder mappings and key-bearing macro commands using `image_keycode_supported` in their actual context. Tap Dance accepts both encoder directions. Leader, dynamic macro and Auto Shift controls require physical matrix positions. Macro actions cannot invoke Space Cadet. Key Override mode controls allow macro tap but not explicit down or up. Temporary dynamic recordings, held or queued One Shot state and session mode switches are not durable settings. Combo state changes clear held actions and require release of held keys.

## Desktop implementation sequence

Follow [the agreed plan](PLAN.md) without selecting a new UI foundation in this handoff:

1. Test the Entropy native Rust/egui editor and browser/Wasm path with recorded AK820 replies and a fake transport. Compare the bounded Pipette baseline against the same required features and fixture failures. Separately prove browser permission and a read-only request; assess the native loader separately. Do not reset, enter a loader, or write during this stage. Record the working end-to-end result, maintenance, license, coverage and adaptation cost before choosing a base.
2. Define shared model, protocol, firmware, backup and release/catalog data contracts. Reuse the current catalog/configuration generators and the Python packer/workflows as behavioral references. Add fixtures for exact-image acceptance, rejection, migration, limits, and backup compatibility. Keep catalog generation and image qualification explicit; do not infer capabilities from a release label or a profile name.
3. Adapt the selected native client and shared editor for Windows, Linux x86_64, macOS arm64 and x86_64. Implement exact-image capability display, complete reads, supported editors, help in Russian and English, local backup history, offline firmware/catalog/help, and fail-stop USB behavior. Verify each OS build, USB path, startup, and memory use separately.
4. Add live backup, export, update transfer, restore and OEM rollback only after source ownership, device matching, and the operation sequence are proven. OEM-only initial installation is separate. A catalog does not establish that these operations work on hardware. Keep exact-image checks, confirmation, cancellation before erase, post-write verification and stop conditions.
5. Treat the OS-layout helper as a separate optional stage. Profiles that provide the OS indicator or Mac/PC support require exact-image offline qualification before release. The desktop helper, platform layout detection and end-to-end integration with a physical keyboard remain to be implemented and tested. Pause helper device access during firmware operations.

Requirements and acceptance gates remain in [REQUIREMENTS.md](REQUIREMENTS.md); stage dependencies and stop conditions remain in [PLAN.md](PLAN.md). Current published firmware and verification state are recorded in [firmware status](../../docs/STATUS.md).
