Русский перевод: [Сведения о выпуске](ru/STATUS.md).

# Release information

[0.7.0-beta.2](https://github.com/dvino/ak820/releases/tag/v0.7.0-beta.2)
has one [Main image](profiles/main.md) with all 17 modules. It is for the
wired AK820 with a VS11K28A, PCB Ver:01. V2, Pro and Max are unsupported.

| Resource | Occupied | Available | Free |
| --- | ---: | ---: | ---: |
| Main CODE | 42,704 | 42,708 | 4 |
| Low CODE | 1,875 | 1,888 | 13 |
| Total linked CODE | 44,579 | 44,596 | 17 |
| XRAM | 3,004 | 3,008 | 4 |
| Runtime stack bound | 169 | 176 | 7 |

Sizes are in bytes. The two free CODE ranges are separate. Startup uses
at most 2 bytes of stack. The runtime bound includes 2 at main entry,
107 for foreground calls and 60 for nested timer, lighting and USB
interrupts. See the [stack analysis](RUNTIME-STACK.md) and
[image checks](../audits/beta0702-20270102/README.md).

| Identity | Value |
| --- | --- |
| NVM schema | `0x082004`, QS v4 |
| Linked IHX SHA256 | `e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661` |
| Application CODE SHA256 | `796167e876d67ac3a0f378210977e737548b101b39c905fba023bf669c2de91b` |
| Permanent image with initial settings, 51,136 bytes | `48771df54503b3611dbea396d5b702b1c03b8a121dab3d8f0d65eae741906759` |

The ZIP has a separate checksum in `SHA256SUMS`. It contains the linked
program and metadata. The update tool prepares the permanent image using
the verified routine from the connected keyboard. No OEM ROM is distributed.

Validation covers the host tools and the linked 8051 code in a CPU model.
The expanded action sets are checked on that linked code. Portable C tests
cover only the behavior implemented by their C fixtures. This beta has
no physical keyboard validation. The maintainer tested
[0.6.0](https://github.com/dvino/ak820/releases/tag/v0.6.0) on hardware
with AK Configurator.

[Installation](INSTALL.md) resets settings, including when updating from
beta.1. See [configuration](CONFIGURATION.md) to set up the keyboard again.
