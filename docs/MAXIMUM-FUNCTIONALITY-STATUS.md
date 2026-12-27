Русский перевод: [Результаты сжатия](ru/MAXIMUM-FUNCTIONALITY-STATUS.md).

# Compression results

Both `main` builds use SDCC 4.6.0 build 16555 and all 17 modules.
The larger program leaves 4 KiB for 16 macros. No earlier settings are imported.

| Bytes | Beta.6 | Beta.7 |
| --- | ---: | ---: |
| CODE | 40 454 | 44 216 |
| Free at end of low / main CODE | 6 / 40 | 6 / 374 |
| XRAM | 2 937 | 3 007 |
| Static internal RAM | 86 | 80 |
| Stack bound / capacity | 166 / 170 | 167 / 176 |
| Macros | 8 192 | 4 096 |

The encoder sampler separates both signals from a single port read. Mouse Keys
share one press and release routine and count owners for each action. Tap Dance
and Key Overrides use the same position decoder as physical input. The USB
task checks for a ready packet before entering its critical section.
See [memory limits](RESOURCE-BUDGET.md) and [input measurements](INPUT-TIMING.md).

The 8051 lookup for built-in Alt Repeat pairs saved a further 163 CODE
bytes and 5 XRAM bytes. Resetting the eight lighting settings bytes in two
four-byte writes on the same page freed 8 XRAM bytes. The Tap-Hold queue
now holds 16 events instead of 8.
