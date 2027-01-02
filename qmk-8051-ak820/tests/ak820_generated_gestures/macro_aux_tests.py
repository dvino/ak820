#!/usr/bin/env python3
"""Offline linked-image Vial macro controls and interactions with generated actions."""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("physical_model", ROOT / "tests/ak820_classic_input/run.py")
physical_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical_model)
tap = physical_model.emitted
physical_model.VALID = {
    tuple(k["matrix"])
    for k in json.loads((ROOT / "keyboards/ajazz/ak820/info.json").read_text())["layouts"]["LAYOUT"]["layout"]
}


def run(build, sim, output, enabled):
    if not enabled:
        raise ValueError("These cases require the main action set")
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Choose an empty output directory")
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xD700 for a in fw.code):
        raise ValueError("Image overlaps simulator fixture")
    a, b, dance, direct, selector, ordinary, rec, stop, play, word, lang, probe, c, d = sorted(
        physical_model.VALID
    )[:14]
    results = []

    def fixture(name, code=0x7C58):
        t = physical_model.Physical(fw, name)
        for pos, value in (
            (a, 4),
            (b, 5),
            (dance, 0x5700),
            (direct, code),
            (selector, 0x1E),
            (ordinary, 8),
            (rec, 0x7C53),
            (stop, 0x7C55),
            (play, 0x7C56),
            (word, 0x7C73),
            (lang, 0x7E01),
            (probe, 0x2F),
            (c, 6),
            (d, 7),
        ):
            t.map(pos, value)
        rows = bytearray(80)
        for i, (x, y, out) in enumerate(((4, 5, code), (6, 7, 9))):
            rows[10 * i : 10 * i + 10] = bytes((x, 0, y, 0, 0, 0, 0, 0, out & 255, out >> 8))
        t.commands += [tap.linked.memory("rom", 0xDD58, rows)] + fw.call("_ak820_combo_reload")
        t.commands += [
            tap.linked.memory(
                "rom", 0xDDC4, b"".join(x.to_bytes(2, "little") for x in (code, code, code, code, 20))
            )
        ]
        return t

    def event(t, pos, down, ms):
        t.event(pos, down, ms & 0xFFFFFFFF)

    def tick(t, ms):
        t.tick(ms & 0xFFFFFFFF)

    def press(t, pos, ms):
        event(t, pos, 1, ms)
        event(t, pos, 0, ms + 1)

    def route(t, name, base):
        if name == "combo":
            event(t, a, 1, base - 1)
            event(t, b, 1, base)
            event(t, a, 0, base + 3)
            event(t, b, 0, base + 4)
        elif name == "dance":
            event(t, dance, 1, base - 21)
            tick(t, base)
            event(t, dance, 0, base + 4)
        else:
            row = int(name)
            t.encoder(row, 0x7C58)
            event(t, (row, 0), 1, base)
            event(t, (row, 0), 0, base + 4)

    def finish(t, trace=None, extra=None):
        r = t.run()
        if trace is not None:
            r["expected_hid_send_trace"] = trace
            r["pass_"] &= r["hid_send_trace"] == trace
        if extra is not None:
            r["expected_extra_callback_trace"] = extra
            r["pass_"] &= r["extra_callback_trace"] == extra
        r["pass"] = r.pop("pass_")
        results.append(r)

    empty = tap.packet()
    macro_press = tap.packet(0, 0x1D)
    # Short Vial opcodes carry one unsigned byte, including the last two
    # Consumer controls. Observe both the outgoing usage and its lifetime.
    for key, usage in ((0xC1, 0x029F), (0xC2, 0x02A0)):
        down = [4, usage & 255, usage >> 8]
        up = [4, 0, 0]
        for action in ("tap", "down-up", "unmatched-up"):
            t = tap.Trace(fw, f"macro-short-{key:02x}-{action}")
            t.capture_extra()
            if action == "tap":
                t.macro([1, 1, key])
            else:
                if action == "down-up":
                    t.macro([1, 2, key])
                    t.check_memory("held", "_usage_refs", key - 0xA5, [1])
                t.macro([1, 3, key])
            t.check_memory("released", "_usage_refs", key - 0xA5, [0])
            t.check("empty", empty)
            finish(t, [], [] if action == "unmatched-up" else [down, up])
    # Slot zero is a native Vial short tap of Z, observed at the send callback.
    for name in ("combo", "dance", "252", "253") if enabled else ():
        for base in (100, 65520):
            for elapsed in (299, 300):
                t = fixture(f"leader-macro-{name}-{base}-{elapsed}")
                t.load_macro([1, 1, 0x1D])
                route(t, name, base)
                event(t, selector, 1, base + elapsed)
                event(t, selector, 0, base + elapsed + 1)
                tick(t, base + elapsed + 2)
                t.check("released", empty)
                finish(t, [macro_press, empty] if elapsed == 299 else [tap.packet(0, 0x1E), empty])
    # Extended DOWN/UP are macro primitives. The real interpreter supplies
    # the primitive flag and synthetic record; do not inject either manually.
    for code in (0x7C58, 0x7C51, 0x7E01, 0x7C73):
        t = fixture(f"macro-primitives-ignore-{code:04x}")
        t.map(lang, 0x7E00)
        press(t, lang, 20)  # establish EN explicitly
        t.macro([1, 6, code & 255, code >> 8, 1, 7, code & 255, code >> 8])
        if code == 0x7C58:
            event(t, selector, 1, 120)
            t.check("leader-not-armed", tap.packet(0, 0x1E))
            event(t, selector, 0, 121)
        elif code == 0x7C51:
            event(t, c, 1, 120)
            event(t, d, 1, 121)
            t.check("combo-remains-enabled", tap.packet(0, 9))
            event(t, c, 0, 122)
            event(t, d, 0, 123)
        elif code == 0x7E01:
            press(t, word, 110)
            event(t, probe, 1, 120)
            t.check("language-stays-en", tap.packet(0, 0x2F))
            event(t, probe, 0, 121)
        else:
            # QK_CAPS_WORD_TOGGLE itself retains its pre-existing generated-event behavior.
            event(t, ordinary, 1, 120)
            t.check("existing-cw-toggle", tap.packet(2, 8))
            event(t, ordinary, 0, 121)
            press(t, word, 130)
        t.check("released", empty)
        finish(t)
    # Record physical output around the new controls. Generated control events
    # and Vial macro output must not be recorded as physical taps.
    for code in (0x7C58, 0x7C51, 0x7E01, 0x7C73):
        t = fixture(f"dynamic-record-control-{code:04x}", code)
        t.load_macro([1, 1, 0x1D])
        press(t, rec, 20)
        press(t, ordinary, 40)
        press(t, direct, 60)
        if code == 0x7C58:
            press(t, selector, 80)
            tick(t, 82)
        if code == 0x7C73:
            press(t, word, 90)  # turn CW back off before playback
        press(t, stop, 100)
        press(t, play, 120)
        tick(t, 130)
        tick(t, 140)
        tick(t, 150)
        t.check("playback-ended", empty)
        expected = (
            [tap.packet(0, 8), empty]
            + ([macro_press, empty] if code == 0x7C58 else [])
            + [tap.packet(0, 8), empty]
        )
        finish(t, expected)
    # Controls during playback cannot steal the output's held key; a physical
    # owner of the same usage continues to hold it after playback releases.
    for code in (0x7C58, 0x7C51, 0x7E01, 0x7C73):
        t = fixture(f"dynamic-playback-control-owner-{code:04x}", code)
        press(t, rec, 20)
        press(t, ordinary, 40)
        press(t, stop, 60)
        press(t, play, 100)
        tick(t, 110)
        t.check("playback-down", tap.packet(0, 8))
        event(t, ordinary, 1, 112)
        press(t, direct, 114)
        # A change to Combo state intentionally clears the keyboard and playback.
        expected = empty if code == 0x7C51 else tap.packet(0, 8)
        t.check("control-owner", expected)
        tick(t, 120)
        t.check("physical-owner-or-clear", expected)
        event(t, ordinary, 0, 121)
        t.check("released", empty)
        tick(t, 130)
        finish(t)

    def ext(action, op=5):
        if not action & 255:
            return [1, op, action >> 8, 0xFF]
        return [1, op, action & 255, action >> 8]

    def probe_language(t, expected, on, ms):
        event(t, ordinary, 1, ms)
        t.check("caps-active", tap.packet(2 if on else 0, 8))
        event(t, ordinary, 0, ms + 1)
        if not on:
            press(t, word, ms + 5)
        event(t, probe, 1, ms + 10)
        t.check("caps-language", tap.packet(2 if expected else 0, 0x2F))
        event(t, probe, 0, ms + 11)
        t.check("probe-up", tap.packet(2 if expected else 0))

    for initial in (0, 1):
        for on in (False, True):
            for code in (0x7DFF, 0x7E00, 0x7E01, 0x7E02, 0x7E03):
                for op in (5, 6, 7):
                    t = fixture(f"language-macro-{op}-{code:04x}-from-{initial}-caps-{int(on)}")
                    t.map(lang, 0x7E00 + initial)
                    press(t, lang, 15)
                    if on:
                        press(t, word, 20)
                    t.macro(ext(code, op))
                    expected = initial
                    if op == 5:
                        expected = {0x7E00: 0, 0x7E01: 1, 0x7E02: 1 - initial}.get(code, initial)
                    # An unrelated extended press ends Caps Word by the
                    # ordinary fallback. A release alone cannot end it.
                    unrelated = code in (0x7DFF, 0x7E03) and op != 7
                    probe_language(t, expected, on and expected == initial and not unrelated, 100)
                    finish(t)

    # The control may change Caps Word state. It owns no keys, leaves
    # a held key down and does not eat the following macro instruction.
    for source in ("matrix", "macro"):
        for code in (0x7E00, 0x7E01, 0x7E02):
            t = fixture(f"language-held-{source}-{code:04x}")
            if source == "matrix":
                event(t, ordinary, 1, 50)
                t.macro(ext(code) + [1, 1, 0x1D])
                t.check("held", tap.packet(0, 8))
                event(t, ordinary, 0, 70)
            else:
                t.macro([1, 2, 8] + ext(code) + [1, 1, 0x1D, 1, 3, 8])
            t.check("up", empty)
            finish(t, [tap.packet(0, 8), tap.packet(0, 8, 0x1D), tap.packet(0, 8), empty])

    for code in (0x7E00, 0x7E01, 0x7E02):
        t = fixture(f"language-stale-up-{code:04x}")
        t.map(lang, 0x7E00)
        press(t, lang, 10)
        t.macro(ext(code))
        t.commands += fw.call("_clear_keyboard")
        t.macro(ext(code, 7))
        probe_language(t, code != 0x7E00, False, 100)
        finish(t)
        t = fixture(f"language-while-recording-{code:04x}")
        press(t, rec, 20)
        press(t, ordinary, 40)
        t.macro(ext(code))
        press(t, stop, 100)
        press(t, play, 120)
        tick(t, 130)
        tick(t, 140)
        tick(t, 150)
        t.check("playback-ended", empty)
        finish(t, [tap.packet(0, 8), empty, tap.packet(0, 8), empty])
        t = fixture(f"language-during-playback-{code:04x}")
        press(t, rec, 20)
        press(t, ordinary, 40)
        press(t, stop, 60)
        press(t, play, 100)
        tick(t, 110)
        t.check("playback-down", tap.packet(0, 8))
        t.macro(ext(code))
        t.check("still-held", tap.packet(0, 8))
        tick(t, 120)
        t.check("up", empty)
        finish(t)
    for route_name in ("dance", "combo", "252", "253"):
        t = fixture(f"leader-language-macro-{route_name}", 0x7C58)
        t.map(lang, 0x7E00)
        press(t, lang, 10)
        t.load_macro(ext(0x7E02) + [1, 1, 0x1D])
        route(t, route_name, 80)
        press(t, selector, 100)
        tick(t, 110)
        t.check("released", empty)
        probe_language(t, 1, False, 140)
        finish(t)
        results[-1]["pass"] &= results[-1]["hid_send_trace"][:2] == [macro_press, empty]

    def layer_setup(t, disabled=False):
        for layer in range(1, 6):
            t.map(ordinary, 8 + layer, layer)
            for pos in (a, b, dance, direct, c, d):
                t.map(pos, 1, layer)
        t.commands += fw.write("_os_disabled", [int(disabled)])
        t.map(d, 0x5223)

    def send(t, code, ms, op=5):
        t.commands += fw.clock(ms & 0xFFFFFFFF)
        t.macro(ext(code, op))

    def use(t, ms, layer, remaining=0):
        event(t, ordinary, 1, ms)
        t.check("resolved", tap.packet(0, 8 + layer), remaining)
        event(t, ordinary, 0, ms + 1)
        t.check("released", empty, remaining)

    for layer in range(6):
        for op in (5, 6, 7):
            for disabled in (False, True):
                t = fixture(f"macro-osl-{layer}-{op}-{int(disabled)}", 0x5281)
                layer_setup(t, disabled)
                send(t, 0x5280 + layer, 100, op)
                active = not disabled and op == 5
                t.check("after", empty, 1 << layer if active else 0)
                use(t, 111, layer if active else 0)
                finish(t)
        for op in (5, 6, 7):
            t = fixture(f"macro-lock-{layer}-{op}")
            layer_setup(t)
            t.map(d, 0x5220 + layer)
            event(t, d, 1, 100)
            t.check("mo-held", empty, 1 << layer)
            send(t, 0x7C7B, 110, op)
            event(t, d, 0, 120)
            t.check("lock-only", empty, (1 << layer) if op == 5 else 0)
            send(t, 0x7C7B, 130, op)
            t.check("off", empty, 0)
            finish(t)

    for previous in ("physical", "td", "combo"):
        t = fixture("macro-replaces-" + previous, 0x5281)
        layer_setup(t)
        if previous == "td":
            event(t, dance, 1, 80)
            tick(t, 101)
        elif previous == "combo":
            event(t, a, 1, 80)
            event(t, b, 1, 81)
        else:
            event(t, direct, 1, 80)
        t.check("previous", empty, 2)
        send(t, 0x5282, 110)
        t.check("replaced", empty, 4)
        if previous == "combo":
            event(t, a, 0, 120)
            event(t, b, 0, 121)
        else:
            event(t, dance if previous == "td" else direct, 0, 120)
        t.check("stale-release", empty, 4)
        use(t, 140, 2)
        finish(t)
    for count in (4, 5):
        t = fixture(f"macro-osl-taps-{count}")
        layer_setup(t)
        for n in range(count):
            send(t, 0x5281, 100 + 25 * n)
        t.check("armed", empty, 2)
        use(t, 250, 1, 2 if count == 5 else 0)
        if count == 5:
            send(t, 0x5281, 255)
            t.check("unlocked", empty, 0)
        finish(t)
    for elapsed in (4999, 5000):
        for start in (100, 65530, 0xFFFFFFFB):
            t = fixture(f"macro-osl-timeout-{start}-{elapsed}")
            layer_setup(t)
            send(t, 0x5281, start)
            t.check("pending", empty, 2)
            t.tick((start + elapsed) & 0xFFFFFFFF)
            t.check("deadline", empty, 2 if elapsed < 5000 else 0)
            finish(t)
    for code in (0x527F, 0x5286, 0x529F, 0x52DF, 0x52E6):
        t = fixture(f"macro-osl-boundary-{code:04x}")
        layer_setup(t)
        send(t, code, 100)
        t.check("other-code", empty, 0)
        finish(t)
    t = fixture("macro-osl-clear")
    layer_setup(t)
    send(t, 0x5281, 100)
    t.check("armed", empty, 2)
    t.commands += fw.call("_clear_keyboard")
    t.check("cleared", empty, 0)
    use(t, 110, 0)
    finish(t)
    t = fixture("macro-osl-into-lock")
    layer_setup(t)
    send(t, 0x5281, 100)
    send(t, 0x7C7B, 110)
    t.check("locked", empty, 2)
    use(t, 115, 1, 2)
    send(t, 0x7C7B, 130)
    t.check("unlocked", empty, 0)
    finish(t)
    t = fixture("macro-combined-keys-and-layer")
    layer_setup(t)
    t.macro([1, 2, 0x08] + ext(0x5281) + [1, 3, 0x08])
    t.check("armed", empty, 2)
    use(t, 150, 1)
    finish(t)
    t = fixture("macro-layer-independent-lock")
    layer_setup(t)
    event(t, d, 1, 100)
    t.check("independent", empty, 8)
    send(t, 0x5281, 110)
    t.check("both", empty, 10)
    event(t, d, 0, 120)
    t.check("independent-up", empty, 2)
    use(t, 130, 1)
    finish(t)
    for index in range(7):
        code = 0x7C18 + index
        shift, usage = (0, 0x28) if index == 6 else (32, 0x27) if index & 1 else (2, 0x26)
        for op in (5, 6, 7):
            t = fixture(f"macro-cadet-{code:04x}-{op}")
            t.macro(ext(code, op))
            t.check("up", empty)
            finish(t)
            trace = results[-1]["hid_send_trace"]
            pulses = [r for r in trace if r[2:] != [0] * 6]
            if op == 5:
                results[-1]["pass"] &= pulses == [tap.packet(shift, usage)] and trace[-1] == empty
            else:
                results[-1]["pass"] &= not trace
        for key in (0x26, 0x27, 0x28):
            t = fixture(f"macro-cadet-other-owner-{index}-{key}")
            t.map(ordinary, key)
            event(t, ordinary, 1, 50)
            t.macro(ext(code))
            t.check("retained", tap.packet(0, key))
            event(t, ordinary, 0, 60)
            t.check("up", empty)
            finish(t)
    for code in (0x7C13, 0x7C14, 0x7C15):
        for op in (5, 6, 7):
            for active in (0, 1):
                t = fixture(f"macro-auto-enabled-{code:04x}-{active}-{op}")
                t.commands += fw.write("_as_flags", [0x80 | active])
                t.macro(ext(code, op))
                expected = active if op != 5 else (1 - active if code == 0x7C15 else code & 1)
                t.check_memory("other-flags-intact", "_as_flags", 0, [0x80 | expected])
                t.check("unchanged", empty)
                finish(t, [])
    for code in (0x7C10, 0x7C11, 0x7C71, 0x7C72):
        symbol, limit = ("_live_tapping", 10000) if code >= 0x7C70 else ("_live_auto", 1000)
        for op in (5, 6, 7):
            for start in (0, 1, 200, limit - 3, limit):
                t = fixture(f"macro-term-{code:04x}-{op}-{start}")
                t.commands += fw.write(symbol, list(start.to_bytes(2, "little")))
                t.macro(ext(code, op))
                expected = start if op != 5 else min(limit, max(0, start + (5 if code & 1 else -5)))
                t.check_memory("term", symbol, 0, list(expected.to_bytes(2, "little")))
                t.check("unchanged", empty)
                finish(t, [])
    for code, digits in ((0x7C12, [0x1E, 0x24, 0x22]), (0x7C70, [0x1F, 0x27, 0x27])):
        for op in (5, 6, 7):
            t = fixture(f"macro-print-{code:04x}-{op}")
            t.commands += fw.clock(50)
            t.macro(ext(code, op))
            t.check_memory("queued", "_dm_play", 0, [3 if op == 5 else 0])
            for i in range(10):
                tick(t, 100 + 25 * i)
            t.check_memory("done", "_dm_play", 0, [0])
            t.check("unchanged", empty)
            finish(t, [p for k in digits for p in (tap.packet(0, k), empty)] if op == 5 else [])
        for why in ("held", "recording", "playing"):
            t = fixture(f"macro-block-print-{code:04x}-{why}")
            if why == "held":
                event(t, ordinary, 1, 20)
            elif why == "recording":
                press(t, rec, 20)
            else:
                press(t, rec, 10)
                press(t, ordinary, 20)
                press(t, stop, 30)
                press(t, play, 40)
            t.macro(ext(code))
            t.check_memory("blocked", "_dm_play", 0, [1 if why == "playing" else 0])
            if why == "held":
                event(t, ordinary, 0, 100)
            elif why == "recording":
                press(t, stop, 100)
            else:
                tick(t, 100)
                tick(t, 125)
                tick(t, 150)
            t.check("done", empty)
            finish(t)

    def series_fixture(name, toggle=2, term=200, quick=150):
        t = fixture(name)
        layer_setup(t)
        t.commands += fw.write("_live_tapping", list(term.to_bytes(2, "little")))
        for off, value in ((23, [toggle]), (25, list(quick.to_bytes(2, "little")))):
            t.commands += [tap.linked.memory("xram", fw.address("_current") + off, value)]
        return t

    for layer in range(6):
        code = 0x52C0 + layer
        for threshold, count in ((0, 3), (1, 1), (2, 1), (2, 2), (2, 3), (2, 4), (3, 2), (3, 3), (5, 5)):
            t = series_fixture(f"macro-tt-{layer}-{threshold}-{count}", threshold)
            t.commands += fw.clock(100)
            t.macro(ext(code) * count)
            expected = 1 << layer if threshold and (count // threshold) % 2 else 0
            t.check("result", empty, expected)
            t.check_memory("no-held-tt", "_ak820_tt_held", 0, [0])
            finish(t, [])
        for mode in (6, 7):
            t = series_fixture(f"macro-tt-is-paired-{layer}-{mode}", 1)
            send(t, code, 100, mode)
            t.check("unchanged", empty, 0)
            t.check_memory("no-held-tt", "_ak820_tt_held", 0, [0])
            finish(t, [])
    for start in (100, 65525, 0xFFFFFFFC):
        for term, quick, gap in (
            (100, 200, 99),
            (100, 200, 100),
            (200, 100, 99),
            (200, 100, 100),
            (100, 100, 65537),
        ):
            t = series_fixture(f"macro-tt-time-{start}-{term}-{quick}-{gap}", 2, term, quick)
            send(t, 0x52C1, start)
            t.check("first", empty, 0)
            send(t, 0x52C1, start + gap)
            t.check("strict-threshold", empty, 2 if gap < min(term, quick) else 0)
            finish(t, [])
    for label, between in (
        ("char", [0x61]),
        ("basic", [1, 1, 8]),
        ("modified", ext(0x0208)),
        ("sc", ext(0x7C1E)),
        ("language", ext(0x7E02)),
        ("other-layer", ext(0x52C3)),
        ("combo-on", ext(0x7C50)),
        ("led", ext(0x7803)),
    ):
        t = series_fixture("macro-tt-interrupt-" + label)
        t.commands += fw.clock(100)
        t.macro(ext(0x52C1) + between + ext(0x52C1))
        t.check("must-not-toggle", empty, 0)
        finish(t)
    for held in (False, True):
        t = series_fixture(f"macro-tt-unlocks-{int(held)}", 1)
        t.map(probe, 0xE1)
        if held:
            event(t, probe, 1, 80)
        event(t, d, 1, 90)
        send(t, 0x7C7B, 100)
        expected = tap.packet(2) if held else empty
        t.check("locked", expected, 8)
        send(t, 0x52C3, 110)
        t.check("unlock-held", expected, 8)
        event(t, d, 0, 120)
        t.check("unlock-finished", expected, 0)
        send(t, 0x52C3, 130)
        t.check("independent-next", expected, 8)
        if held:
            event(t, probe, 0, 140)
        t.check("done", empty, 8)
        finish(t)
    for action in (0x7C50, 0x7C51, 0x7C52):
        for initial in (False, True):
            for op in (5, 6, 7):
                t = fixture(f"macro-cm-{action:x}-{int(initial)}-{op}")
                if not initial:
                    send(t, 0x7C51, 20)
                expected = (not initial if action == 0x7C52 else action == 0x7C50) if op == 5 else initial
                t.commands += fw.clock(90)
                t.macro([1, 2, 8] + ext(action, op) + [1, 3, 8, 1, 1, 0x1D])
                t.check("released", empty, 0)
                event(t, c, 1, 120)
                event(t, d, 1, 121)
                t.check("active", tap.packet(0, 9) if expected else tap.packet(0, 6, 7))
                event(t, c, 0, 122)
                event(t, d, 0, 123)
                t.check("done", empty, 0)
                finish(t)
                results[-1]["pass"] &= (macro_press in results[-1]["hid_send_trace"]) == (initial == expected)
    for start in (100, 65530, 0xFFFFFFFA):
        for elapsed in (299, 300):
            t = fixture(f"macro-leader-ext-{start}-{elapsed}")
            t.commands += fw.clock(start)
            t.macro(ext(0x7C58) + [1, 1, 8])
            t.load_macro([1, 1, 0x1D])
            press(t, selector, start + elapsed)
            tick(t, start + elapsed + 2)
            t.check("done", empty, 0)
            finish(t, [tap.packet(0, 8), empty, macro_press if elapsed < 300 else tap.packet(0, 0x1E), empty])
    t = fixture("macro-leader-no-reentry")
    t.load_macro(ext(0x7C58) + [1, 1, 0x1D])
    press(t, direct, 100)
    press(t, selector, 110)
    tick(t, 115)
    press(t, selector, 130)
    tick(t, 140)
    t.check("done", empty, 0)
    finish(t, [macro_press, empty, tap.packet(0, 0x1E), empty])

    def osm_fixture(name, toggle=2, term=200, quick=150):
        t = series_fixture(name, 2, term, quick)
        t.commands += [
            tap.linked.memory("xram", fw.address("_current") + 18, [0xF4, 1]),
            tap.linked.memory("xram", fw.address("_current") + 22, [toggle]),
        ]
        return t

    def osm_tick(t, ms):
        tick(t, ms)
        t.commands += fw.call("_ak820_oneshot_tick")

    def target(t, mask, ms, after=0):
        event(t, ordinary, 1, ms)
        t.check(f"target-{ms}", tap.packet(mask, 8))
        event(t, ordinary, 0, ms + 1)
        t.check(f"up-{ms}", tap.packet(after))

    for code in (*range(0x52A1, 0x52B0), *range(0x52B1, 0x52C0)):
        mask = (code & 15) << (4 if code & 16 else 0)
        t = osm_fixture(f"macro-osm-{code:x}")
        send(t, code, 100)
        t.check("queued", tap.packet(mask))
        target(t, mask, 120)
        target(t, 0, 130)
        finish(t)
        t = osm_fixture(f"macro-osm-locked-{code:x}")
        send(t, code, 100)
        send(t, code, 150)
        osm_tick(t, 1000)
        t.check("still-locked", tap.packet(mask))
        target(t, mask, 1010, mask)
        target(t, mask, 1020, mask)
        send(t, code, 1040)
        t.check("unlocked", empty)
        finish(t)
        t = osm_fixture(f"macro-osm-held-only-{code:x}")
        send(t, code, 100, 6)
        t.check("held", tap.packet(mask))
        send(t, code, 120, 7)
        t.check("released", empty)
        target(t, 0, 130)
        finish(t)
    for start in (100, 65525, 0xFFFFFFFC):
        t = osm_fixture(f"macro-osm-timeout-{start}")
        send(t, 0x52A1, start)
        osm_tick(t, start + 499)
        t.check("alive", tap.packet(1))
        osm_tick(t, start + 500)
        t.check("expired", empty)
        finish(t)
        for term, quick, gap in (
            (100, 200, 99),
            (100, 200, 100),
            (200, 100, 99),
            (200, 100, 100),
            (100, 100, 65537),
        ):
            t = osm_fixture(f"macro-osm-quick-{start}-{term}-{quick}-{gap}", 2, term, quick)
            send(t, 0x52A1, start)
            send(t, 0x52A1, start + gap)
            osm_tick(t, start + gap + 501)
            t.check("strict-threshold", tap.packet(1 if gap < min(term, quick) else 0))
            finish(t)
    t = osm_fixture("macro-osm-disable")
    t.commands += fw.write("_os_disabled", [1])
    send(t, 0x52A1, 100)
    t.check("released", empty)
    target(t, 0, 120)
    finish(t)
    results[-1]["pass"] &= tap.packet(1) in results[-1]["hid_send_trace"]
    t = osm_fixture("macro-osm-while-consumed")
    send(t, 0x52A2, 100)
    event(t, ordinary, 1, 110)
    t.check("consumed", tap.packet(2, 8))
    send(t, 0x52A1, 120)
    t.check("no-queue", tap.packet(2, 8))
    event(t, ordinary, 0, 130)
    t.check("released", empty)
    target(t, 0, 140)
    finish(t)
    t = osm_fixture("macro-osm-own-slot")
    t.map(direct, 0x7700)
    t.load_macro(ext(0x52B2))
    press(t, direct, 100)
    t.check("queued-from-physical", tap.packet(32))
    target(t, 32, 115)
    finish(t)
    t = osm_fixture("macro-osm-add-masks")
    t.macro(ext(0x52A1) + ext(0x52B2))
    t.check("both", tap.packet(33))
    target(t, 33, 150)
    finish(t)
    for code in (0x52A0, 0x52B0):
        t = osm_fixture(f"macro-osm-empty-{code:x}")
        send(t, code, 100)
        t.check("unchanged", empty)
        finish(t, [])
    for runfirst in ("tt", "osm"):
        t = osm_fixture("macro-osm-tt-ordered-" + runfirst)
        other = ext(0x52C2)
        first, last = (other, ext(0x52A1)) if runfirst == "tt" else (ext(0x52A1), other)
        t.commands += fw.clock(100)
        t.macro(first + last)
        t.check("other-history", tap.packet(1), 0)
        t.commands += fw.call("_clear_keyboard")
        t.check("cancelled", empty, 0)
        target(t, 0, 160)
        finish(t)
    payload = {
        "pass": bool(results) and all(r["pass"] for r in results),
        "enabled": bool(enabled),
        "image_sha256": hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        "map_sha256": hashlib.sha256((build / "ajazz_ak820_vial.map").read_bytes()).hexdigest(),
        "s51_sha256": hashlib.sha256(sim.read_bytes()).hexdigest(),
        "scope": "Offline linked C52 with simulator ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence",
        "tests": results,
    }
    (output / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("build", "sim", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--enabled", action="store_true")
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print(
        json.dumps(
            {
                "pass": result["pass"],
                "cases": len(result["tests"]),
                "failed": [r["name"] for r in result["tests"] if not r["pass"]],
            }
        )
    )
    raise SystemExit(not result["pass"])
