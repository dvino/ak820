Русский перевод: [Состояние проекта](ru/STATUS.md).

# Project status

The local beta.7 candidate uses one [main](profiles/main.md) image with all 17 modules for the wired
VS11K28A board. The local SDCC 4.6.0 build 16555 produced a 105,880-byte IHX.
Its SHA256 identifies the application. Check the downloaded archives against
their own checksums.

`f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786`

The linked image uses 44,216 CODE bytes and 3,007 of
3,008 XRAM bytes. The stack bound is 167 of 176 bytes.
The foreground uses at most 105 bytes, entry to main adds 2 and the three
enabled interrupt sources add up to 60 in any order. Startup before main
requires 2 bytes. The LED, timer and USB handlers are included.

Input measurements cover the C52 model. [Vial settings](QMK-SETTINGS.md)
describe the standard and board-specific fields. Schema `0x082004` uses record
version 4. [Settings transfer](SETTINGS-BACKUP.md) between images is blocked.

The build report
records 36 base suites and 74 profile suites. The C52 model passed 81 input
cases, 18 storage cases, 49 Mouse Keys cases, 17 Alt Repeat cases and 15
Key Override cases. Host models covered 20,352 simulated power cuts during
storage updates and 25,088 during macro uploads.

The source tree for this build contains the reports in
`audits/beta7-classic-20261227`. Match `identity.ihx_sha256` in
`configuration-report.json` against the hash above. After publication,
use the source at tag `v0.6.0-beta.7`. The installer omits these reports.

No beta.7 image was installed in these checks. USB enumeration, physical
latency, actual switches and encoder, LEDs and storage after a real power
loss remain unverified. The earlier alpha.3 device check applies only to
that image.
