Русский перевод: [Результаты сжатия](ru/MAXIMUM-FUNCTIONALITY-STATUS.md).

# Compression results

## Current image, 0.7.0-beta.2

The `main` image enables all 17 modules. Its IHX SHA256 is
`e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661`.
CODE is 44,579 bytes, with 1,875 of 1,888 bytes in low CODE and 42,704 of
42,708 bytes in main CODE. XRAM is 3,004 of 3,008 bytes. Stack use is 2 bytes
at startup and 169 of 176 bytes at runtime, with 2 main, 107 foreground
and 60 IRQ bytes.

These are exact-image static resource measurements. They do not establish
physical behavior or publication.

## Historical comparison

The table below preserves measurements for the 0.6.0 and 0.7.0-beta.1 images.
They are not beta.2 measurements.

Both `main` builds use SDCC 4.6.0 build 16555 and all 17 modules.
The 16 saved Vial macros share 4 KiB. Installation resets settings.

| Bytes | 0.6.0 | 0.7.0-beta.1 |
| --- | ---: | ---: |
| CODE | 44 216 | 44 552 |
| Free at end of low / main CODE | 6 / 374 | 27 / 17 |
| XRAM | 3 007 | 2 943 |
| Static internal RAM | 80 | 80 |
| Stack bound / capacity | 167 / 176 | 170 / 176 |
| Macros | 4 096 | 4 096 |

Temporaries with disjoint lifetimes share 29 bytes instead of using 456. Alignment costs eight bytes. Separate storage would require 3,362 XRAM bytes. The two temporary macro slots now hold up to 255 taps in total.

[Allocation report](../audits/beta0701-20270101/allocation.json) · [Memory limits](RESOURCE-BUDGET.md) · [Input measurements](INPUT-TIMING.md)
