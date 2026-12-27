# Independent program review: main

## Exact-tree review record

```json
{
  "format": "ak820-ci-program-review-1",
  "hardware_validated": false,
  "ihx_sha256": "6b21159c2c3fc88475eea40bc872bb8d1a8be7d94a9d5a1d6d3aef48eb7fc64a",
  "physical_device_commands": 0,
  "policy_sha256": "df3e9975ed74528eb35fb11684a58dc2db9353404f51b3344702acb2291fed1a",
  "profile": "main",
  "review_report": "ci/profiles/main/program-review.md#exact-tree-review-record",
  "scope": "Independent AI offline targeted review on 2026-12-27 of the staged beta.6 candidate against f6265019: changed settings and wire routing, Auto Shift ownership and timer source, installer v3 guards, selected tests, documentation, packing and saved qualification evidence. Checked policy, receipt, source and host file hashes and exact IHX and symbol identities; reviewed the correction from tree 6e9f9612 to 66ed127b. Saved runtime evidence bounds foreground at 104, main entry at 2 and interrupts at 60 bytes, totaling 166 of 170; pre-main is bounded at 2 bytes. It assumes disabled interrupts at CRT entry, valid memory, bank-0 ABI, MCS-51 interrupt semantics and a pinned public OEM wrapper, not connected-device identity. GUI and storage evidence use offline models; production v3 settings backup, export, restore and update with transfer remain blocked. This review did not rebuild, rerun regression suites, assemble packages, access a device or validate hardware. CI reproduction, physical behavior and durable storage remain unverified.",
  "status": "passed",
  "symbols_sha256": "fc92a76a4e3d4f71504c1edf4d37280fd111836478d2ed00d4bb54307eaae73a"
}
```
