Русский перевод: [Хранение настроек модулей](ru/MODULE-STORAGE.md).

# Module settings storage

Beta.6 has one profile, `main`. Its 17 selectable modules share
NVM schema `0x082003`. This schema stores QMK Settings, eight Tap Dance entries
and eight Key Overrides.

The six keymap layers, encoder table at `0x640`, eight ten-byte Combos at
`0x658`, macro metadata at `0x7f0` and macro buffer at `0x800..0x27ff`
keep their prior layout. The extension addresses below are relative to NVM.
Header addresses and encoding are unchanged.

| Field | Address | Encoding |
| --- | --- | --- |
| QMK Settings | `0x6a8..0x6bf` | 24-byte versioned record |
| Tap Dance | `0x6c0` | Eight ten-byte `<5H` records |
| Key Overrides | `0x740` | Eight ten-byte `<HHHBBBB` records |

Each entry table places rows 0–5 at `base + index*10` and rows 6–7 at
`base + 64 + (index-6)*10`. A row never crosses a 64-byte journal page.
Padding is reserved.

## QMK Settings

Both initial installation images contain a 24-byte `QS` record. The current
image requires version 3, length 17 and capability mask `0xff`. CRC16-CCITT
starts at `0xffff` and covers bytes 0–21. Bytes 22–23 store the checksum.
All two-byte values are little-endian. Offsets below start at `0x6a8`.

| Field | Bytes | Setting | Default | Range |
| --- | --- | --- | --- | --- |
| 1 | 5 | Grave Escape overrides | 0 | Alt 1, Ctrl 2, GUI 4, Shift 8 |
| 2 | 6–7 | Combo term | 40 ms | 0–10,000 ms |
| 7 | 8–9 | Tapping term | 200 ms | 0–10,000 ms |
| 18 | 10–11 | Tap delay | 0 ms | 0–1,000 ms |
| 19 | 12–13 | Caps Lock delay | 80 ms | 0–1,000 ms |
| 4 | 14–15 | Auto Shift timeout | 175 ms | 0–1,000 ms |
| 3 | 16 | Auto Shift flags | 0 | Bits 0–6 |
| AK820 22 | 17 | Caps Word rules | 1 | English 0, Russian 1 |
| 6 | 18–19 | One Shot timeout | 0 | 0–60,000 ms, 0 disables the timeout |
| AK820 23 | 20–21 | Leader timeout | 300 ms in `main` | 1–1000 ms |

`FE 09` lists only standard QSIDs 1, 2, 3, 4, 6, 7, 18 and 19. It returns IDs
greater than the lower bound in request bytes 2–3 and pads the unused reply
with `ff`. Standard Get and Set use `FE 0A` and `FE 0B`. The two AK820 fields
use `FD 0A` and `FD 0B`. Requests for 22 or 23 through `FE` are rejected.
The AK820 settings have no query or reset command.

In a 32-byte Get or Set request, bytes 2–3 carry the little-endian field
number. The Set value starts at byte 4. Reply byte 0 is `00` on success and
`ff` on rejection. A Get result starts at byte 1. A storage fault can suppress
the write acknowledgment. Stop without retry. The offline backup format keeps
keys `22` and `23` in the `qmk_settings` dictionary as record field numbers.

`FE 0C` restores only [standard settings](QMK-SETTINGS.md). A full factory
reset also restores Russian Caps Word rules and the Leader default from the
linked image. Reading and repacking the same image preserves the selected
language. All-zero and all-`ff` records load runtime defaults. Offline backup
validation rejects both blank records. The application rejects malformed and
older nonblank records.

## Entry limits

Tap Dance outputs accept KC_NO or basic and modified basic keycodes below
`0x2000`, with low byte `0x04..0xa4` or `0xe0..0xe7`. Term zero means
200 ms; explicit terms accept 1–32767 ms. Empty Key Override rows are zero.
Other rows require trigger `0x04..0xa4`, replacement KC_NO or a modified
basic keycode with low byte `0x04..0xa4`, a layer mask of 1–63 and options
with at least one of bits 0–2. Option bit 6 is forbidden.

## Packing and backup

For initial OEM installation, `pack.nvm_for_target` converts the intermediate
schema02 layout to schema03 with a fresh v3 record. It retains the six keymap
layers, encoder assignments, Combos and published macros. Low-level `pack`
and `verify_payload` calls must specify `target_build_id=pack.EXTENSION_BUILD_ID`
for this image. Both reject blank, v1 and v2 records even with a valid checksum.

The offline codec can read older records for diagnostics. The current settings
catalog accepts only the exact beta.6 image as source and target. The
`ak820-settings-backup-2` format includes the settings and extension tables.
The Direct RGB palette and other volatile state are excluded. An unsupported
value stops restore before the first write. Downgrading schema03 is forbidden.

Live backup, export, restore and update with settings transfer remain blocked.
See [Status](STATUS.md) for the limits of offline testing.
