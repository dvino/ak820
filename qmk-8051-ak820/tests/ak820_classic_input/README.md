# Classic input linked-image scenarios

After the exact image passes its stack and interrupt gate, run:

```
python3 tests/ak820_classic_input/run.py --build-dir BUILD --s51 S51 --output-dir OUTPUT
```

The runner uses the existing linked-image simulator helpers and writes an independent CRC-sealed v4 settings fixture to simulator ROM. Events enter `ak820_physical_input` through a separate simulated XRAM buffer. Reports include image, map, runner, helper and simulator hashes and per-case observations. The ring cases check eight deferred events, the 16-event limit and a drain across the end of the buffer.

This is CPU-model evidence only. It does not test physical input, USB, interrupt overlap, durable storage, or physical timing. The separate `storage.py` fixture models PDF persistence and storage faults. The suite does not build, flash, or access a keyboard.
