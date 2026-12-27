Русский перевод: [Обработка ввода](ru/INPUT-TIMING.md).

# Input processing

Auto Shift is off by default. Ordinary keys need no extra hold timer.
Debounce, a pending Combo and dual-role keys can still delay input.
The LED interrupt samples one row per call. After 16 rows it marks a scan
ready. The foreground processes the matrix, lighting and encoder. Multiple
completed scans can share one ready flag. The USB interrupt handles transfers.

The table shows C52 machine cycles, 12 simulator clocks each. The model
supplies time, pins and USB completions without asynchronous interrupts.
These values do not predict physical latency.

| Path | Beta.6 | Beta.7 |
| --- | ---: | ---: |
| A press to EP1 | 10 784 | 8 826 |
| A release to EP1 | 8 332 | 7 525 |
| Encoder CW / CCW to EP1 | 9 796 / 9 806 | 8 928 / 8 934 |
| Idle loop | 1 013 | 813 |
| Retry on EP1 | 962 | 960 |
| Full backlog on EP1 | 819 277 | 819 126 |

A second change behind an occupied slot can wait for 250 polls, each with a
nominal 40 µs delay. Only the latest state of each format survives a longer
stall. A complete tap can disappear. Mouse movement does not accumulate.
The [stream test](../audits/beta7-classic-20261227/stream.json) covers 4,756 changes. All 2,161 deferred
changes reached the modeled FIFO when the slot became free before the next
change. Separate stall cases check the final keyboard, NKRO and mouse releases.

[Full comparison](../audits/beta7-classic-20261227/latency.tsv) · [Beta.6](../audits/beta7-classic-20261227/latency-beta6.json) · [Beta.7](../audits/beta7-classic-20261227/latency-beta7.json)

```sh
cd audits/beta7-classic-20261227
python3 compare.py latency-beta6.json latency-beta7.json
```
