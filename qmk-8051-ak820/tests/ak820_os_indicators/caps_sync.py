#!/usr/bin/env python3
"""Check how the linked Caps Word classifies keys with and without a host lease."""

import binascii
import importlib.util
import json
from pathlib import Path


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ROOT = Path(__file__).resolve().parents[2]
physical = load("physical", ROOT / "tests/ak820_classic_input/run.py")
physical.VALID = {
    tuple(k["matrix"])
    for k in json.loads((ROOT / "keyboards/ajazz/ak820/info.json").read_text())["layouts"]["LAYOUT"]["layout"]
}
tap = physical.emitted
RU = (*range(0x2F, 0x31), *range(0x33, 0x38))


def cases(fw, osled):
    word, probe, basic, local, minus = sorted(physical.VALID)[:5]

    def fixture(name, saved, usage):
        t = physical.Physical(fw, name)
        for pos, action in ((word, 0x7C73), (probe, usage), (basic, 8), (local, 0x7E02), (minus, 0x2D)):
            t.map(pos, action)
        rec = physical.record()
        rec[17] = saved
        rec[-2:] = binascii.crc_hqx(rec[:-2], 0xFFFF).to_bytes(2, "little")
        t.commands += [tap.linked.memory("rom", 0xDE80, rec)] + fw.call("_ak820_settings_init")
        t.commands += fw.write("_USB_SleepStatus", [0])
        t.settings_bytes = rec
        return t

    def request(t, ms, value, version=2, action=1):
        pkt = [0xFD, 2, version, action, value, 0xA8 if version == 2 else 0] + [0] * 26
        t.commands += fw.clock(ms & 0xFFFFFFFF) + osled.request(fw, packet=pkt)

    def verify_saved(t, tag):
        # The private FD 0A 16 00 selector and QS v4 record expose the saved
        # choice, even during a host override or after a local language key.
        t.commands += osled.request(fw, packet=[0xFD, 0x0A, 22, 0] + [0] * 28)
        t.check_memory(tag + "-fd16", "_raw_buffer", 0, [0, t.settings_bytes[17]])
        t.check_memory(tag + "-record", "_current", 0, list(t.settings_bytes[:-2]))
        name = "_saved_" + tag
        fw.symbols[name] = 0xDE80
        fw.symbol_spaces[name] = "rom"
        t.check_memory(tag + "-flash", name, 0, list(t.settings_bytes))

    def press(t, key, ms):
        t.event(key, 1, ms & 0xFFFFFFFF)
        t.event(key, 0, (ms + 1) & 0xFFFFFFFF)

    def check_key(t, key, usage, ms, shift, tag):
        t.event(key, 1, ms & 0xFFFFFFFF)
        t.check(tag, tap.packet(2 if shift else 0, usage))
        t.event(key, 0, (ms + 1) & 0xFFFFFFFF)

    def finish(t):
        result = t.run()
        result["pass"] = result.pop("pass_")
        return result

    for saved in (0, 1):
        for usage in RU:
            for host in (0, 1):
                t = fixture(f"host-{host}-saved-{saved}-key-{usage:02x}", saved, usage)
                verify_saved(t, "before")
                press(t, word, 40)
                request(t, 50, 4 << host)
                verify_saved(t, "live")
                check_key(t, basic, 8, 60, True, "letter")
                check_key(t, minus, 0x2D, 70, True, "minus")
                check_key(t, probe, usage, 90, host, "layout")
                check_key(t, basic, 8, 100, host, "word-continues")
                request(t, 105, 0)
                if not host:
                    press(t, word, 110)
                check_key(t, probe, usage, 120, saved, "after-release")
                verify_saved(t, "after")
                yield finish(t)
        for mode in range(4):
            t = fixture(f"change-while-active-{saved}-mode-{mode}", saved, 0x33)
            press(t, word, 40)
            request(t, 50, 8 + mode)
            check_key(t, probe, 0x33, 80, True, "ru")
            request(t, 100, 4 + mode)
            check_key(t, basic, 8, 110, True, "not-restarted")
            check_key(t, probe, 0x33, 120, False, "en")
            yield finish(t)
        for elapsed in (2999, 3000, 65537):
            for start in (100, 65530, 0xFFFFFFFB):
                t = fixture(f"lease-{saved}-{start}-{elapsed}", saved, 0x2F)
                request(t, start, 4 << (1 - saved))
                # Start a fresh word near the probe, independently of idle expiry.
                press(t, word, start + elapsed - 5)
                check_key(t, probe, 0x2F, start + elapsed, 1 - saved if elapsed < 3000 else saved, "timeout")
                yield finish(t)
        for action in ("v1-set", "v1-get", "v2-get", "legacy-mode", "manual", "silent"):
            t = fixture(f"fallback-{saved}-{action}", saved, 0x37)
            request(t, 60, 4 << (1 - saved))
            if action == "manual":
                press(t, local, 70)
                request(t, 80, 0)
            elif action == "v1-set":
                request(t, 70, 3, 1)
            elif action == "v1-get":
                request(t, 70, 0, 1, 0)
            elif action == "v2-get":
                request(t, 70, 0, 2, 0)
            elif action == "legacy-mode":
                request(t, 70, 2)
            elif action == "silent":
                request(t, 70, 0)
            verify_saved(t, "fallback")
            press(t, word, 85)
            check_key(
                t, probe, 0x37, 90, 1 - saved if action in ("manual", "v1-get", "v2-get") else saved, "fallback"
            )
            yield finish(t)
