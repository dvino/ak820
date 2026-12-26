Русский перевод: [Состояние проекта](ru/STATUS.md).

# Project status

## Beta.6 candidate

The release configuration is [main](profiles/main.md). It combines all
[17 modules](MODULE-MATRIX.md) in one image for the wired AK820 with a
VS11K28A controller. A successful Actions run produces candidate packages
for Windows and Linux x86_64. The [installation guide](INSTALL.md) describes
where to find them and how to verify their checksums.

| Local build | Measurement |
| --- | --- |
| Compiler | SDCC 4.6.0 build 16555 |
| Application IHX | 96,942 bytes |
| Occupied CODE | 40,419 bytes |
| Trailing CODE, low / main | 6 / 75 bytes |
| Ordinary XRAM | 2,926 / 3,008 bytes, plus 64 reserved |
| Stack | 100 foreground + 2 entry + 60 interrupts = 162 / 171 bytes |
| Settings | Schema `0x082003`, record version 3 |

Application IHX SHA256
`ee78b0a7cc173d2d85231ea64975a5c0830dd36b6fc5bd0d33a0af30936fcda9`.
This digest identifies the linked application. Use the separate checksums
supplied with the downloaded archives to verify those files.

The exact-image runtime check covers startup, the foreground path and all
orders of the three enabled interrupt sources (USB, timer and LED).
The combined stack margin is nine bytes. The startup path before main
requires two bytes. The [compression report](https://github.com/dvino/ak820/blob/main/docs/MAXIMUM-FUNCTIONALITY-STATUS.md)
compares both builds and describes the memory and input changes.

The [local configuration report](https://github.com/dvino/ak820/blob/main/audits/beta6-density-20261226/configuration-report.json)
records 36 passing base suites and 54 passing profile suites. The base
suites ran 442 unit tests without skips. The profile checks include remapping,
both encoder directions and nested actions. The report identifies the working
tree based on `61fc8c5a` before packaging and independent approval. Each CI
package records its own source commit and image identity.

## Limits

Version 3 settings backup, export, restore and update with transfer are
blocked. Only the exact current image is eligible for the offline settings
plan. Settings from older versions are unsupported. Keep the personal OEM
recovery session. See [settings backup](SETTINGS-BACKUP.md).

No beta.6 image has been installed as part of this work. Host models and
C52 simulations do not verify electrical timing, USB enumeration on a host,
the physical encoder, the LEDs or durable storage after a real power loss.
The [recorded alpha.3 device check](https://github.com/dvino/ak820/blob/main/audits/rc6/alpha3-release-20261024/device-result.json)
applies only to its own image.

## Published release

[Beta.5](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.5) was
published from `dfd0770f9ef64bf5c7ab6d40e9f9e7b4354cd2cd`.
[Run 41351933676](https://github.com/dvino/ak820/actions/runs/41351933676)
covers its ten profiles. Use that tag's instructions for its packages.
