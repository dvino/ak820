Русский перевод: [Состояние проекта](ru/STATUS.md).

# Project status

## Beta.6

The release configuration is [main](profiles/main.md). It combines all
[17 modules](MODULE-MATRIX.md) in one image for the wired AK820 with a
VS11K28A controller. Use the checksums for the exact download. Packages from
[a branch build](INSTALL.md#branch-builds-in-github-actions) can differ from
the [tagged release](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.6).
See the [installation guide](INSTALL.md).

| Local build | Measurement |
| --- | --- |
| Compiler | SDCC 4.6.0 build 16555 |
| Application IHX | 97,048 bytes |
| Occupied CODE | 40,454 bytes |
| Trailing CODE, low / main | 6 / 40 bytes |
| Ordinary XRAM | 2,937 / 3,008 bytes, plus 64 reserved |
| Stack | 104 foreground + 2 entry + 60 interrupts = 166 / 170 bytes |
| Settings | Schema `0x082003`, record version 3 |

Application IHX SHA256
`6b21159c2c3fc88475eea40bc872bb8d1a8be7d94a9d5a1d6d3aef48eb7fc64a`.
This digest identifies the linked application. Use the separate checksums
supplied with the downloaded archives to verify those files.

The exact-image runtime check covers startup, the foreground path and all
orders of the three enabled interrupt sources (USB, timer and LED).
The combined stack margin is four bytes. The startup path before main
requires two bytes. The [compression report](https://github.com/dvino/ak820/blob/main/docs/MAXIMUM-FUNCTIONALITY-STATUS.md)
compares both builds and describes the memory and input changes.
[Input measurements](https://github.com/dvino/ak820/blob/main/docs/INPUT-TIMING.md)
cover the key path, encoder, lighting and busy USB endpoints in the C52 model.

The [local configuration report](https://github.com/dvino/ak820/blob/main/audits/beta6-density-20261226/configuration-report.json)
records 36 passing base suites and 56 passing profile suites. The base
suites ran 445 unit tests without skips. The profile checks include remapping,
both encoder directions and nested actions. The report identifies the working
tree based on `f6265019` before packaging and independent approval. Each CI
package records its own source commit and image identity.

## Classic Vial

The [settings check](https://github.com/dvino/ak820/blob/v0.6.0-beta.6/audits/beta6-density-20261226/gui-classic.json)
used the Vial 0.7.5 editor and protocol methods. The eight standard fields
were checked at their numeric limits and with each checkbox toggled.
The C52 model matched all 251 replies, the live settings and the settings
page after each exchange. The values matched after reinitialization. Layout
import coverage is limited to settings. A separate definition test decoded
83 keys and both encoder directions from the model's replies.
See [compatibility and limits](QMK-SETTINGS.md).

## Limits

The branch catalog is read-only even when it lists `main` as installable.
The release catalog authorizes only the specified `main` image. The app still
requires fresh confirmation. The catalog does not authorize settings writes.

Version 3 settings backup, export, restore and update with settings transfer
remain blocked. Earlier images cannot supply settings. Keep the personal OEM
recovery session. See [settings backup](SETTINGS-BACKUP.md).

These checks did not install the beta.6 image on a keyboard. Host models and
C52 simulations do not verify electrical timing, USB enumeration on a host,
the physical encoder, the LEDs or durable storage after a real power loss.
The [recorded alpha.3 device check](https://github.com/dvino/ak820/blob/main/audits/rc6/alpha3-release-20261024/device-result.json)
applies only to its own image.

## Earlier release

[Beta.5](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.5) was
published from `dfd0770f9ef64bf5c7ab6d40e9f9e7b4354cd2cd`.
[Run 41351933676](https://github.com/dvino/ak820/actions/runs/41351933676)
covers its ten profiles. Use that tag's instructions for its packages.
