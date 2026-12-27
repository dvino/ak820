# Repeat key offline tests

`alt_linked.py` runs v4 Alt Repeat packets and input actions against the linked
SDCC image. It uses the classic input and settings simulator helpers. Supply the
exact build directory, simulator and a separate output directory:

```
python3 -B tests/ak820_repeat/alt_linked.py --build-dir BUILD --s51 S51 --output-dir OUTPUT
```

The report identifies the image and map by SHA256. SET success uses a clean
page preseeded with the requested bytes; a changed page exercises the simulated
flash failure path. A fresh CPU with the same ROM fixture models restart. These
checks do not establish that physical flash writes persist, nor do they test
USB, interrupts, hardware input or physical timing.

`alt_lookup.py` checks the portable C lookup on the host. `alt_cpu.py` compares
the 8051 leaf with that portable lookup. Neither replaces the linked-image test.

`cpu.py` compares the 8051 built-in lookup with the C table search across
all 256 basic usages and 32 encoded modifier prefixes, then checks all 224
invalid prefixes. The linked scenarios check first-match order, left and
right modifiers, and fallback from user-defined rules.
