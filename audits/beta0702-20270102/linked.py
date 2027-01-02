"""Read the exact beta.2 linked instruction rows and checked stack roots."""

from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
QMK = ROOT / "qmk-8051-ak820"
UTIL = QMK / "util"
sys.path[:0] = [str(UTIL), str(QMK / "tests/ak820_stack")]
import ak820_shortcalls as short
import analyze

IMAGE = "ajazz_ak820_vial.ihx"
EXPECTED = "e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661"
ROOTS_SHA = "58f6dacf37e1d73dd82a92f57600f6d5870afaf4509685011bcac8d463e7b43f"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def load(build):
    binary = build / IMAGE
    require(short.digest(binary) == EXPECTED, "Different linked image")
    instructions, symbols, code, identity = analyze.load(build)
    stack = read(build / "runtime-stack.json")
    require(
        json.loads(json.dumps(identity)) == stack["identity"] and digest(stack["roots"]) == ROOTS_SHA,
        "Wrong stack root inventory or listing identity",
    )
    units = short.modules(build / "dce", code)
    rows = {r.address: r for unit in units.values() for r in unit.instructions.values()}
    require(
        sum(len(u.instructions) for u in units.values()) == len(rows) == 22579, "Repeated or absent instruction"
    )
    require(all(instructions.get(p) == r.data for p, r in rows.items()), "Decoder and source listings disagree")
    decoder = analyze.Analyzer(instructions, code, identity["compact_callback_spills"])
    tables = []
    for pc, offset, count, decode in (
        (0x359E, 8, 16, decoder.masked_bit_dispatch),
        (0x8889, 29, 13, decoder.split_dispatch),
        (0xC861, 19, 15, decoder.register_dispatch),
        (0xCA54, 19, 10, decoder.register_dispatch),
    ):
        targets = decode(pc - offset)
        require(
            targets and len(targets) == count and all(t in rows for t in targets),
            f"Unbounded dispatch at {pc:04x}",
        )
        tables.append(dict(pc=pc, targets=[[t, rows[t].function] for t in targets]))
    require(
        {k for k, r in rows.items() if r.opcode == "jmp"} == {t["pc"] for t in tables}, "Unknown computed jump"
    )
    return units, rows, tables, stack["roots"], code
