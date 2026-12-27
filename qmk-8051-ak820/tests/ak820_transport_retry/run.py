#!/usr/bin/env python3
"""Exercise busy-endpoint release/retry ownership in the linked SDCC image.

The C52 fixture supplies endpoint completion, reset and suspend state. It never
opens USB and does not model the real SIE, scheduling or electrical timing.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ak820_emitted", ROOT / "tests/ak820_emitted/run.py")
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)


def ready(endpoint):
    return [emitted.memory("xram", 0x2200 + endpoint, [0x12])]


def post(fw):
    return fw.call("_protocol_post_task")


def case(fw, name, setup, observations):
    commands = list(setup)
    checks = []
    for label, target, expected, steps in observations:
        if isinstance(target, str):
            address, space = fw.address(target), fw.symbol_space(target)
        elif isinstance(target, tuple):
            space, address = target
        else:
            address, space = target, "xram"
        checks.append((label, address, space, expected))
        commands += steps + fw.dump(label + "@", space, address, len(expected))
    log, stack = fw.execute(name, commands)
    results = []
    for label, address, space, expected in checks:
        actual = fw.extract(log, label + "@", address, len(expected))
        results.append({"label": label, "address": address, "space": space, "expected": expected,
                        "actual": actual, "pass": actual == expected})
    return {"name": name, "pass": all(item["pass"] for item in results),
            "observations": results, **stack}


def reset_latch(fw):
    """Check atomic reset consumption, the carry result and surrounding bits."""
    name = "_keyboard_reset"
    bit = fw.address(name)
    if fw.symbol_space(name) != "bits" or bit >= 128:
        raise ValueError("Expected the reset flag in bit-addressable RAM")
    address = 0x20 + (bit >> 3)
    mask = 1 << (bit & 7)
    commands = fw.initialize()
    expected = []
    for enabled in (0, 1):
        for value in (0, mask, 255 ^ mask, 255):
            commands += [emitted.memory("sfr", 0xa8, [enabled << 7]),
                         emitted.memory("iram", address, [value])]
            for index in (0, 1):
                commands += fw.call("_ak820_usb_take_keyboard_reset")
                prefix = f"latch-{enabled}-{value}-{index}-"
                for field, space, addr, result in (
                        ("carry", "sfr", 0xd0, int(index == 0 and bool(value & mask))),
                        ("byte", "iram", address, value & ~mask),
                        ("enabled", "sfr", 0xa8, enabled << 7)):
                    label = prefix + field
                    commands += fw.dump(label, space, addr, 1)
                    expected.append((label, addr, result))
    log, stack = fw.execute("reset-latch", commands)
    observations = []
    for label, addr, result in expected:
        actual = fw.extract(log, label, addr, 1)[0]
        if label.endswith("-carry"):
            actual >>= 7
        observations.append({"label": label, "address": addr, "expected": [result],
                             "actual": [actual], "pass": actual == result})
    return {"name": "reset-latch", "pass": all(item["pass"] for item in observations),
            "observations": observations, **stack}


def staged_reports(fw):
    """Cover both sides of the production SDCC call, including register liveness."""
    features = json.loads((fw.build / "build-report.json").read_bytes())["configuration"]["optional_features"]
    samples = [("keyboard", 1, 0, 8, 0), ("raw", 3, 0, 32, None)]
    start = 8
    if "nkro" in features:
        samples.append(("nkro", 2, 6, 32, start))
        start += 32
    if "mouse-keys" in features:
        samples.append(("mouse", 2, 2, 6, start))
        start += 6
    samples.extend([("system", 2, 3, 3, start), ("consumer", 2, 4, 3, start + 3)])
    if fw.symbol_sizes["_input_snapshot"] != start + 6:
        raise ValueError("Unexpected GET_REPORT snapshot layout")
    send = "_ak820_usb_send"
    # Cross a source page on every copy. Test both initial interrupt states.
    src = 0x16fe
    for name, ep, report_id, length, offset in samples:
        fifo = 0x1000 + ep * 64
        payload = [report_id] + [(0xf1 + i * 31) & 255 for i in range(length - 1)]
        for ie in (0, 0x80):
            snapshot = [0x9b] * (start + 6)
            setup = fw.initialize() + fw.write("_input_snapshot", snapshot)
            setup += [emitted.memory("xram", src, payload), emitted.memory("sfr", 0xa8, [ie]),
                      emitted.memory("xram", fifo - 1, [0xa5] * (length + 2)),
                      emitted.memory("xram", 0x2209, [0x41] * 3)]
            setup += fw.write(send + "_PARM_2", [src & 255, src >> 8]) + fw.write(send + "_PARM_3", [length])
            setup += fw.write(send + "_PARM_4", [2 if ep == 3 else 1])
            if ep == 3:
                setup += fw.write("_raw_state", [3])  # RAW_WORK
            else:
                snapshot[offset:offset + length] = payload
            lengths, responses = [0x41] * 3, [0x12] * 3
            lengths[ep - 1], responses[ep - 1] = length, 0x10
            yield case(fw, f"stage-{name}-ie{ie}", setup + fw.call(send, ep), [
                ("fifo_with_guards", fifo - 1, [0xa5] + payload + [0xa5], []),
                ("accepted_snapshots", "_input_snapshot", snapshot, []),
                ("lengths", 0x2209, lengths, []),
                ("responses", 0x2201, responses, []),
                ("raw_state", "_raw_state", [4 if ep == 3 else 0], []),
                ("interrupt_state", ("sfr", 0xa8), [ie], []),
            ])


def cases(fw):
    yield reset_latch(fw)
    yield from staged_reports(fw)
    blank, a, b = [0] * 8, [0, 0, 4, 0, 0, 0, 0, 0], [0, 0, 0, 5, 0, 0, 0, 0]
    fifo1, fifo2 = 0x1040, 0x1080
    init = fw.initialize()
    release = init + fw.call("_register_code", 4) + fw.call("_unregister_code", 4)
    yield case(fw, "keyboard-release-after-busy", release, [
        ("busy_keeps_accepted_down", fifo1, a, post(fw)),
        ("current_is_released", fw.address("_actual_keyboard_report"), blank, []),
        ("late_in_publishes_release", fifo1, blank, ready(1) + post(fw)),
        ("release_queued", 0x2201, [0x10], []),
    ])
    yield case(fw, "keyboard-latest-pending-wins", init + fw.call("_register_code", 4), [
        ("intermediate_not_published", fifo1, a,
         fw.call("_register_code", 5) + fw.call("_unregister_code", 4) + post(fw)),
        ("latest_b_published", fifo1, b, ready(1) + post(fw)),
    ])
    for name, function, report_id, usage in [
        ("consumer", "_host_consumer_send", 4, 0xE9),
        ("system", "_host_system_send", 3, 0x81),
    ]:
        down = [report_id, usage, 0]
        yield case(fw, name + "-release-after-busy", init + fw.call(function, usage), [
            ("busy_keeps_accepted_down", fifo2, down, fw.call(function, 0) + post(fw)),
            ("late_in_publishes_release", fifo2, [report_id, 0, 0], ready(2) + post(fw)),
        ])
        queued = init + fw.call(function, usage) + fw.call(function, 0)
        yield case(fw, name + "-ordered-backlog", queued, [
            ("held", fifo2, down, []),
            ("release_first", fifo2, [report_id, 0, 0], ready(2) + fw.call(function, usage + 1)),
            ("new_press", fifo2, [report_id, usage + 1, 0], ready(2) + post(fw)),
            ("released", fifo2, [report_id, 0, 0], fw.call(function, 0) + ready(2) + post(fw)),
            ("done", "_pending_reports", [0], []),
        ])
        # A reset must replace an old pending usage, even if the FIFO frees
        # up before the foreground processes the reset latch.
        pending = init + fw.call(function, usage) + fw.call(function, usage + 1)
        yield case(fw, name + "-reset-before-retry", pending, [
            ("old_fifo", fifo2, down, fw.write("_keyboard_reset", [1]) + ready(2) + post(fw)),
            ("still_empty", 0x2202, [0x12], []),
            ("released", fifo2, [report_id, 0, 0], fw.call("_protocol_pre_task") + post(fw)),
            ("done", "_pending_reports", [0], []),
        ])
    yield case(fw, "shared-independent-pending-releases", init + fw.call("_host_system_send", 0x81), [
        ("both_releases_wait", fifo2, [3, 0x81, 0], fw.call("_host_consumer_send", 0xE9) +
         fw.call("_host_system_send", 0) + fw.call("_host_consumer_send", 0) + post(fw)),
        ("system_release", fifo2, [3, 0, 0], ready(2) + post(fw)),
        ("consumer_release_next", fifo2, [4, 0, 0], ready(2) + post(fw)),
    ])
    yield case(fw, "consumer-latest-pending-wins", init + fw.call("_host_consumer_send", 0xE9), [
        ("only_latest_usage_retried", fifo2, [4, 0xEA, 0],
         fw.call("_host_consumer_send", 0) + fw.call("_host_consumer_send", 0xEA) + ready(2) + post(fw)),
    ])
    has_nkro = fw.compiled_feature("nkro")
    if has_nkro:
        nkro_blank = [6, 0] + [0] * 30
        nkro_down = [6, 0, 16] + [0] * 29
        features = json.loads((fw.build / "build-report.json").read_bytes())["configuration"]["optional_features"]
        # A new press can arrive before post_task. Submit the pending
        # release first, and keep the new press until the next IN.
        for endpoint, mode, old_down, old_up, second_down, fifo in (
                (1, 0, a, blank, [0, 0, 5, 0, 0, 0, 0, 0], fifo1), (2, 0x80, nkro_down, nkro_blank, [6, 0, 32] + [0] * 29, fifo2)):
            start = (init + fw.write("_keymap_config", [mode, 0]) +
                     fw.call("_register_code", 4) + fw.call("_unregister_code", 4))
            yield case(fw, f"ordered-backlog-ep{endpoint}", start, [
                ("press_in_fifo", fifo, old_down, []),
                ("first_release_queued", "_pending_reports", [endpoint], []),
                ("release_before_new_press", fifo, old_up, ready(endpoint) + fw.call("_register_code", 5)),
                ("press_still_queued", "_pending_reports", [endpoint], post(fw)),
                ("new_press", fifo, second_down, ready(endpoint) + post(fw)),
                ("new_release", fifo, old_up, fw.call("_unregister_code", 5) + ready(endpoint) + post(fw)),
                ("both_sent", "_pending_reports", [0], []),
            ])
        # Keep the first endpoint busy across the real NK_TOGG action.
        # fw.transition normally supplies a host completion after the scan.
        # Suppress that completion only for the transition under test.
        for endpoint, mode, old_down, old_up, old_fifo, other_fifo in (
                (1, 0, a, blank, fifo1, fifo2), (2, 0x80, nkro_down, nkro_blank, fifo2, fifo1)):
            if "nkro-control" not in features:
                break
            other = 3 - endpoint
            marker = [0xa5] * (32 if other == 2 else 8)
            row = [0, 8] + [0] * 14
            toggle = [0, 12] + [0] * 14
            blocked = [cmd for cmd in fw.transition(toggle, 120)
                       if not cmd.startswith("fill xram 0x2201")]
            setup = (init + fw.write("_keymap_config", [mode, 0]) +
                     [emitted.memory("rom", 0xd740 + 2 * 10, [0x70, 0x13]),
                      emitted.memory("xram", other_fifo, marker)])
            yield case(fw, "mode-toggle-busy-ep" + str(endpoint), setup, [
                ("accepted_before_toggle", old_fifo, old_down, fw.transition(row, 100)),
                ("mode_changed", "_keymap_config", [mode ^ 0x80, 0], blocked),
                ("busy_still_down", old_fifo, old_down, post(fw)),
                ("wrong_endpoint_untouched", other_fifo, marker, []),
                ("release_on_original_endpoint", old_fifo, old_up, ready(endpoint) + post(fw)),
                ("original_endpoint_published", 0x2200 + endpoint, [0x10], []),
                ("other_endpoint_ready", 0x2200 + other, [0x12], []),
                ("pending_cleared", "_pending_reports", [0], []),
            ])
        for endpoint, old_down, old_up, old_fifo in (
                (1, a, blank, fifo1), (2, nkro_down, nkro_blank, fifo2)):
            initial = (init + fw.write("_keymap_config", [0x80, 0]) +
                       fw.write("_keyboard_protocol", [endpoint - 1]) + fw.call("_register_code", 4))
            new_protocol = 2 - endpoint
            change = ([emitted.memory("xram", 0x1000, [0x21, 11, new_protocol, 0, 0, 0, 0, 0])]
                      + fw.call("_control_setup"))
            for pending in (False, True):
                suffix = "pending" if pending else "held"
                start = initial + (fw.call("_unregister_code", 4) if pending else [])
                yield case(fw, f"set-protocol-ep{endpoint}-{suffix}", start, [
                    ("down_in_fifo", old_fifo, old_down, []),
                    ("protocol_changed", "_keyboard_protocol", [new_protocol], change),
                    ("no_early_publish", old_fifo, old_down, post(fw)),
                    ("still_busy", old_fifo, old_down, fw.call("_protocol_pre_task") + post(fw)),
                    ("release_after_completion", old_fifo, old_up, ready(endpoint) + post(fw)),
                    ("both_reports_done", "_pending_reports", [0], []),
                    ("bitmap_cleared", "_actual_keyboard_report", [0] * 32, []),
                ])
        # Complete Ctrl down before post_task can publish Ctrl up.
        # Later shared reports must not overtake that modifier release.
        queued = (init + fw.write("_keymap_config", [0x80, 0]) +
                  fw.call("_register_code", 0xe0) + fw.call("_unregister_code", 0xe0))
        ctrl_down = [6, 1] + [0] * 30
        for name, function, usage, report_id in (("system", "_host_system_send", 0x81, 3),
                                                  ("consumer", "_host_consumer_send", 0xe9, 4)):
            yield case(fw, f"nkro-before-{name}", queued, [
                ("ctrl_accepted", fifo2, ctrl_down, []),
                ("ctrl_released", fifo2, nkro_blank, ready(2) + fw.call(function, usage)),
                ("extra_accepted", fifo2, [report_id, usage, 0], ready(2) + post(fw)),
                ("extra_released", fifo2, [report_id, 0, 0], ready(2) + fw.call(function, 0)),
                ("done", "_pending_reports", [0], []),
            ])
        if "mouse-keys" in features:
            yield case(fw, "nkro-before-mouse", queued, [
                ("ctrl_accepted", fifo2, ctrl_down, []),
                ("button_deferred", fifo2, ctrl_down, ready(2) + fw.call("_register_code", 0xd1)),
                ("ctrl_released", fifo2, nkro_blank, post(fw)),
                ("button_accepted", fifo2, [2, 1, 0, 0, 0, 0], ready(2) + fw.call("_mousekey_task")),
                ("button_released", fifo2, [2, 0, 0, 0, 0, 0], ready(2) + fw.call("_unregister_code", 0xd1)),
                ("done", "_pending_reports", [0], []),
            ])
            for name, function, usage, report_id in (("system", "_host_system_send", 0x81, 3),
                                                      ("consumer", "_host_consumer_send", 0xe9, 4),
                                                      ("nkro", "_register_code", 0xe0, 6)):
                held = init + fw.write("_keymap_config", [0x80, 0]) + fw.call("_register_code", 0xd1)
                other = ctrl_down if name == "nkro" else [report_id, usage, 0]
                finish = fw.call("_unregister_code", usage) if name == "nkro" else fw.call(function, 0)
                yield case(fw, f"mouse-release-behind-{name}", held, [
                    ("button_held", fifo2, [2, 1, 0, 0, 0, 0], fw.call(function, usage)),
                    ("button_deferred", fifo2, [2, 1, 0, 0, 0, 0], ready(2) + fw.call("_unregister_code", 0xd1)),
                    ("other_accepted", fifo2, other, post(fw)),
                    ("still_busy", fifo2, other, fw.call("_mousekey_task")),
                    ("button_released", fifo2, [2, 0, 0, 0, 0, 0], ready(2) + fw.call("_mousekey_task")),
                    ("other_released", fifo2, nkro_blank if name == "nkro" else [report_id, 0, 0], ready(2) + finish),
                    ("done", "_pending_reports", [0], []),
                ])
        yield case(fw, "resume-releases-nkro", init + fw.write("_keymap_config", [0x80, 0]) +
                   fw.call("_register_code", 4) + fw.call("_unregister_code", 4), [
            ("suspended", fifo2, nkro_down, fw.write("_USB_SleepStatus", [2]) + ready(2) + post(fw)),
            ("waiting_for_reset", fifo2, nkro_down,
             fw.write("_USB_SleepStatus", [0]) + fw.write("_keyboard_reset", [1]) + post(fw)),
            ("zero_bitmap", fifo2, nkro_blank, fw.call("_protocol_pre_task") + post(fw)),
            ("completed", "_pending_reports", [0], []),
        ])
        yield case(fw, "nkro-release-after-busy", init + fw.write("_keymap_config", [0x80, 0]) +
                   fw.call("_register_code", 4) + fw.call("_unregister_code", 4), [
            ("busy_keeps_nkro_down", fifo2, nkro_down, post(fw)),
            ("nkro_release_retried", fifo2, nkro_blank, ready(2) + post(fw)),
        ])
    else:
        # A stale persisted NKRO bit cannot enable an omitted report module.
        # Both press and delayed release must still use the boot endpoint;
        # the shared endpoint remains untouched throughout the retry.
        marker = [0xa5] * 32
        yield case(fw, "nkro-disabled-stale-setting-keeps-boot-retry", init +
                   [emitted.memory("xram", fifo2, marker)] + fw.write("_keymap_config", [0x80, 0]) +
                   fw.call("_register_code", 4) + fw.call("_unregister_code", 4), [
            ("busy_keeps_boot_down", fifo1, a, post(fw)),
            ("shared_not_published", fifo2, marker, []),
            ("boot_release_retried", fifo1, blank, ready(1) + ready(2) + post(fw)),
            ("shared_still_untouched", fifo2, marker, []),
            ("shared_endpoint_ready", 0x2202, [0x12], []),
        ])
    reset_setup = init + fw.call("_register_code", 4) + fw.call("_register_code", 5)
    yield case(fw, "reset-discards-stale-pending", reset_setup, [
        ("reset_guard_preserves_old_fifo", fifo1, a, fw.write("_keyboard_reset", [1]) + ready(1) + post(fw)),
        ("no_stale_publication", 0x2201, [0x12], []),
        ("cleanup_publishes_release", fifo1, blank, fw.call("_protocol_pre_task") + post(fw)),
        ("latest_cache_reset", fw.address("_last_keyboard_report"), blank, []),
    ])
    yield case(fw, "suspend-resume-discards-stale-pending", reset_setup, [
        ("suspended_no_publication", 0x2201, [0x12], fw.write("_USB_SleepStatus", [2]) + ready(1) + post(fw)),
        ("resume_waits_for_cleanup", 0x2201, [0x12],
         fw.write("_USB_SleepStatus", [0]) + fw.write("_keyboard_reset", [1]) + post(fw)),
        ("resume_clears_latest", fifo1, blank, fw.call("_protocol_pre_task") + post(fw)),
    ])
    yield case(fw, "unconfigured-no-publication", release, [
        ("not_configured", 0x2201, [0x12], fw.write("_USB_EnumStatus", [0]) + ready(1) + post(fw)),
        ("configured_retries_latest", fifo1, blank, fw.write("_USB_EnumStatus", [1]) + post(fw)),
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--s51", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    fw = emitted.Firmware(args.build_dir.resolve(), args.s51.resolve(), args.output_dir.resolve())
    results = list(cases(fw))
    report = {"result": "PASS" if all(item["pass"] for item in results) else "FAIL",
              "hardware_validated": False, "level": "linked SDCC C52; simulated endpoint completion/reset/suspend",
              "ihx_sha256": hashlib.sha256(fw.image.read_bytes()).hexdigest(),
              "map_sha256": hashlib.sha256((fw.build / "ajazz_ak820_vial.map").read_bytes()).hexdigest(),
              "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "emitted_helper_sha256": hashlib.sha256((ROOT / "tests/ak820_emitted/run.py").read_bytes()).hexdigest(),
              "within_release_code_windows": all(0x28A0 <= address < 0x3000 or 0x3027 <= address < 0xD700 for address in fw.code),
              "initial_sp": fw.initial_sp, "stack_capacity": fw.stack_capacity, "tests": results}
    (fw.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"result": report["result"], "tests": len(results),
                      "passed": sum(item["pass"] for item in results),
                      "max_tested_stack_bytes": max(item["tested_stack_bytes"] for item in results),
                      "report": str(fw.output / "results.json")}))
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
