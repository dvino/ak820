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
