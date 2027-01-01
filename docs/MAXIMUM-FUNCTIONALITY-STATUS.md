Русский перевод: [Результаты сжатия](ru/MAXIMUM-FUNCTIONALITY-STATUS.md).

# Compression results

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
