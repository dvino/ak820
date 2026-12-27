Русский перевод: [Передача для разработки приложения](ru/FIRMWARE-HANDOFF.md).

# Desktop development handoff

The current release configuration has one selectable image profile, `main`, containing all 17 selectable modules. The repository and branch builds provide read-only catalogs. Only the catalog in [v0.6.0-beta.6](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.6) authorizes installation of the specified `main` image. The app must still check the keyboard, image and recovery copy and request fresh confirmation. The catalog does not authorize settings writes or establish hardware behavior. [Firmware status](../../docs/STATUS.md) records the current release state.

The beta.6 catalog lists two exact-image capabilities. `combo_actions: ["caps-word-toggle"]`
permits Caps Word (`0x7c73`) as a Combo output. `macro_layer_tap: true` permits
macro-on-tap, layer-on-hold codes `0x40F0`–`0x45FF` with low bytes `F0`–`FF`
on physical matrix keys. Missing fields mean no support. Candidate fields do not
authorize a device write or establish physical behavior.

## Firmware and profile contract

The current selectable profile is `main`, which includes all 17 selectable modules. The historical profile guides do not describe additional release choices. A Vial layer cannot enable a module absent from the installed image.

The `main` image uses QMK Settings and storage schema 03. Storage reserves all three extension types. QSID availability follows the exact image and current source configuration. This does not establish live v3 backup, export, update transfer or restore support.

## Direct v1

Direct v1 exposes an 82-entry HSV8 palette (246 bytes), using Vial LED indices. Negotiate capabilities before use; do not infer support from the profile name. `direct_snapshot()` reads a coherent palette generation. `set_direct_frame()` sends all entries in sequential chunks of at most eight LEDs, then commits once against the snapshot generation. The host clamps V to 160. An unfinished upload expires after 1000 ms; incomplete, malformed or conflicting uploads do not replace the active palette. A committed frame advances generation. Conversion and scan-boundary publication can still be pending when the commit returns.

The palette is RAM-only. Snapshot and frame operations do not select Direct, enable RGB, or write EEPROM. Suspend or USB keyboard reset cancels pending work. Physical LED and DMA behavior still needs device validation. See the [Direct guide](../../docs/DIRECT.md) for packet fields and the complete API.

The [matrix](../firmware-matrix.json) and [capability catalog](../capability-catalog.json) are read-only candidate data and do not authorize a device write. Match entries by exact image identity, and negotiate runtime support with Direct before using it. Do not infer capabilities from a profile name.

A branch package can list `main` in `installable_profiles`. Require `flashing_authorized=true` in the release descriptor, capability catalog and selected image. Match the profile, IHX SHA256 and CODE SHA256 against the entry in `flashing_authorized_images` before offering installation. See the [catalog checks](../../docs/DEVELOPMENT-CATALOG.md).

The `guide.en` and `guide.ru` paths are relative to `web/`. During development, resolve them against the current checkout; a published companion package must include matching guides for offline help. Match every catalog to its exact image hashes.

## Typed settings and validation

Keep the existing six-layer keymap, encoder mapping, macros, Combo, and RGB behavior. Add schema 03 editors only when the exact image enables the corresponding module:

- **Tap Dance:** eight entries, `TD(0)`–`TD(7)`. Actions accept `KC_NO` or basic/modified basic keycodes in the documented ranges; special actions, nested dances, layers, macros, consumer and mouse actions are rejected. A term of zero means 200 ms; explicit terms are 1–32767 ms. Each entry uses its own term, not QMK Settings QSID 7.
- **Key Overrides:** eight rows. Validate the trigger (`0x04–0xa4`), replacement (`KC_NO` or a supported modified basic keycode), six-layer mask (1–63), and option bits. Empty rows are all zero; invalid disabled rows are still invalid. Unsupported option bits and rows without an activation option must fail validation.
- **QMK Settings** in classic Vial. Compare `FE 09` with
  `runtime_qmk_settings`. In `main`, the fields are 1, 2, 3, 4, 6, 7, 18 and
  19. Get and Set use `FE 0A` and `FE 0B`. Reset (`FE 0C`) restores only these
  fields. See [field ranges and defaults](../../docs/QMK-SETTINGS.md).
  - Combo and Tap-Hold terms accept 0–10,000 ms. The Auto Shift threshold
    accepts 0–1,000 ms and defaults to 175 ms. Auto Shift starts disabled.
    The seven flags use mask `0x7f`. Sending the same flags preserves an
    `AS_ON` or `AS_OFF` session selection.
  - The One Shot timeout accepts 0–60,000 ms. Zero disables the timeout.
    Releasing an unused OSM key starts or refreshes the timer.
  - Macro tap delays 18 and 19 accept 0–1,000 ms. Neither applies to
    physical Auto Shift taps or separate macro Down and Up commands.
- **AK820 settings**. Read selectors from `runtime_ak820_settings` and
  compare them with the exact image catalog. Use `FD 0A` and `FD 0B` for
  Get and Set. Selector 22 selects English (0) or Russian (1, default)
  Caps Word rules. Selector 23 sets the Leader timeout to 1–1,000 ms.
  Read its default from the image marker. In beta.6 it is 300 ms. Keep both
  selectors out of standard Vial requests. See the [record format](../../docs/MODULE-STORAGE.md).

Use the shared typed codec and firmware contract for range, reserved-byte, CRC and row validation. A setting write must check the response, getter and full NVM readback, including neighboring bytes. Stop at the first error or mismatch; do not retry or attempt blind recovery. An unchanged effective value must preserve blank/default storage without an unnecessary write. See [Tap Dance](../../docs/COMPACT-TAP-DANCE.md), [Key Overrides](../../docs/COMPACT-KEY-OVERRIDES.md), and [QMK Settings](../../docs/QMK-SETTINGS.md).

## Image matching, connection, and backups

Validate the selected firmware source and its exact image identity against a catalog entry before asking for operation permission or enabling any write path. Match the connected model/revision and installed CODE to that entry; unknown or ambiguous identity blocks mutation. Start with an explicit, read-only connection and read the complete supported settings before enabling edits. Require a user action for each change, verify it by readback, and stop on disconnect, timeout, storage error, or mismatch. Never retry writes or continue automatically. These defaults follow [the requirements](REQUIREMENTS.md), and do not grant permission to operate a physical keyboard during development.

Offline codecs support the documented backup versions, but current settings sources and targets are limited to the exact current image listed in the generated catalog. Beta.5 is not an allowed restore source. No v3 live backup, export, update transfer or restore flow is available. OEM-only initial installation is a separate operation and does not imply settings restore support. See [module storage](../../docs/MODULE-STORAGE.md) and [settings backup requirements](REQUIREMENTS.md#5-settings-backups-and-oem-firmware).

The offline host API `load_profile(bundle, native_backup, trusted_catalog=matrix)` does not provide a live v3 path. Candidate catalog data is read-only. Its per-image `settings_identity` contains exact IHX and permanent packed CODE SHA256, definition SHA256, NVM schema, profile features, explicit supported keycodes, and Combo/extension versions. This identity model does not authorize an operation or prove physical behavior.

A catalog allows same-image restore by default. Other image pairs require an explicit `settings_transitions` record with exact source and target IHX hashes; list order, profile names and shared schema grant no transition. A reviewed pair still has to pass schema, enabled-module and stored-value checks. Validate every matrix and encoder mapping and every key-bearing macro command. `image_keycode_supported` also checks the source: Tap Dance, Leader, dynamic macro controls and Auto Shift controls need physical matrix positions; macro actions cannot invoke Space Cadet. Key Override mode controls accept a macro tap, but explicit macro down/up commands are rejected. Mouse Keys support four cursor directions, five buttons and four wheel directions; extra buttons and acceleration commands remain unavailable. Temporary dynamic recordings, held/queued One Shot state and session mode switches are not durable settings and are not restored. AS_ON/OFF/TOGG and CM_ON/OFF/TOGG are physical-key session controls. A real Combo state change flushes the buffered key and clears all held actions; held keys require release. Combo outputs allow unmodified consumer/media codes KC_AUDIO_MUTE through KC_LAUNCHPAD.

The Python scripts and offline models are not a live v3 backup, export, transfer or restore path. The release catalog does not enable these operations. OEM-only initial installation remains separate. Firmware preparation and OEM recovery require existing image ownership, protected-region and exact-source checks. A filename or USB VID/PID alone does not prove that a factory image belongs to the connected keyboard.

## Desktop implementation sequence

Follow [the agreed plan](PLAN.md) without selecting a new UI foundation in this handoff:

1. Test the Entropy native Rust/egui editor and browser/Wasm path with recorded AK820 replies and a fake transport. Compare the bounded Pipette baseline against the same required features and fixture failures. Separately prove browser permission and a read-only request; assess the native loader separately. Do not reset, enter a loader, or write during this stage. Record the working end-to-end result, maintenance, license, coverage and adaptation cost before choosing a base.
2. Define shared model, protocol, firmware, backup and release/catalog data contracts. Reuse the current catalog/configuration generators and the Python packer/workflows as behavioral references. Add fixtures for exact-image acceptance, rejection, migration, limits, and backup compatibility. Keep catalog generation and image qualification explicit; do not infer capabilities from a release label or a profile name.
3. Adapt the selected native client and shared editor for Windows, Linux x86_64, macOS arm64 and x86_64. Implement exact-image capability display, complete reads, supported editors, help in Russian and English, local backup history, offline firmware/catalog/help, and fail-stop USB behavior. Verify each OS build, USB path, startup, and memory use separately.
4. Add v3 live backup, export, update transfer, restore and OEM rollback only after source ownership, device matching, and the operation sequence are proven. OEM-only initial installation is separate. The beta.6 release does not establish that these operations work on hardware. Keep exact-image checks, confirmation, cancellation before erase, post-write verification and stop conditions.
5. Treat the OS-layout helper as a separate optional stage. Profiles that provide the OS indicator or Mac/PC support require exact-image offline qualification before release. The desktop helper, platform layout detection and end-to-end integration with a physical keyboard remain to be implemented and tested. Pause helper device access during firmware operations.

Requirements and acceptance gates remain in [REQUIREMENTS.md](REQUIREMENTS.md); stage dependencies and stop conditions remain in [PLAN.md](PLAN.md). Current published firmware and verification state are recorded in [firmware status](../../docs/STATUS.md).
