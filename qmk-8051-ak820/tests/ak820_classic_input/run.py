#!/usr/bin/env python3
"""Offline linked-image classic input scenarios. Does not build or access USB."""
import argparse
import binascii
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('emitted', HERE.parent / 'ak820_tapping/emitted.py')
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)
linked = emitted.linked
packet = emitted.packet

# Simulator-only XRAM, outside CH555 internal XRAM and peripheral registers.
EVENT = 0x3000
A, B, C = (1, 2), (2, 2), (6, 2)  # Q, W, Y: real left/left/right keys
SPACE = (5, 5)


def record(*, flags=0, quick=200, flow=0, oneshot=5, toggle=5, timeout=5000, magic=0):
    data = bytearray([ord('Q'), ord('S'), 4, 45, 255, 0, 40, 0, 200, 0,
                      0, 0, 80, 0, 175, 0, 0, 1, 0x88, 0x13,
                      0x2c, 1, 5, 5, 0, 200, 0, 0, 0, 0, 0, 0,
                      10, 0, 20, 0, 8, 0, 10, 0, 30, 0, 10, 0, 80, 0, 8, 0, 40, 0])
    data[18:20] = timeout.to_bytes(2, 'little')
    data[22:25] = bytes([oneshot, toggle, flags])
    for offset, value in ((25, quick), (27, flow), (29, magic)):
        data[offset:offset+2] = value.to_bytes(2, 'little')
    data += binascii.crc_hqx(data, 0xffff).to_bytes(2, 'little')
    return data


class Physical(emitted.Trace):
    def __init__(self, fw, name, **settings):
        super().__init__(fw, name)
        self.commands += [linked.memory('rom', 0xde80, record(**settings))]
        self.commands += fw.call('_ak820_settings_init')

    def ingress(self, pos, down, time, kind):
        row, col = pos
        event = [col, row, time & 255, (time >> 8) & 255, kind, int(down)]
        self.commands += self.fw.clock(time)
        self.commands += ['fill xram 0x2201 0x2203 0x12', linked.memory('xram', EVENT, event)]
        self.commands += ['timer set event 0', 'timer start event']
        self.commands += self.fw.call('_ak820_physical_input', EVENT)
        self.commands += ['timer stop event', f'echo @@EVENT-{self.event_index}', 'timer get event']
        self.event_index += 1

    def event(self, pos, down, time):
        row, col = pos
        if row in (252, 253):
            if col != 0:
                raise ValueError('only one encoder')
            kind = 2 if row == 253 else 3
        elif pos not in VALID:
            raise ValueError(f'not a physical key: {pos}')
        else:
            kind = 1
        self.ingress(pos, down, time, kind)

    def tick(self, time):
        self.ingress((0, 0), False, time, 0)

    def encoder(self, row, code):
        self.commands += [linked.memory('rom', 0xdd40 + (0 if row == 253 else 2), [code >> 8, code & 255])]


def tap(t, pos, start):
    t.event(pos, True, start)
    t.event(pos, False, start + 10)


def cases(fw):
    out = []
    def done(t):
        out.append(t.run())

    for index, hold_mod in enumerate((1, 16, 2, 32, 4, 64, 32)):
        code = 0x7c18 + index
        tap_mod, usage = ((0, 0x28) if index == 6 else
                          (32, 0x27) if index & 1 else (2, 0x26))
        t = Physical(fw, f'space-cadet-{code:04x}')
        t.map(A, code)
        tap(t, A, 100)
        t.check('tap-released', packet())
        t.event(A, 1, 500)
        t.tick(700)
        t.check('hold-modifier', packet(hold_mod))
        t.event(A, 0, 701)
        t.check('hold-released', packet())
        r = t.run()
        expected = [packet(tap_mod, usage)]
        if tap_mod:
            expected.append(packet(tap_mod))
        expected.extend((packet(), packet(hold_mod), packet()))
        r['expected_hid_send_trace'] = expected
        r['pass_'] &= r['hid_send_trace'] == expected
        out.append(r)

    # Default nested rolling remains undecided until the first release; a
    # timeout resolves to hold and the queued key uses that held modifier.
    t = Physical(fw, 'default-roll-and-hold')
    t.map(A, 0x2104); t.map(B, 5)
    t.event(A, 1, 100); t.event(B, 1, 110); t.check('roll-pending', packet())
    # Releasing A clears its own 6KRO slot. B stays in its original slot.
    t.event(A, 0, 120); t.check('roll-other-held', packet(0, 0, 5))
    t.event(B, 0, 130); t.tick(400)
    t.event(A, 1, 500); t.event(B, 1, 510); t.tick(700)
    t.check('hold-mod-and-other', packet(1, 5)); t.event(B, 0, 710); t.event(A, 0, 720)
    t.check('released', packet())
    r = t.run()
    r['expected_hid_send_trace'] = [
        packet(0, 4), packet(0, 4, 5), packet(0, 0, 5), packet(),
        packet(1), packet(1, 5), packet(1), packet()]
    r['pass_'] &= r['hid_send_trace'] == r['expected_hid_send_trace']
    out.append(r)

    # The eighth nested tap fills all 16 slots and forces a hold. Reuse
    # the ring from a nonzero head to cover wrapping during the drain.
    t = Physical(fw, 'sixteen-events')
    t.map(A, 0x2104); t.map(B, 5)
    t.event(A, 1, 100); t.event(B, 1, 101); t.event(A, 0, 102); t.event(B, 0, 103)
    t.event(A, 1, 500)
    for i in range(8):
        t.event(B, 1, 510 + i * 10)
        t.check(f'pending-{2*i+1}', packet())
        t.event(B, 0, 515 + i * 10)
    t.check('full-hold', packet(1))
    t.event(A, 0, 600); t.check('released', packet())
    r = t.run()
    r['expected_hid_send_trace'] = [
        packet(0, 4), packet(0, 4, 5), packet(0, 0, 5), packet(),
        packet(1), *([packet(1, 5), packet(1)] * 8), packet()]
    r['pass_'] &= r['hid_send_trace'] == r['expected_hid_send_trace']
    out.append(r)

    for flag, name in ((1, 'permissive'), (2, 'hold-other')):
        t = Physical(fw, name, flags=flag); t.map(A, 0x2104); t.map(B, 5)
        t.event(A, 1, 100); t.event(B, 1, 110)
        t.check('interruption', packet(1, 5) if flag == 2 else packet())
        t.event(B, 0, 120); t.check('nested-release', packet(1))
        t.event(A, 0, 130); t.check('empty', packet()); done(t)

    t = Physical(fw, 'quick-tap-repeat'); t.map(A, 0x2104)
    tap(t, A, 100); t.event(A, 1, 150); t.check('second-press', packet(0, 4))
    t.tick(400); t.check('repeat-held', packet(0, 4)); t.event(A, 0, 410); t.check('released', packet()); done(t)

    t = Physical(fw, 'retro-tapping', flags=4); t.map(A, 0x2104)
    t.event(A, 1, 100); t.tick(300); t.check('hold', packet(1)); t.event(A, 0, 310)
    t.check('empty', packet()); r = t.run(); r['expected_hid_send_trace'] = [packet(1), packet(), packet(0, 4), packet()]
    r['pass_'] &= r['hid_send_trace'] == r['expected_hid_send_trace']; out.append(r)

    for gap, expected in ((100, packet(0, 4)), (500, packet())):
        t = Physical(fw, f'flow-cap-{gap}', flow=1000); t.map(B, 5); t.map(A, 0x2104)
        tap(t, B, 100); t.event(A, 1, 110 + gap); t.check('dual-press', expected)
        t.event(A, 0, 120 + gap); t.check('released', packet()); done(t)

    # Modifier and momentary layer releases leave the last typed key's
    # timestamp intact. Keep this independent of Quick Tap repeat history.
    for control in (0xe1, 0xe0, 0xe6, 0x0200, 0x5221, 0x52c1, 0x52a2, 0x5281,
                    0x7c77, 0x7c78, 0x2108, 0x4108):
        t = Physical(fw, f'flow-release-{control:04x}', flow=100, quick=0)
        t.map(C, control); t.map(A, 4); t.map(B, 0x2105)
        t.event(C, 1, 100); t.tick(300); tap(t, A, 310)
        t.event(C, 0, 340); t.event(B, 1, 360)
        t.check('immediate-tap', packet(0, 5))
        t.event(B, 0, 370); t.check('released', packet()); done(t)

    for held in (False, True):
        t = Physical(fw, f'flow-hotkey-or-expired-{held}', flow=100, quick=0)
        t.map(C, 0xe0); t.map(A, 4); t.map(B, 0x2105)
        t.event(C, 1, 100); tap(t, A, 110)
        if not held: t.event(C, 0, 210)
        t.event(B, 1, 160 if held else 220)
        t.check('pending', packet(1 if held else 0))
        t.event(B, 0, 230)
        if held: t.event(C, 0, 240)
        t.check('released', packet()); done(t)

    for quick in (0, 10, 11):
        for code in (0x52c1, 0x5281, 0x52a2):
            t = Physical(fw, f'quick-toggle-{quick}-{code:04x}', quick=quick, toggle=2, oneshot=2)
            t.map(A, code); t.map(B, 5)
            tap(t, A, 100); tap(t, A, 120); tap(t, B, 150)
            t.check('after-use', packet(2 if code == 0x52a2 and quick > 10 else 0),
                    2 if code != 0x52a2 and quick > 10 else 0)
            done(t)

    for other, label, expected in ((B, 'same-hand', packet(0, 4, 5)), (C, 'opposite', packet(1, 5)), (SPACE, 'space-neutral', packet(1, 5)), ((253, 0), 'encoder-cw-neutral', packet(1, 5)), ((252, 0), 'encoder-ccw-neutral', packet(1, 5))):
        t = Physical(fw, 'chordal-' + label, flags=10); t.map(A, 0x2104)
        if other[0] > 15: t.encoder(other[0], 5)
        else: t.map(other, 5)
        t.event(A, 1, 100); t.event(other, 1, 110); t.check('decision', expected)
        t.event(other, 0, 120); t.event(A, 0, 130); t.check('released', packet()); done(t)

    t = Physical(fw, 'release-ownership-and-cancel'); t.map(A, 0x4104); t.map(B, 5); t.map(B, 6, 1)
    t.event(A, 1, 100); t.event(B, 1, 110); t.commands += fw.call('_clear_keyboard')
    t.event(A, 0, 120); t.event(B, 0, 130); t.check('cancelled', packet(), 0)
    t.event(A, 1, 400); t.tick(600); t.event(B, 1, 610); t.check('layer-key', packet(0, 6), 2)
    t.map(B, 7, 1); t.event(A, 0, 620); t.event(B, 0, 630); t.check('frozen-release', packet(), 0); done(t)

    t = Physical(fw, 'rollover')
    positions = [(i, 0) for i in range(1, 9)]
    for i, pos in enumerate(positions): t.map(pos, 4 + i); t.event(pos, 1, 100 + i)
    t.check('rollover-error', packet(0, *([1] * 6)))
    for i, pos in enumerate(positions): t.event(pos, 0, 120 + i)
    t.check('empty', packet()); done(t)

    t = Physical(fw, 'tt-threshold-and-hold', toggle=2); t.map(A, 0x52c1)
    t.event(A, 1, 100); t.check('held', layer=2); t.event(A, 0, 110); t.check('first-release', layer=0)
    tap(t, A, 130); t.check('locked', layer=2); tap(t, A, 400); tap(t, A, 430); t.check('unlocked', layer=0); done(t)

    t = Physical(fw, 'oneshot-layer-use-and-expiry', timeout=300); t.map(A, 0x5281); t.map(B, 5); t.map(B, 6, 1)
    tap(t, A, 100); t.check('armed', layer=2); t.event(B, 1, 120); t.check('target-down', packet(0, 6)); t.event(B, 0, 130); t.check('consumed', packet(), 0)
    tap(t, A, 400); t.tick(711); t.check('expired', layer=0); done(t)

    t = Physical(fw, 'oneshot-layer-held-and-locked', oneshot=2); t.map(A, 0x5281); t.map(B, 5); t.map(B, 6, 1)
    t.event(A, 1, 100); t.event(B, 1, 110); t.check('held-layer-target', packet(0, 6), 2)
    t.event(B, 0, 120); t.event(A, 0, 130); t.check('held-consumed', packet(), 0)
    tap(t, A, 400); tap(t, A, 430); t.check('locked', layer=2)
    tap(t, B, 460); t.check('lock-survives-target', layer=2)
    tap(t, A, 800); t.check('unlocked', layer=0); done(t)

    t = Physical(fw, 'oneshot-mod-toggle', oneshot=2); t.map(A, 0x52a2); t.map(B, 5)
    tap(t, A, 100); tap(t, A, 130); t.check('locked-shift', packet(2))
    t.event(B, 1, 160); t.check('shifted-key', packet(2, 5)); t.event(B, 0, 170)
    t.check('shift-remains', packet(2)); tap(t, A, 400); t.check('unlocked', packet()); done(t)

    # MO/TT unlock on their next press; LT/OSL use the lock key.
    # All lookups on layer 1 remain transparent.
    for code, label in ((0x5221, 'mo'), (0x52c1, 'tt'), (0x5281, 'osl'), (0x4104, 'lt')):
        t = Physical(fw, 'layer-lock-' + label); t.map(A, code); t.map(B, 0x7c7b)
        t.event(A, 1, 100)
        if label == 'lt': t.tick(300); locktime = 310
        else: locktime = 110
        tap(t, B, locktime); t.event(A, 0, locktime + 20); t.check('locked', layer=2)
        if label in ('mo', 'tt'):
            tap(t, A, locktime + 300); t.check('unlocked-by-layer-key', layer=0)
        else:
            tap(t, B, locktime + 300); t.check('unlocked-by-lock-key', layer=0)
        done(t)

    # Stage the already-persisted target byte so these dispatch tests need
    # no IAP model. storage.py separately exercises actual changed writes.
    def os_control(t, enabled):
        t.commands += [linked.memory('rom', 0xd705, [0x14 if enabled else 0x10])]

    for locked in (False, True):
        t = Physical(fw, f'oneshot-off-clears-owners-{locked}', oneshot=2)
        t.map(A, 0x52a2); t.map(B, 0x5281); t.map(C, 0x7c5b)
        tap(t, A, 100)
        if locked: tap(t, A, 120)
        tap(t, B, 140)
        if locked: tap(t, B, 160)
        t.check('armed', packet(2), 2)
        os_control(t, False); tap(t, C, 200); t.check('off', packet(), 0)
        t.event(A, 1, 300); t.event(B, 1, 310); t.check('momentary', packet(2), 2)
        t.event(A, 0, 320); t.event(B, 0, 330); t.check('no-arming', packet(), 0)
        t.map(C, 0x7c5a); os_control(t, True); tap(t, C, 400)
        tap(t, A, 500); tap(t, B, 520); t.check('on', packet(2), 2)
        done(t)

    t = Physical(fw, 'oneshot-off-keeps-consumed-and-held-owners')
    t.map(A, 0x52a2); t.map(B, 5); t.map(C, 0x7c5c); t.map(SPACE, 0x5281)
    tap(t, A, 100); t.event(B, 1, 120); t.event(SPACE, 1, 130)
    os_control(t, False); tap(t, C, 140); t.check('still-held', packet(2, 5), 2)
    t.event(SPACE, 0, 170); t.check('layer-released', packet(2, 5), 0)
    t.event(B, 0, 180); t.check('consumed-released', packet(), 0)
    tap(t, A, 200); t.check('disabled', packet())
    os_control(t, True); tap(t, C, 220); tap(t, A, 240); t.check('enabled', packet(2))
    done(t)

    t = Physical(fw, 'oneshot-disabled-at-startup')
    t.map(A, 0x52a2); t.map(B, 0x5281)
    os_control(t, False); t.commands += fw.call('_ak820_oneshot_init')
    tap(t, A, 100); tap(t, B, 120); t.check('no-arming', packet(), 0); done(t)

    t = Physical(fw, 'default-layer-volatile'); t.map(A, 0x5241); tap(t, A, 100)
    t.commands += fw.dump_symbol('default-layer', '_default_layer_state', 1)
    t.expected.append(('default-layer', '_default_layer_state', [2])); done(t)

    if fw.compiled_feature('nkro'):
        t = Physical(fw, 'nkro-after-settings-init', magic=128); t.set_report_width(32)
        t.commands += fw.write('_keyboard_protocol', [1])
        for i in range(7): t.map((i + 1, 0), 4 + i); t.event((i + 1, 0), 1, 100 + i)
        t.check('bitmap', [6, 0, 240, 7] + [0] * 28)
        for i in range(7): t.event((i + 1, 0), 0, 120 + i)
        t.check('empty', [6, 0] + [0] * 30); done(t)

    t = Physical(fw, 'magic-boot-settings', magic=1); t.map(A, 0x39); t.map(B, 0xe0)
    t.event(A, 1, 100); t.check('caps-to-ctrl', packet(1)); t.event(A, 0, 110)
    t.event(B, 1, 120); t.check('ctrl-to-caps', packet(0, 0x39)); t.event(B, 0, 130); t.check('released', packet()); done(t)
    # Test the 16-bit event timer independently from the 32-bit wall timer.
    for elapsed in (199, 200):
        t = Physical(fw, f'wrap-decision-{elapsed}'); t.map(A, 0x2104); t.map(B, 5)
        t.event(A, 1, 65520); t.event(B, 1, 65530)
        t.event(A, 0, 65520 + elapsed)
        t.check('roll-or-hold', packet(0, 0, 5) if elapsed == 199 else packet(0, 5))
        t.event(B, 0, 65750); t.check('released', packet()); done(t)

    t = Physical(fw, 'two-dual-roll'); t.map(A, 0x2104); t.map(B, 0x4205)
    t.event(A, 1, 100); t.event(B, 1, 125); t.event(A, 0, 150); t.check('rolled', packet(), 0)
    t.event(B, 0, 175); t.check('released', packet(), 0)
    r = t.run()
    r['expected_hid_send_trace'] = [packet(0, 4), packet(), packet(0, 5), packet()]
    r['pass_'] &= r['hid_send_trace'] == r['expected_hid_send_trace']
    out.append(r)

    t = Physical(fw, 'eight-events-still-pending'); t.map(A, 0x2104); t.map(B, 5)
    t.event(A, 1, 100)
    for start in range(110, 190, 20): tap(t, B, start)
    t.check('pending-eight', packet()); t.event(A, 0, 190); t.check('released', packet())
    r = t.run()
    r['expected_hid_send_trace'] = [packet(0, 4)] + [packet(0, 4, 5), packet(0, 4)] * 4 + [packet()]
    r['pass_'] &= r['hid_send_trace'] == r['expected_hid_send_trace']
    out.append(r)

    t = Physical(fw, 'no-quick-tap', quick=0); t.map(A, 0x2104)
    tap(t, A, 100); t.event(A, 1, 140); t.check('pending', packet())
    t.tick(340); t.check('hold', packet(1)); t.event(A, 0, 350); t.check('released', packet()); done(t)

    t = Physical(fw, 'retro-suppressed-by-output', flags=4); t.map(A, 0x2104); t.map(B, 5)
    t.event(A, 1, 100); t.tick(300); tap(t, B, 310); t.event(A, 0, 360)
    t.check('released', packet())
    r = t.run()
    r['expected_hid_send_trace'] = [packet(1), packet(1, 5), packet(1), packet()]
    r['pass_'] &= r['hid_send_trace'] == r['expected_hid_send_trace']
    out.append(r)

    t = Physical(fw, 'permissive-preexisting-release', flags=1)
    t.map(C, 6); t.map(A, 0x2104); t.map(B, 5)
    t.event(C, 1, 90); t.event(A, 1, 100); t.event(B, 1, 110)
    t.event(C, 0, 120); t.check('still-pending', packet(0, 6))
    t.event(A, 0, 130); t.check('second-key-only', packet(0, 0, 0, 5))
    t.event(B, 0, 140); t.check('released', packet()); done(t)

    for code, mods in ((0x52b2, 0x20), (0x52af, 0x0f), (0x52bf, 0xf0)):
        t = Physical(fw, f'oneshot-mask-{mods:02x}'); t.map(A, code); t.map(B, 5)
        tap(t, A, 100); t.event(B, 1, 120); t.check('consumed', packet(mods, 5))
        t.event(B, 0, 130); t.check('released', packet()); done(t)

    t = Physical(fw, 'oneshot-held-alone'); t.map(A, 0x52a2); t.map(B, 5)
    t.event(A, 1, 100); t.tick(300); t.check('held', packet(2))
    t.event(A, 0, 310); t.check('release-no-arm', packet())
    t.event(B, 1, 320); t.check('plain', packet(0, 5)); t.event(B, 0, 330); t.check('released', packet()); done(t)

    t = Physical(fw, 'tt-interrupted', toggle=2); t.map(A, 0x52c1); t.map(B, 5)
    tap(t, A, 100); tap(t, B, 125); tap(t, A, 150); t.check('interrupted', packet(), 0)
    t.event(A, 1, 400); t.tick(600); t.check('held', layer=2)
    t.event(A, 0, 620); tap(t, A, 640); t.check('hold-does-not-count', packet(), 0); done(t)

    # An expired armed modifier must not affect the next key.
    t = Physical(fw, 'osm-expiry', timeout=300); t.map(A, 0x52a2); t.map(B, 5)
    tap(t, A, 100); t.tick(411); t.check('expired', packet())
    t.event(B, 1, 420); t.check('plain', packet(0, 5)); t.event(B, 0, 430); t.check('released', packet()); done(t)

    # An armed modifier consumed by a held key must survive timeout until release.
    t = Physical(fw, 'osm-target-held-past-timeout', timeout=300); t.map(A, 0x52a2); t.map(B, 5)
    tap(t, A, 100); t.event(B, 1, 120); t.tick(500); t.check('target-held', packet(2, 5))
    t.event(B, 0, 510); t.check('released', packet()); done(t)

    # A physical modifier and a consumed one-shot can own the same bit.
    t = Physical(fw, 'osm-shared-physical-mod'); t.map(A, 0x52a2); t.map(B, 5); t.map(C, 0xe1)
    t.event(C, 1, 90); tap(t, A, 100); t.event(B, 1, 120); t.check('both', packet(2, 5))
    t.event(B, 0, 130); t.check('physical-remains', packet(2)); t.event(C, 0, 140); t.check('released', packet()); done(t)

    # Cancel an armed OSL/OSM together; later input must be clean.
    t = Physical(fw, 'clear-armed-oneshots'); t.map(A, 0x5281); t.map(B, 0x52a2); t.map(C, 5); t.map(C, 6, 1)
    tap(t, A, 100); tap(t, B, 120); t.commands += fw.call('_clear_keyboard')
    t.check('cancelled', packet(), 0); t.event(C, 1, 140); t.check('plain', packet(0, 5), 0)
    t.event(C, 0, 150); t.check('released', packet(), 0); done(t)

    # Overlapping momentary layer sources must retire independently.
    t = Physical(fw, 'two-mo-owners'); t.map(A, 0x5221); t.map(B, 0x5221); t.map(C, 5); t.map(C, 6, 1)
    t.event(A, 1, 100); t.event(B, 1, 110); t.event(A, 0, 120); t.check('second-owner', layer=2)
    t.event(C, 1, 130); t.check('layer-key', packet(0, 6), 2); t.event(C, 0, 140)
    t.event(B, 0, 150); t.check('released', packet(), 0); done(t)

    # An LT and a momentary source for the same layer must not cancel each other.
    t = Physical(fw, 'lt-mo-owners'); t.map(A, 0x4104); t.map(B, 0x5221); t.map(C, 5); t.map(C, 6, 1)
    t.event(A, 1, 100); t.tick(300); t.event(B, 1, 310); t.event(A, 0, 320)
    t.check('mo-remains', layer=2); t.event(C, 1, 330); t.check('layer-key', packet(0, 6), 2)
    t.event(C, 0, 340); t.event(B, 0, 350); t.check('released', packet(), 0); done(t)

    # An OSL's consumed lifetime must not cancel an independent MO owner.
    t = Physical(fw, 'osl-mo-owners'); t.map(A, 0x5281); t.map(B, 0x5221); t.map(C, 5); t.map(C, 6, 1)
    tap(t, A, 100); t.event(B, 1, 120); t.event(C, 1, 130); t.check('layer-key', packet(0, 6), 2)
    t.event(C, 0, 140); t.check('mo-remains', packet(), 2); t.event(B, 0, 150); t.check('released', packet(), 0); done(t)

    # A lock acquired under a held owner persists after the owner's release.
    t = Physical(fw, 'lock-two-owners'); t.map(A, 0x5221); t.map(B, 0x5221); t.map(C, 0x7c7b)
    t.event(A, 1, 100); t.event(B, 1, 110); tap(t, C, 120); t.event(A, 0, 140); t.event(B, 0, 150)
    t.check('locked', layer=2); tap(t, C, 160); t.check('unlocked', layer=0); done(t)
    # TT inverts on each edge. Two distinct TT(1) presses cancel each other.
    t = Physical(fw, 'two-tt-owners'); t.map(A, 0x52c1); t.map(B, 0x52c1); t.map(C, 5); t.map(C, 6, 1)
    t.event(A, 1, 100); t.event(B, 1, 110); t.check('both-inverted', layer=0)
    t.event(A, 0, 120); t.check('second-held', layer=2)
    t.event(C, 1, 130); t.check('layer-key', packet(0, 6), 2); t.event(C, 0, 140)
    t.event(B, 0, 150); t.check('released', packet(), 0); done(t)

    return out


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    global VALID
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-dir', required=True, type=Path); p.add_argument('--s51', required=True, type=Path); p.add_argument('--output-dir', required=True, type=Path)
    args = p.parse_args()
    layout = json.loads((HERE.parents[1] / 'keyboards/ajazz/ak820/info.json').read_text())
    VALID = {tuple(key['matrix']) for key in layout['layouts']['LAYOUT']['layout']}
    fw = linked.Firmware(args.build_dir.resolve(), args.s51.resolve(), args.output_dir.resolve())
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code): raise ValueError('image overlaps simulator fixture')
    tests = cases(fw)
    for test in tests: test['pass'] = test.pop('pass_')
    report = {'level': 'linked SDCC 8051 CPU, physical input and production report pipeline',
              'hardware_validated': False, 'image_sha256': digest(fw.image), 'linked_map_sha256': digest(fw.build / 'ajazz_ak820_vial.map'),
              'runner_sha256': digest(Path(__file__)), 'helper_sha256': digest(Path(emitted.__file__)),
              'support_sha256': digest(Path(linked.__file__)), 'simulator_sha256': digest(args.s51),
              'initial_sp': fw.initial_sp, 'stack_capacity': fw.stack_capacity, 'tests': tests,
              'limits': 'Simulator ROM and XRAM fixtures only. No physical matrix or encoder, USB, interrupt overlap, durable NVM or physical timing evidence.',
              'pass': all(test['pass'] for test in tests)}
    (fw.output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'pass': report['pass'], 'tests': len(tests), 'failed': [t['name'] for t in tests if not t['pass']]}, indent=2))
    return 0 if report['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
