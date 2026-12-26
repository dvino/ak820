# Independent program review: main

## Exact-tree review record

```json
{
  "format": "ak820-ci-program-review-1",
  "hardware_validated": false,
  "ihx_sha256": "ee78b0a7cc173d2d85231ea64975a5c0830dd36b6fc5bd0d33a0af30936fcda9",
  "physical_device_commands": 0,
  "policy_sha256": "5ea82da37dd56ae9ca51db287f61368a5ba0062f3c2ab0f1c062991444a69304",
  "profile": "main",
  "review_report": "ci/profiles/main/program-review.md#exact-tree-review-record",
  "scope": "Independent AI offline review on 2026-12-26 of the staged beta.6 policy and targeted source, documentation and retained evidence, with prior targeted independent reviews as context. Recomputed the policy and IHX digests and ran the staged-byte policy verifier, which checked source, host, linked image, symbols, runtime and qualification bindings. Inspected runtime combination contracts, current-only settings policy and v3 production guards, catalogs and stated user limits. The retained exact-image analysis reports 162 of 171 stack bytes, including startup and all three enabled interrupt sources; it assumes the pinned public OEM wrapper and specified ABI and startup conditions. This reviewer did not rebuild, rerun the regression suites, assemble release packages, access a device or validate hardware. Recorded host and CPU models do not establish physical behavior or durable storage. Live v3 backup, export, restore and update with settings transfer remain blocked. Committed-tree and CI reproduction, final packages, physical behavior and installation remain unverified. This record is not human review or authorization for device operations.",
  "status": "passed",
  "symbols_sha256": "c2124aab7b31239dbd52bd3e5c47ca74772a4309c0abc332a775db8bd8ef2cd5"
}
```
