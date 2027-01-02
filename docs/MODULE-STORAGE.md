Русский перевод: [Хранение настроек модулей](ru/MODULE-STORAGE.md).

# Module settings storage

The 0.7.0-beta.2 source defines one `main` profile with all 17 modules. Its target
NVM schema is `0x082004`. NVM occupies `[0xd700, 0xef00)`, or 6 KiB. Journal
pages begin at `0xef00` and `0xef40`. Addresses in the tables below are
offsets from the start of NVM.

| Data | Offset | Format or contents |
| --- | ---: | --- |
| Saved default layer | `0x003` | One of the six layer masks: 1, 2, 4, 8, 16 or 32 |
| One Shot enable | `0x005`, bit 2 | Saved enable flag; other bits are preserved |
| Schema identity | `0x025..0x027` | Little-endian `0x082004`, bytes `04 20 08` |
| Keymap | `0x040` | Six layers of key assignments |
| Encoder map | `0x640` | Both directions for each of six layers |
| Combo | `0x658` | Eight ten-byte v2 entries, `<5H` |
| Tap Dance | `0x6c4` | Eight ten-byte entries, `<5H` |
| Key Overrides | `0x718` | Eight ten-byte entries, `<HHHBBBB` |
| QMK Settings | `0x780` | 52-byte QS v4 record, including two CRC bytes |
| Alt Repeat | `0x7c0` | Eight six-byte entries, `<HHBB` |
| Macro metadata | `0x7f0` | State and published stream length |
| Vial macros | `0x800..0x17ff` | 4,096-byte buffer for 16 macros |

For all eight rows of Combo, Tap Dance and Key Override, the offset from the start of NVM is `base + index * 10`, with indices 0 through 7. The six-layer map includes encoder assignments. The separate encoder offset identifies its table.

## QMK Settings and private selectors

The QS record is 52 bytes. Its marker begins `51 53 04 2d ff`. Fields use
little-endian encoding where applicable. CRC16-CCITT starts at `0xffff`,
covers bytes 0–49 and is stored little-endian in bytes 50–51. The 0.7.0-beta.2
target requires this v4 record; blank, erased, older or malformed records are
not treated as valid saved settings.

Classic Vial exposes 26 standard selectors through the `FE` command prefix.
The four private AK820 selectors use `FD`:

| Selector | Setting | Storage |
| ---: | --- | --- |
| 22 | Caps Word language | QS v4 record |
| 23 | Leader timeout | QS v4 record |
| 24 | Saved default layer | NVM header byte `0x03` |
| 25 | One Shot enabled | Bit 2 of NVM header byte `0x05` |

The private selector numbers do not replace the public QMK selectors 22 and
23. A `FE` request for those public numbers reads or writes the standard
Tap-Hold settings. The private fields are not shown by classic Vial and are
not carried in its layout files.

For `FD 0A` and `FD 0B`, the selector is a little-endian 16-bit value in
request bytes 2–3. IDs 24 and 25 are sent as `18 00` and `19 00`; the value is
one byte. GET works while Vial is locked. SET requires unlock. A valid GET
returns status `00` and the value at byte 1; a valid SET returns status `00`.
Invalid IDs, values or lock state return `ff` when a response is available.
A storage failure does not produce a successful write acknowledgment. Stop
after a failure; do not retry automatically.

Selector 24 reads the saved default layer. If a temporary `DF` changed the
active layer, setting the same saved value selects it in RAM without writing a
page. Selector 25 accepts only 0 or 1. Its update preserves neighboring bits
in byte 5 and bytes 4 and 6. The standard `FE 0C` reset affects public QMK
settings and preserves all four private fields. VIA keymap reset `06` restores
the saved layer mask to 1, clears active layers and enables One Shot after a
successful write.

The settings snapshot represents selectors 22 and 23 in its QMK settings
record and selectors 24 and 25 as `extensions.qmk_settings.ak820_24` and
`ak820_25`. The implementation reference is
`tools/installer/settings_backup.py` and
`qmk-8051-ak820/util/ak820_extension_settings.py`.

## Entry limits

Combo v2 has eight entries with two to four distinct keys. Inputs include
ordinary, system, media and Mouse Keys keycodes.
Tap Dance and Key Override each have eight ten-byte entries. Tap Dance outputs
and Key Override triggers and replacements are limited to the supported
keycodes described in [Combos](COMBOS.md) and [Key Overrides](COMPACT-KEY-OVERRIDES.md).
An invalid or incomplete entry remains inactive. Refer to those guides for
the user-facing input, output and timing limits.

## Initial settings

The [manual flash command](MANUAL.md) and AK Configurator start with
the defaults of the target image. This applies to first installation
and to updates, including a reinstall of beta.2. The two built-in layers
and their encoder directions come from the linked keymap and encoder
tables. The other four layers start transparent. The 6 KiB area includes
a new QS v4 record. Previous assignments, macros and lighting settings
are not imported. The Direct palette lives in RAM.

The old conversion routines in the packing tests exercise historical
fixtures. They are separate from `factory_nvm`, which creates the defaults
for installation. Do not copy NVM from another image. A report saved
before updating is for [manual setup](SETTINGS-BACKUP.md).

An OEM copy is optional. It is needed only for restoring the original
firmware. Stop on a storage error without retrying, resetting or
restoring automatically.
