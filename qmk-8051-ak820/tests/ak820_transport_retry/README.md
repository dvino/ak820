# AK820 pending HID reports

The backend keeps one desired state per format. The boot keyboard uses
EP1. NKRO, system, consumer and mouse reports share EP2. A busy endpoint
defers the first new keyboard, system or consumer state without a wait.
GET_REPORT keeps the last accepted state. The main loop retries once per
endpoint, with NKRO before system and consumer reports. Mouse Keys retries a
changed button state after those reports. Relative movement does not queue.

Run from the QMK source root with a qualified main build.

```sh
python3 tests/ak820_transport_retry/run.py \
  --build-dir .build/profiles/main --s51 ../toolchains/sdcc-4.6.0/bin/s51 \
  --output-dir .build/transport-tests
python3 tests/ak820_transport_retry/host.py \
  --output-dir .build/transport-host-tests
```

The 42 linked C52 cases cover ordered releases, replacement after timeout,
shared reports, reset, suspend, resume and configuration guards. They
exercise NK_TOGG and SET_PROTOCOL in both directions. The original format
must receive a release and the old bitmap must clear. For each of six report
types, a page-crossing copy runs with interrupts initially on and off.
Checks cover the data and guards, all three IN lengths and responses, the
GET_REPORT snapshots, Raw HID state and interrupt enable.

The host suite uses ASan and UBSan with simulated registers, time and QMK
hooks. It supplies IN completion at each of 250 polls or after timeout for
four report formats (1,004 cases). It also checks 136 combinations of state,
endpoint, length and interrupt enable. The SDCC copy runs on the CPU model.
The host suite uses the corresponding C loop.

If both the FIFO and a pending slot are occupied, a new change can still
wait for 250 polls with a nominal 40 µs delay each. After timeout only the
latest state per format survives. Very short taps can merge. These offline
checks do not measure USB scheduling or interrupt latency on a keyboard.
