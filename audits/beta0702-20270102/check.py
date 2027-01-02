#!/usr/bin/env python3
"""Check the exact main link, startup, helper transformations and XDATA reuse offline."""

import argparse
import json
from pathlib import Path
import sys
from linked import EXPECTED, IMAGE, ROOT, UTIL, digest, load, read, require, short
import foreground_liveness as flow
import foreground_bounds
import ec_contract
import gestures
import helpers
import interrupts
import inventory
import irq_contract
import loops
import macro
import origins
import peripherals
import td_origin
import owned_origin
import caps_rules
import ak820_ci_authorization as authorization
import ak820_main_asm as assembly
import ak820_frozen_order as frozen

sys.path.insert(0, str(ROOT / "tools"))
import build_capability_catalog as catalog
from cpu_inputs import module_sources

SYMBOLS = "aee39a5ce27cf17801c02f4cb56753c7394d6c1f90c5fc7a06fb16fc818714e8"
MEM = "b09ef7acf9027c32478e617f961d1279cc2f6fec25ce5e9383c02060080c6571"
CONFIG = "16b5733f35c2863f6cb7f67c7fc738e83c787fd1755bc2ec6dba10adc19a6435"
COMPILER = "3387975f6c295af8913065804c2f7f8d54a668849237ba98b119ad9b38d27891"


def qualify(build, toolchain):
    """Recombine the actual linked safety components before checking the layout."""
    report = read(build / "configuration-report.json")
    proof = catalog.runtime_proof(build, report, toolchain)
    fields = dict(
        whole_program_stack_qualified=True,
        passed=True,
        stack_bound=169,
        stack_margin=7,
        stack_capacity=176,
        foreground_bound=107,
        pre_main_bound=2,
        main_entry_frame_bound=2,
        irq_bound=60,
        physical_device_commands=0,
        hardware_validated=False,
    )
    require(
        all(proof.get(k) == v for k, v in fields.items()) and not proof["unresolved_roots"],
        "Runtime bounds or qualification changed",
    )
    identity = report["identity"]
    target = build / IMAGE
    require(
        identity["ihx_sha256"] == short.digest(target) == EXPECTED
        and identity["map_sha256"] == short.digest(target.with_suffix(".map"))
        and identity["mem_sha256"] == short.digest(target.with_suffix(".mem")) == MEM
        and authorization.symbols_sha256(target.with_suffix(".map")) == SYMBOLS
        and identity["profile"] == "main"
        and identity["nvm_schema"] == 0x082004
        and identity["compiler_sha256"] == COMPILER
        and identity["configuration_sha256"] == CONFIG
        and len(set(report["configuration"]["optional_features"])) == 17,
        "Wrong main build identity",
    )
    recipe = read(UTIL / "ak820_frozen_order.json")
    require(frozen.verify(build, recipe, toolchain) and recipe["saved_bytes"] == 909, "Short-transfer plan differs")
    return fields, report


def computed(build, units, rows, tables, code, proof, slots, roots, boot):
    edited = origins.edited_sites(build, units, proof)
    spans, checks = gestures.check(rows, tables, code)
    spans.update(origins.lighting(rows, tables, code, slots))
    spans.update(origins.overrides(rows, tables, code))
    spans.update(origins.mode_table(rows, tables, code))
    spans.update(owned_origin.check(rows, tables, code, roots, boot))
    require(
        {0x30C5, 0x30CE, 0x30D2, 0x30D3, 0x30D4, 0x30D6} <= set(boot["reachable"]),
        "Unreachable XSEG initialization",
    )
    for root, contract in roots.items():
        if root != "_main":
            require(
                not any(0x5B85 <= pc < 0x5C19 or 0x5D9F <= pc < 0x5F55 for pc in contract["reachable"]),
                "IRQ enters TD processing",
            )
    spans.update(td_origin.check(rows, tables, code))
    # macro.check pins both halves of the exchange and its 15 iterations.
    a = set(range(0xA36, 0xA45))
    b = set(range(0xCDD, 0xCEC))
    spans.update({0xCCAF: a, 0xCCB6: b, 0xCCB8: b, 0xCCBF: a})
    require(set(spans) == set(edited), "Unaudited indirect site in a replacement")
    for pc, values in spans.items():
        require(
            rows[pc].data in (b"\xe0", b"\xf0")
            and values
            and 0 <= min(values) <= max(values) < 0x1000
            and not values.intersection(range(0xCEC, 0xD0A)),
            f"Computed site {pc:04x} touches the temporary pool",
        )
        require(not values.intersection({0x7E4, 0x7E5, 0xC78}), "Computed access to TD pointer or busy flag")
        require(not values.intersection(b) or pc in (0xCCB6, 0xCCB8), "Unexpected frame access")
    return {
        f"{pc:04x}": dict(site=edited[pc], op=rows[pc].data.hex(), spans=interrupts.intervals(values))
        for pc, values in spans.items()
    }, checks


def analyze(build, toolchain):
    require(__debug__, "The audit requires Python assertions")
    safety, report = qualify(build, toolchain)
    symbols = short.code_symbols((build / IMAGE).with_suffix(".map"))
    units, rows, tables, roots, code = load(build)
    details = assembly.verify(build / IMAGE)
    rc = report["resources"]
    require(
        len(code) == rc["code_bytes"] == 44579
        and rc["xram"]["bytes"] == 3004
        and rc["xram"]["capacity"] == 3008
        and rc["protected_windows_clear"]
        and [r["trailing_free_bytes"] for r in rc["code_windows"]] == [13, 4],
        "Size or memory bounds drifted",
    )
    stack = read(build / "runtime-stack.json")
    boot = read(build / "runtime-safety/startup.json")
    irq = read(build / "runtime-safety/irq/results.json")
    helper = helpers.verify(build, units, symbols, code, tables, stack, boot)
    reports = interrupts.verify(rows, tables, symbols, roots)
    contract = irq_contract.verify(rows, tables, code, details["slots"], irq, safety, reports)
    exchange = macro.check(rows, tables, roots, code)
    counted = loops.validate_counted_loops(code)
    objects = inventory.allocations(build)
    typed = inventory.direct_sites(units, objects)
    steps = inventory.steps(build, units, objects)
    conflicts, proof = flow.model(symbols["_main"], rows, code, tables, roots, objects, typed, steps)
    edits, checks = computed(build, units, rows, tables, code, proof, details["slots"], roots, boot)
    inherited, coverage = foreground_bounds.evidence(
        rows, tables, code, symbols["_main"], roots, proof, edits, contract
    )
    data = {
        "conflicts": conflicts,
        "foreground": proof,
        "interrupts": reports,
        "computed": edits,
        "inherited": inherited,
    }
    summary = {
        k: v for k, v in proof.items() if k not in ("read_sites", "write_sites", "step_inputs", "other_sites")
    }
    summary.update(
        objects=len(objects),
        typed_loads=len(typed),
        shortened_loads=len(steps),
        read_sites=len(proof["read_sites"]),
        write_sites=len(proof["write_sites"]),
        other_sites=len(proof["other_sites"]),
        new_computed_sites=len(edits),
        chord_transitions=checks,
        counted_loops=counted,
        physical_bytes=len({o["target"] for o in conflicts.values()}),
    )
    result = dict(
        format="ak820-main-linked-audit-v1",
        ihx_sha256=EXPECTED,
        symbols_sha256=SYMBOLS,
        mem_sha256=MEM,
        configuration_sha256=CONFIG,
        compiler_sha256=COMPILER,
        schema=0x082004,
        profile="main",
        features=report["configuration"]["optional_features"],
        code_bytes=len(code),
        xram_bytes=rc["xram"]["bytes"],
        runtime=safety,
        instructions=len(rows),
        dispatch=tables,
        helpers=helper,
        macro=exchange,
        assembly=details,
        interrupts=contract,
        peripherals=peripherals.verify(rows, tables, code, roots, rc),
        foreground=summary,
        inherited=coverage,
        caps_word=caps_rules.verify(symbols, code),
        esc_caps=ec_contract.check(rows, tables, code, roots, boot, safety),
        details_sha256={k: digest(v) for k, v in data.items()},
        physical_device_commands=0,
        hardware_validated=False,
        release_approved=False,
    )
    return dict(data, results=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--toolchain", type=Path, default=ROOT / "toolchains/sdcc-4.6.0")
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    require(not out.exists() and not out.is_relative_to(build), "Select a new directory outside the build")
    local = [p.relative_to(ROOT).as_posix() for p in Path(__file__).resolve().parent.glob("*.py")]
    local.append(peripherals.HEADER.relative_to(ROOT).as_posix())
    sources = module_sources(__file__, *local)
    result = analyze(build, args.toolchain.resolve())
    require(sources == module_sources(__file__, *local), "Audit inputs changed during replay")
    result["results"]["source_sha256"] = sources
    out.mkdir(parents=True, exist_ok=False)
    for name, value in result.items():
        (out / (name + ".json")).write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())
    print("Checked", EXPECTED, short.digest(out / "results.json"))


if __name__ == "__main__":
    main()
