# Independent program review: main

## Exact-tree review record

```json
{
  "format": "ak820-ci-program-review-1",
  "hardware_validated": false,
  "ihx_sha256": "1c289ce673cd97d89cdb0bc6bf83ada4c0a96edc8c90988f5edf7174e3152f2f",
  "physical_device_commands": 0,
  "policy_sha256": "c60fb4e9117f942d2463399772496283e7b9ceb90273a60dfbdf4053e3ce7904",
  "profile": "main",
  "review_report": "ci/profiles/main/program-review.md#exact-tree-review-record",
  "scope": "Independent AI offline review on 2026-12-26 of the staged beta.6 candidate against d22a80ae, including targeted changed firmware, feature defaults, settings guards, release documentation, package receipt and qualification evidence. The staged-byte verifier passed for the exact qual16d main image, binding source and host files, policy, packing receipt, image, symbols and runtime witnesses. Independently checked policy and receipt hashes and IHX identity. The runtime evidence combines 104 foreground, 2 main-entry and 60 interrupt bytes: 166 of 171; startup before main is bounded at 2 bytes. The result assumes disabled interrupts at CRT entry, valid memory, the specified bank-0 ABI and the pinned public OEM wrapper, not a connected-device identity. The three IRQ sources are covered under the stated MCS-51 nesting model. The settings transition evidence is offline and current-image only; production v3 backup, export, restore and update with transfer remain blocked. Prior independent findings and corrections are recorded in docs/REVIEW.md. This review did not rebuild, rerun regression suites, assemble packages, access a device or validate hardware; CI and committed-tree reproduction, physical behavior and durable storage remain unverified. This AI review is not human approval or authorization for device operations.",
  "status": "passed",
  "symbols_sha256": "197de6ddb193a3d43bcaa188ab3bcb00c8f443de341e762610d3b6e4375be62b"
}
```
