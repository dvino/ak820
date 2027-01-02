"""Exercise the one-shot loader transfer against a scripted, in-memory HID endpoint."""

import struct
from unittest.mock import patch


LOADER = {"path": b"model", "interface_number": 1, "usage_page": 12, "usage": 1}


def sequence(payload):
    """Build the expected wire order independently of the host packet encoder."""
    assert len(payload) == 799 * 64

    def command(number, first=0, second=0):
        yield "send", struct.pack("<5BII52x", 0, number, 0xAA, 0x55, 0, first, second)
        if number != 5:
            yield "reply", bytes((0, number, 0xAA, 0x55, 0)) + b"\xfa" * 4 + bytes.fromhex("00112233") + bytes(52)

    yield from command(1)
    yield "erase_and_flash", None
    yield "confirm", None
    yield from command(2)
    yield from command(3, 0x2800, 799)
    for offset in range(0, len(payload), 64):
        yield "send", b"\0" + payload[offset : offset + 64]
    yield from command(4, 0, sum(payload) & 0xFFFFFFFF)
    yield "restart", None
    yield from command(5)


class Endpoint:
    def __init__(self, events, stop, fault, digest):
        self.events, self.stop, self.fault, self.digest = events, stop, fault, digest
        self.position = 0
        self.attempts = 0
        self.opened = self.closed = self.failed = False

    def enumerate(self, vid, pid):
        assert not self.opened and (vid, pid) == (0x0C45, 0x7687)
        return [LOADER.copy()]

    def device(self):
        assert not self.opened
        return self

    def open_path(self, path):
        assert not self.opened and path == LOADER["path"]
        self.opened = True

    def close(self):
        assert self.opened and not self.closed
        self.closed = True

    def event(self, kind, packet=None):
        # A retry, restart or extra read after failure must fail the audit.
        self.attempts += 1
        assert self.opened and not self.closed and not self.failed
        expected, data = self.events[self.position]
        assert kind == expected and (kind == "reply" or packet == data)
        self.failed = self.position == self.stop
        self.position += 1
        if not self.failed:
            return data
        if self.fault == "error":
            raise OSError("Simulated transfer error")
        if self.fault == "cancel":
            raise KeyboardInterrupt
        if self.fault == "changed":
            raise ValueError("Simulated guard rejection")
        if self.fault == "short":
            return data[:-1]
        if self.fault == "empty":
            return b""
        # Corrupt each checked byte of each acknowledgement in turn.
        i = self.fault
        return data[:i] + bytes([data[i] ^ 0x80]) + data[i + 1 :]

    def send_feature_report(self, packet):
        return len(self.event("send", packet))

    def get_feature_report(self, report_id, length):
        assert (report_id, length) == (0, 65)
        return self.event("reply")

    def guard(self, phase, **fields):
        assert fields == {"image": "permanent", "sha256": self.digest, "loader_path": LOADER["path"]}
        self.event(phase)


def check(transport, clock, payload, digest):
    events = list(sequence(payload))

    def exercise(stop=None, fault=None, exception=None):
        endpoint = Endpoint(events, stop, fault, digest)
        with patch.object(transport, "hid_module", lambda: endpoint), patch.object(transport, "time", clock()):
            try:
                transport._write_loader(
                    payload, "permanent", LOADER.copy(), endpoint.guard,
                    lambda *args, **kwargs: None, lambda: endpoint.event("confirm"),
                )
            except (OSError, ValueError, KeyboardInterrupt) as error:
                if type(error) is not exception or not endpoint.failed:
                    raise
                assert endpoint.position == stop + 1
            else:
                assert stop is None and not endpoint.failed and endpoint.position == len(events)
        assert endpoint.closed and endpoint.attempts == endpoint.position

    exercise()
    counts = {"send": 0, "reply": 0, "guard": 0}
    for position, (kind, data) in enumerate(events):
        if kind == "send":
            for fault in ("short", "error"):
                exercise(position, fault, OSError)
                counts["send"] += 1
        elif kind == "reply":
            # Only command 1 has a four-byte identity after the nine status bytes.
            for fault in ("error", "short", "empty", *range(13 if data[1] == 1 else 9)):
                exercise(position, fault, OSError if fault == "error" else ValueError)
                counts["reply"] += 1
        else:
            if kind == "confirm":
                exercise(position, "cancel", KeyboardInterrupt)
            else:
                exercise(position, "changed", ValueError)
            counts["guard"] += 1
    assert counts == {"send": 1608, "reply": 52, "guard": 3}
    return {"successful_controls": 1, "stops": counts, "further_transfers": 0}
