Русский перевод: [Обработка ввода](ru/INPUT-TIMING.md).

# Input processing

Auto Shift is off by default. Ordinary keys need no extra hold timer.
Debounce, a pending Combo and dual-role keys can still delay input.
The LED interrupt samples one row per call. After 16 rows it marks a scan
ready. The foreground processes the matrix, lighting and encoder. Multiple
completed scans can share one ready flag. The USB interrupt handles transfers.

## Comparison with 0.7.0-beta.1

In the C52 model, 0.7.0-beta.2 used fewer cycles in 330 of 1,377 cases
and the same number in the other 1,047. None of the 24 Vial reads took more
cycles. All 303 RGB DMA frames matched in scenarios shared by both versions.
The [comparison](../audits/beta0702-20270102/timing.json) does not measure
physical keyboard latency.
