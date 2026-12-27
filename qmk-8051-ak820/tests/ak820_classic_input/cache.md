# Physical position cache regression

After the exact linked image passes its stack and interrupt gate, run:

```sh
python3 tests/ak820_classic_input/cache.py --build-dir BUILD --s51 S51 --output-dir OUTPUT
```

The source checks compare the scanner mask, board layout, Vial positions and RGB electrical slot map. The mask and layouts describe 83 switches; the 82 LED slots omit the encoder push switch at row 13, column 0. Both Vial encoder directions are checked separately. The C52 model writes a distinct value through the linked production cache helper for all 96 accepted matrix slots and both encoder directions, checks all 98 slots directly and through the linked read helper, and checks representative invalid writes against the cache and adjacent bytes. A physical-input model presses a key, changes its simulated mapping and releases it.

The report identifies the image, map, input descriptions, runner and simulator by SHA256. These checks do not prove the physical wiring or operation of a connected keyboard, USB, interrupt overlap, durable storage or timing. They do not build, flash or access a device. Source descriptions must match the linked image used for the test.
