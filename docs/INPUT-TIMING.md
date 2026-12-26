Русский перевод: [Обработка ввода](ru/INPUT-TIMING.md).

# Input processing

On a fresh beta.6 setup or after reset, Auto Shift is off. An ordinary A
press can go to USB as soon as debounce accepts it. The global debounce
interval is 5 ms after the last matrix change. Combo keys, tap or hold
actions and an enabled Auto Shift can wait longer. See
[Auto Shift](COMPACT_AUTOSHIFT.md) and [QMK Settings](QMK-SETTINGS.md).

## What the model measures

The tables compare the two `main` images in C52 machine cycles. A cycle is
12 simulator clocks. The model supplies time, input pins and USB completions.
It does not inject asynchronous interrupts or reproduce VS11K28A timing.
These samples cannot predict milliseconds on a physical keyboard.

The LED interrupt samples one row per call. Row 16 marks a scan ready.
The timer supplies the time base and the USB interrupt handles transfers.
The main loop takes the matrix snapshot, debounces keys, processes actions
and polls the encoder after the lighting task. A ready flag can combine
multiple scans if the foreground falls behind.

| Foreground path | Beta.5 | Beta.6 |
| --- | ---: | ---: |
| Idle loop, same tick | 2,330 | 1,083 |
| New tick | 3,773 | 2,347 |
| New scan, same keys | 4,766 | 2,904 |
| A down to EP1 | 15,901 | 11,101 |
| A up to EP1 | 9,131 | 8,622 |
| Encoder A / B to EP1 | 16,560 / 16,538 | 10,191 / 10,201 |
| Volume up / down to EP2 | 14,654 / 14,632 | 8,806 / 8,816 |
| Volume up / down, full loop with EP2 busy | 837,677 / 837,692 | 14,757 / 14,775 |

One loop sample covers `protocol_task` and `housekeeping_task` with the
simulator call overhead. The key measurements start at the pass that
accepts A (row 1, column 3, zero based). EP1 is still free at 4 ms and
receives the expected report at 5 ms. The endpoint measurement stops at
the control register write that makes the report available. Host receipt
is outside the measurement.

Beta.5 runs with `AS_OFF`. Beta.6 uses its default. Repeating the beta.6
measurements after `AS_OFF` gave the same results. The encoder samples start
at the second of two simulated transitions. The first direction in each pair
is clockwise. The A/B test supplies a completion between press and release.
The volume test uses the compiled assignments and keeps EP2 busy after
the press until the loop finishes.

## Busy USB endpoints

| EP1 backlog | Beta.5 | Beta.6 |
| --- | ---: | ---: |
| A up while A down is still in the FIFO | 819,716 | 2,183 |
| Post task, EP1 still busy | 304 | 255 |
| Post task after EP1 becomes free | 1,212 | 981 |
| B down with A down and up outstanding | 819,775 | 819,281 |

The first change behind a busy FIFO can wait in memory. The loop retries
once per endpoint. On EP2, pending NKRO, system and consumer states take
priority over mouse reports. Mouse buttons keep their latest state.
Relative movement does not accumulate.

With a full queue, another change can still wait up to 250 polls with a
nominal delay of 40 µs each. The last row holds off all host reads.
After timeout, only the latest state of each format survives. Rapid taps
can merge. The transport tests vary the completion point across all polls.

The [stream test](../audits/beta6-density-20261226/stream.json) covers 4,756 changes across six runs.
Each run exercises all 256 modifier combinations, with up to six ordinary
keys held in keyboard reports and 28 in NKRO. The test also covers boot
protocol with NKRO configured. All 2,161 deferred changes in these runs
reached the simulated FIFO in order. The test frees the FIFO before a
second change needs the pending slot.

Three separate overload cases withhold all completions. A tap entirely
inside the stall disappears. After reads resume, the keyboard, NKRO and
mouse cases all reach the released state. The mouse case also checks the
order of system and consumer releases.

## Interrupts and lighting

| Direct call with interrupts disabled | Beta.5 | Beta.6 |
| --- | ---: | ---: |
| Keyboard, 8 bytes | 707 | 427 |
| NKRO, 32 bytes | 2,603 | 1,267 |
| Mouse, 6 bytes | — | 357 |
| System, 3 bytes | 312 | 252 |
| Consumer, 3 bytes | 312 | 252 |
| Raw HID, 32 bytes | 2,073 | 955 |

The interval starts after the direct `ak820_usb_send` call clears EA and
ends when it restores EA. It excludes any outer critical section, including
the beta.5 retry wrapper. The beta.5 NKRO sample exercises only the transport
entry. The beta.5 `main` layout has no NKRO module or mouse report. These
figures do not bound interrupt latency for the whole program.

| Frame total / longest pass | Beta.5 | Beta.6 |
| --- | ---: | ---: |
| Solid Color | 65,404 / 10,312 | 28,915 / 4,153 |
| Breathing | 64,796 / 10,370 | 28,900 / 4,292 |
| Cycle All | 66,552 / 10,424 | 29,014 / 4,162 |
| Cycle Left Right | 69,963 / 10,721 | 45,369 / 5,757 |
| VialRGB Direct | 57,450 / 9,536 | 36,464 / 4,924 |
| Solid Reactive Simple | 77,294 / 11,472 | 56,255 / 7,943 |

Each mode runs for 11 passes covering 82 LEDs in groups of up to eight.
The table gives the sum for that frame and the longest pass observed.
The first three modes reuse one color per group.

| Sum for 16 rows / longest row | Beta.5 | Beta.6 |
| --- | ---: | ---: |
| Scan only | 2,897 / 191 | 2,897 / 191 |
| Scan with Direct publication | 9,130 / 630 | 8,464 / 584 |

The last table counts only the LED handler body. The second sample starts
with a converted Direct frame and checks every DMA slot. Interrupt entry,
the loader wrapper and hardware transfer time are outside the sample.

## Reproduce the comparison

The [beta.5](../audits/beta6-density-20261226/latency-beta5.json) and [beta.6](../audits/beta6-density-20261226/latency-beta6.json)
records include hashes for each image, map, test helper, simulator and
[measurement script](../audits/beta6-density-20261226/latency.py). Use that script for both builds.
Set `QMK` to the matching source tree's `qmk-8051-ak820` directory, `BUILD`
to its linked build directory, `S51` to the pinned simulator and `OUT` to
a new directory for each run.

```sh
python3 audits/beta6-density-20261226/latency.py --qmk "$QMK" \
  --build "$BUILD" --s51 "$S51" --output "$OUT"
```

For the [stream test](../audits/beta6-density-20261226/stream.py), use the same beta.6 arguments and
a different output directory. It calls the key registration and release
functions directly and bypasses the matrix.
