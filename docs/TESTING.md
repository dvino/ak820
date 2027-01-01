Русский перевод: [Проверки](ru/TESTING.md).

# Testing

Offline checks cover source tools and exact linked images. They do not prove
physical keyboard behavior. `main` is the only release profile and includes
all 17 selectable modules. Development compositions and their results do not
qualify a release image. See [Status](STATUS.md) for recorded evidence.

## Offline regression suite

From the repository root, run the general offline checks.

```sh
python tools/test_keyboard.py
python -B -m unittest discover -s tools/installer -p 'test_*.py' -v
python -B -m unittest discover -s qmk-8051-ak820/tests/ak820_inventory -p 'test_*.py' -v
```

For a release image, build and qualify `main` with a fresh source/IRQ context
for the current source and a new build directory. Follow [Build](BUILD.md).
Qualification checks the exact linked image, memory placement, foreground and
startup paths, and every enabled interrupt before running the full base and
profile regression suites. A context or result from another image does not
qualify the current build.

The automatic suite does not require key presses, encoder movement, cable
reconnect or manual Vial unlock, and does not write to the keyboard. Live
protocol checks are separate and read-only by default. Settings writes require
explicit runner options and authorization. A timeout, storage fault or failed
readback stops the operation. Do not retry blindly, reset the device or restore
settings after a failure.

Settings compatibility is current-image-only. No settings transfer to or from
an earlier image is implied. The NVM schema or profile name alone does not
establish compatibility.

With Auto Shift and Tap Dance enabled, the
[`tapping-continuations`](../qmk-8051-ak820/tests/ak820_tapping/README_continuations.md)
host check covers nested macro and Repeat actions, generated input during
pending Combo, Tap Dance and Auto Shift decisions, and release after a layer
change. One Shot tests cover rollover of both the low word and the full
32-bit timer, including the 60-second timeout.

## Classic Vial without a keyboard

The [compatibility check](QMK-SETTINGS.md) needs the
[Vial GUI 0.7.5 source](https://github.com/vial-kb/vial-gui/tree/e42622c352b69eff523a467718db487ab9c9cbf2)
with original line endings, PyQt5 and a Linux host C compiler. It verifies
five source files by SHA256 before use. Point `VIAL_GUI` at that checkout,
`BUILD` at the `main` build directory that passed the stack and interrupt
checks, and `OUT` at an existing output directory. Its `replay` subdirectory
must be new. Run from the repository root.

```sh
python3 -B audits/beta7-classic-20261227/gui-classic.py \
  --gui "$VIAL_GUI" --build "$BUILD" \
  --s51 toolchains/sdcc-4.6.0/bin/s51 \
  --output "$OUT/gui-classic.json" --log-dir "$OUT/replay"
```

The Vial form talks to the production settings C code with in-memory storage.
The same packets then enter the linked Raw HID task in uCsim C52. The test
models USB registers and flash commands. After every request it compares the
32-byte reply, current record and entire 64-byte settings page. It clears the
RAM copy and reads the saved record again. A separate check passes the linked
definition to Vial's layout and geometry code, including both encoder directions.

The [report](../audits/beta0701-20270101/gui-classic.json) records hashes
of the client, image and test code. Only the settings portion of layout import
is exercised. These results do not verify physical USB behavior or persistence
after power loss.

The [Vial protocol session](../audits/beta0701-20270101/vial-session.json) uses a clean checkout
of the same client and the `simpleeval` revision in its requirements. A C52
model handles transport and storage. The client reads six layers and changes
one key, both encoder directions on every layer, all four action tables and
a macro. The saved layouts must match after storage reinitialization. The
model supplies the unlock chord. No physical keyboard is involved.

The [Any check](../audits/beta0701-20270101/vial-any.json) enters numeric codes in the offscreen Vial dialog.

```sh
python3 -B audits/beta0701-20270101/vial_session.py "$BUILD" "$VIAL_GUI" "$OUT/session"
python3 -B audits/beta0701-20270101/vial_any.py "$VIAL_GUI"
```

## Live checks and limits

The live runner reads matrix and encoder assignments, macro slots, RGB settings
and supported getters. Read-only results do not prove physical switches, scan
timing, encoder signals, macro playback, lighting appearance or durable
storage. A live check requires an approved bundle and session for the exact
selected image. For an authorized read-only check, use the extracted approved
bundle and a fresh private output directory.

```sh
python tools/ak820_device_tests.py --run \
  --release-dir /path/to/extracted-approved-main-bundle \
  --approval /path/to/exact-approved-release.json \
  --session /path/to/permanent-session-for-the-same-image \
  --output host/runs/read-only-1
```

The bundle, approval and session must identify the same image. The command does
not flash the keyboard or require physical actions.

## Physical acceptance

Physical checks are separate from CI and require explicit authorization before
any flash or USB write. They cover typing, modifiers, media keys, physical
keys, encoder press and both directions, Combo timing, lighting, update
behavior, and settings after restart and full power removal. Record the image
hash, device variant, steps and results. Host or CPU passes do not replace these
checks.

## CI

[CI and releases](CI.md) describes the workflow and publication gates. CI runs
offline regressions and assembles package artifacts, but it does not operate a
device.
