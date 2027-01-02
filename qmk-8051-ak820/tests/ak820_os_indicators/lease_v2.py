"""Check FD02 v2 responses and v1 coexistence through the linked Raw32 task."""


def packet(version=2, action=1, value=0, marker=0xA8):
    return [0xFD, 2, version, action, value, marker] + [0] * 26


def reply(version, status, value):
    return [0xFD, 2, version, status, value, 0xA8, 0xB8, 0x0B, 0, 0x10] + [0] * 22


def cases(fw, linked):
    request, run = linked.request, linked.run_case
    mode = fw.address("_ak820_os_indicator_mode")
    raw = fw.address("_raw_buffer")
    setup = fw.initialize() + fw.write("_USB_SleepStatus", [0])

    def wire(label, pkt, version, status, value, before=None, transmitted=True):
        transition = (before or []) + request(fw, packet=pkt)
        result = [(label + "_buffer", "xram", raw, reply(version, status, value), transition)]
        if transmitted:
            result.append((label + "_ep3", "xram", 0x10C0, reply(version, status, value), []))
        return result

    checks = []
    for value in range(12):
        checks += wire("set_%d" % value, packet(value=value), 2, 0, value, fw.clock(100))
        checks += wire("get_%d" % value, packet(action=0), 2, 0, value)
    yield run(fw, "v2-valid-all-combinations", setup, checks)

    # Each invalid number is tested after a known combined lease, and exact
    # errors prove the returned value and all reserved response bytes as well.
    for start in range(12, 256, 32):
        checks = wire("seed", packet(value=10), 2, 0, 10, fw.clock(100))
        for value in range(start, min(start + 32, 256)):
            checks += wire("invalid_%d" % value, packet(value=value), 2, 1, 10)
        yield run(fw, "v2-invalid-values-%d" % start, setup, checks)

    checks = wire("seed", packet(value=9), 2, 0, 9, fw.clock(100))
    for index in range(6, 32):
        bad = packet(value=6)
        bad[index] = 1
        checks += wire("reserved_%d" % index, bad, 2, 1, 9)
    for action, value in ((0, 1), (0, 255), (2, 0), (255, 0)):
        checks += wire("shape_%d_%d" % (action, value), packet(action=action, value=value), 2, 1, 9)
    for version, marker in ((2, 0), (2, 0xA9), (0, 0xA8), (1, 0xA8), (3, 0xA8), (255, 0xA8)):
        checks += wire("fallback_%d_%d" % (version, marker), packet(version=version, marker=marker), 1, 1, 1)
    yield run(fw, "v2-malformed-and-v1-error-fallback", setup, checks)

    checks = wire("v2_set", packet(value=10), 2, 0, 10, fw.clock(100))
    checks += wire("v1_get", [0xFD, 2, 1, 0, 0] + [0] * 27, 1, 0, 2)
    checks += [("v1_get_preserves_full", "xram", mode, [10], [])]
    checks += wire("v1_set", [0xFD, 2, 1, 1, 3] + [0] * 27, 1, 0, 3)
    checks += wire("v2_after_v1", packet(action=0), 2, 0, 3)
    checks += wire("release", packet(value=0), 2, 0, 0)
    checks += [("release_mode", "xram", mode, [0], [])]
    yield run(fw, "v1-v2-coexistence-and-release", setup, checks)

    checks = wire("set", packet(value=10), 2, 0, 10, fw.clock(100))
    checks += wire("get_before", packet(action=0), 2, 0, 10, fw.clock(3099))
    checks += wire("expired", packet(action=0), 2, 0, 0, fw.clock(3100))
    checks += wire("wrap_set", packet(value=9), 2, 0, 9, fw.clock(0xFFFFFFF0))
    checks += wire("wrap_before", packet(action=0), 2, 0, 9, fw.clock(0xBA7))
    checks += wire("wrap_expired", packet(action=0), 2, 0, 0, fw.clock(0xBA8))
    checks += wire("malformed_seed", packet(value=8), 2, 0, 8, fw.clock(10000))
    checks += wire("malformed", packet(value=12), 2, 1, 8, fw.clock(12000))
    checks += wire("malformed_no_renew", packet(action=0), 2, 0, 0, fw.clock(13000))
    yield run(fw, "v2-lease-wrap-get-malformed", setup, checks)

    checks = wire("unlock_seed", packet(value=11), 2, 0, 11, fw.clock(100))
    checks += [
        ("unlock_cancels", "xram", mode, [0], linked.unlock.vial(fw, 6) + fw.call("_ak820_os_indicator_get"))
    ]
    for version, pkt in ((1, [0xFD, 2, 1, 1, 2] + [0] * 27), (2, packet(value=10))):
        checks += wire("unavailable_%d" % version, pkt, version, 2, 0)
    checks += [
        (
            "unlock_stays_cancelled",
            "xram",
            mode,
            [0],
            linked.unlock.vial(fw, 8) + fw.call("_ak820_os_indicator_get"),
        )
    ]
    for function in ("_endpoints_reset", "_USB_Device_Init"):
        checks += [
            (
                "lifecycle_" + function,
                "xram",
                mode,
                [0],
                fw.clock(200) + request(fw, packet=packet(value=10)) + fw.call(function),
            )
        ]
    yield run(fw, "v2-unlock-and-lifecycle", setup, checks)

    dma = fw.address("_ak820_led_dma") + 0x11C
    checks = []
    for language in (0, 4, 8):
        for osmode in range(4):
            value = language + osmode
            transition = (
                fw.clock(1024)
                + request(fw, packet=packet(value=value))
                + [linked.emitted.memory("xram", dma, [0x69] * 36)]
                + fw.write("_KB_USB_SetReport", [2])
                + fw.write_scalar("_layer_state", 2)
                + fw.write_scalar("_default_layer_state", 1)
                + fw.call("_ak820_update_indicators")
            )
            checks.append(
                (
                    "combined_%d" % value,
                    "xram",
                    dma,
                    linked.expected_dma(255, 255, (0, 0, 255, 128)[osmode]),
                    transition,
                )
            )
    yield run(fw, "v2-os-led-independent-of-language", setup, checks)
