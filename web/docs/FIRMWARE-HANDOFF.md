Русский перевод: [Интерфейс прошивки](ru/FIRMWARE-HANDOFF.md).

# Firmware interface for AK Configurator

[AK Configurator](https://github.com/dvino/ak-configurator) is a separate
project. This document describes the wired AK820 Ver:01 with the VS11K28A.
Main 0.7.0-beta.2 includes all 17 modules, schema `0x082004` and QS v4.
The IHX SHA256 is
`e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661`.

## Image and installation

The [development catalogs](../../docs/DEVELOPMENT-CATALOG.md) describe
the build. They grant no installation or settings permissions. The release
has five files, `firmware-bundle.zip`, `firmware-matrix.json`,
`capability-catalog.json`, `release-catalog.json` and `SHA256SUMS`.
There is no standalone installer.

Verify the files and match `main`, the IHX hash and the packed CODE hash
against `flashing_authorized_images`. Check `release_approved` and
`flashing_authorized` in the release descriptor, capability catalog and
selected image. A branch build can list `main` in `installable_profiles`
without release approval. The [linked CODE fingerprint](CAPABILITY-CATALOG.md)
covers only the two linked windows. Guide paths in `guide.en` and `guide.ru`
are relative to `web/`.

First installation and updates reset settings. No saved OEM backup is
required for either operation. The voluntary OEM copy is for recovery.
A separate settings report helps recreate the layout by hand.
The offline `ak820-settings-backup-2` codec requires matching image identity,
including the definition, schema and capabilities. A shared profile or
schema cannot establish compatibility across images.

For beta.2, the Python tools block live export and restore of settings
backups, including the Direct RAM sidecar. The separate `settings-report`
command writes a readable `ak820-settings-report-1` file for manual use.
It cannot be imported. See [installation](../../docs/INSTALL.md), [manual commands](../../docs/MANUAL.md)
and [backups](../../docs/SETTINGS-BACKUP.md).

Identify the connected keyboard and verify its current state before
asking for confirmation. A VID/PID pair or filename alone cannot identify
the device and image. Stop on disconnect, timeout, storage fault or
readback mismatch. Never retry a write or restore automatically.

## Actions and saved settings

Each of the six layers has 83 key positions and two encoder directions.
Use `image_keycode_supported` for the exact image and input context.
The generic `supported_keycodes` list omits some image-specific actions.
Check macro Tap, Down and Up separately. A Space Cadet `EXT_TAP` sends
Shift+9, Shift+0 or Enter. Key Override mode controls accept macro Tap
only. A Combo mode change clears held actions. Release held keys before
resuming input. See [configuration](../../docs/CONFIGURATION.md).

A key, either encoder direction, a Combo or Tap Dance output or a Vial
`EXT_TAP` can start [Leader](../../docs/COMPACT-LEADER.md). Select the
macro with a basic physical key. F1–F16 select M0–M15, digits 1–9 on the
number row or keypad select M0–M8, either zero selects M9 and A–F select
M10–M15. The default timeout is 300 ms. The two temporary Dynamic Macro
slots share 255 taps. Recordings, pending One Shot actions and session
switches such as the Escape/Caps Lock swap are lost on restart.

Offsets are relative to [NVM](../../docs/MODULE-STORAGE.md).

| Data | Offset | Limits |
| --- | --- | --- |
| [Combo](../../docs/COMBOS.md) | `0x658` | Eight 10-byte rows. Two to four distinct inputs in `0x04–0xc2` or `0xcd–0xdf`. Zero marks an empty field. QSID 2 sets the shared term. |
| [Tap Dance](../../docs/COMPACT-TAP-DANCE.md) | `0x6c4` | Eight 10-byte rows. Each has a term, initially 200 ms. Output codes match Combo. |
| [Key Overrides](../../docs/COMPACT-KEY-OVERRIDES.md) | `0x718` | Eight 10-byte rows. Trigger zero or the Combo input ranges. A 16-bit layer mask. Option bit `0x40` must be clear even in disabled rows. |
| [QMK Settings](../../docs/QMK-SETTINGS.md) | `0x780` | 52 bytes including CRC. Standard QSID 1–7 and 9–27. QSID 21 stores ten Magic options. |
| Alt Repeat | `0x7c0` | Eight 6-byte rows. Two keycodes, modifiers and options. The upper four option bits must be clear. |

For each Alt Repeat key, accept zero or a code below `0x5000` with low byte
`0x04–0xa4`. For low bytes `0xa5–0xc2` or `0xcd–0xdf`, require a code
below `0x2000` with high byte other than `0x10`. Validate reserved bytes
and CRC. Check the reply, getter and readback including adjacent bytes
after a settings write.

Use `FE 09` to query standard fields, `FE 0A` and `FE 0B` to read and write.
Standard reset `FE 0C` preserves private `FD` selectors 22–25 for Caps Word
language, Leader timeout, default layer and One Shot enable. Public
selectors with the same numbers are separate.

## Temporary lighting and language

The keyboard can highlight active layers without an application.
For PC control, negotiate [Direct v1](../../docs/DIRECT.md) with `08 45`.
To request the effective layer mask, send `08 47` with byte 11 set to
`01`. Accept bits 0–5 of reply byte 11 only if bit 7 is set and bit 6
is clear. The ordinary status reply and the busy reply during unlock do
not confirm this capability.

A snapshot reads 82 HSV8 entries in Vial LED order. Send a frame in
consecutive chunks of up to eight LEDs with V limited to 160. Commit once
against the snapshot generation. The generation advances on commit.
Conversion and publication at a scan boundary can finish later.
An incomplete upload expires after 1,000 ms of inactivity. Suspend and
USB keyboard reset cancel pending work. Frame updates use RAM and do not
select Direct or enable RGB.

[FD 02 v2](OS-INDICATOR-PROTOCOL.md) controls the OS light and Caps Word
language independently. English and Russian apply from the next key,
even mid-word. Synchronization does not activate Caps Word. Release the
language choice for an unknown layout. Without a refresh for three seconds
the keyboard resumes its local choice. The saved setting stays unchanged.

[Verification results](../../docs/STATUS.md) cover the linked image and
offline models. Physical USB, LED and storage behavior remains untested.
