# Tapping state

Each of the 128 matrix positions and two encoder directions has one byte.
The low five bits hold tapping and One Shot flags. The high three bits
record the Tap Dance slot. A blocked source stays blocked until release.

Run these host checks from the QMK source root.

```sh
python3 tests/ak820_tapping/source_id_exhaustive.py
python3 tests/ak820_tapping_state_bytes/run.py
python3 tests/ak820_tapping/run.py --oneshot --space-cadet --negative-controls
```

The position check covers all 65,536 input values. The state check compares
the low flags with the packed oracle and a byte model and verifies that the
slot bits of every source survive each write. The combined fixture exercises
the input pipeline with host stubs. The linked C52 checks run separately
during profile qualification.
