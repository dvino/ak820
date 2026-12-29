Русский перевод: [Сведения о выпуске](ru/STATUS.md).

# Release information

[AK820 0.6.0](https://github.com/dvino/ak820/releases/tag/v0.6.0) is the first stable release for the wired VS11K28A board. The maintainer tested the firmware together with AK Configurator on the keyboard.

The single [main profile](profiles/main.md) includes all 17 modules. The firmware and its settings format are identical to beta.7. Existing beta.7 installations do not need to be flashed again.

| Item | Value |
| --- | --- |
| Firmware source | [d75403b](https://github.com/dvino/ak820/commit/d75403b13830e0f1ebcf192796b8735d31d31c98) |
| NVM schema | `0x082004`, QS v4 |
| CODE | 44,216 bytes |
| XRAM | 3,007 / 3,008 bytes |
| Stack bound | 167 / 176 bytes |
| IHX SHA-256 | `f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786` |

AK820 V2, Pro and Max are not supported. Updates from earlier firmware reset settings. See [installation](INSTALL.md) and [configuration](CONFIGURATION.md).

The build and validation reports from the original beta.7 source are retained in Git.
