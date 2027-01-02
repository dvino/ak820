Русский перевод: [Проверки](ru/TESTING.md).

# Testing

Offline source, host and CPU checks do not prove physical keyboard behavior.
`main` is the release profile and includes all 17 selectable modules;
development compositions do not qualify it. See [Status](STATUS.md) for the
current image and evidence.

## Offline checks

Run the repository checks from its root:

```sh
python3 tools/test_keyboard.py
python3 -B -m unittest discover -s tools -p 'test_*.py' -v
python3 -B -m unittest discover -s ci -p 'test_beta41_catalog.py' -v
python3 -B -m unittest discover -s qmk-8051-ak820/tests/ak820_compiler -p 'test_*.py' -v
python3 -B -m unittest discover -s qmk-8051-ak820/tests/ak820_parameter_spills -p 'test_*.py' -v
python3 -B -m unittest discover -s qmk-8051-ak820/tests/ak820_inventory -p 'test_*.py' -v
python3 tools/ci_checks.py
python3 tools/check_docs.py
```

For `main`, follow [Build](BUILD.md). Exact-image qualification checks memory
placement, startup and foreground stack paths, and every enabled interrupt
before running full firmware regressions. Host/CPU tests cannot replace this
gate. Target-specific assembly in `qmk-8051-ak820/util/main_8051/*.inc` and
the replay tools are part of the linked 8051 firmware; portable C tests cover
only behavior implemented by their fixtures.

The linked Auto Shift test for Main requires `--require-combo-shift`.
It checks that a failed Combo replays the first key without Shift and
that an eligible held output of a successful Combo acquires Shift.
The test checks the report after the first release as well as the full
sequence of HID reports. Other development profiles may use either
behavior for successful outputs.

Automatic regressions do not need key presses, encoder movement, reconnect or
manual Vial unlock, and do not write to the keyboard. Live protocol checks are
separate and read-only by default. Settings writes require explicit runner
options and authorization. On timeout, storage fault or failed readback, stop;
do not blindly retry, reset or restore settings. A matching schema or profile
name alone does not establish compatibility with another image.

The host `tapping-continuations` diagnostic is also available directly:

```sh
python3 qmk-8051-ak820/tests/ak820_tapping/continuations.py
```

It uses production C paths with host adapters for selected nested macro,
Repeat, Combo, Tap Dance and Auto Shift continuations. It omits other modules;
its depth measurements do not model SDCC storage or establish firmware stack
capacity.

## Historical client models

The dated checks under `audits/beta0701-20270101/` model Vial GUI settings and
protocol behavior against a C52 CPU model and linked firmware. Their reports
identify the client, image and test inputs. They do not prove physical USB
behavior or persistence after power loss. Other historical experiment reports
are described in [Optimization research](OPTIMIZATION-RESEARCH.md); they do
not qualify the current release image.

## Device and physical checks

The live runner reads supported matrix and encoder assignments, macro slots,
RGB settings and getters. Read-only results do not prove physical switches,
scan timing, encoder signals, macro playback, lighting appearance or durable
storage. It requires an approved bundle, approval and permanent session for the
same exact image. Example:

```sh
python3 tools/ak820_device_tests.py --run \
  --release-dir /path/to/extracted-approved-main-bundle \
  --approval /path/to/exact-approved-release.json \
  --session /path/to/permanent-session-for-the-same-image \
  --output host/runs/read-only-1
```

Physical acceptance is separate from CI. Flashing or any USB write requires
explicit authorization. Record the image hash, device variant, steps and
results, including both encoder directions and settings after restart and
power removal.

## CI

[CI and releases](CI.md) describes the workflow and publication gates. CI runs
offline regressions and assembles release firmware and catalog artifacts; it
does not operate a keyboard.
