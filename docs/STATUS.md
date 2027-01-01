Русский перевод: [Сведения о выпуске](ru/STATUS.md).

# Release information

[Version 0.7.0-beta.1](https://github.com/dvino/ak820/releases/tag/v0.7.0-beta.1) for the wired AK820 with VS11K28A includes all 17 modules in one [main profile](profiles/main.md). V2, Pro and Max are unsupported.

| Item | Value |
| --- | --- |
| NVM schema | `0x082004`, QS v4 |
| CODE | 44,552 bytes |
| Main and low CODE free | 17 and 27 bytes |
| XRAM | 2,943 / 3,008 bytes |
| Stack bound | 170 / 176 bytes |
| IHX SHA-256 | `812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b` |

Startup needs at most 2 bytes of stack. The runtime bound includes 2 bytes at main entry, 108 bytes for foreground calls and 60 for nested timer, lighting and USB interrupts.

Checks cover the host and the 8051 model. This beta has no physical keyboard validation. The maintainer tested the previous [stable release 0.6.0](https://github.com/dvino/ak820/releases/tag/v0.6.0) on the keyboard with AK Configurator.

Installation resets settings. See [installation](INSTALL.md) and [configuration](CONFIGURATION.md).
