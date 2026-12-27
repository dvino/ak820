# Independent program review: main

## Exact-tree review record

```json
{
  "format": "ak820-ci-program-review-1",
  "hardware_validated": false,
  "ihx_sha256": "f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786",
  "physical_device_commands": 0,
  "policy_sha256": "d0f49d94684c6dbccb920ecd871f7734eaad48401483a35c80e9a77c30b27dee",
  "profile": "main",
  "review_report": "ci/profiles/main/program-review.md#exact-tree-review-record",
  "scope": "Independent offline AI reviews on 2026-12-27 covered the beta.7 changes from fbcf381a. Targeted checks included Alt Repeat, the 16-event queue, encoder and mouse ownership, Key Override failure handling, installer guards, guides and linked ABI. Inspection of the linked code and all three interrupt sources supports 105 foreground bytes plus 2 at main entry and 60 for interrupts, or 167 of 176 bytes. Pre-main uses 2 bytes. Assumptions include valid memory accesses, bank 0, interrupts disabled at CRT entry, MCS-51 interrupt behavior and a pinned wrapper fixture. Separate reviews checked the 36 base and 74 profile suite evidence, the source, safety and packing bindings and the exact IHX and symbol identities. After the initial policy review of a8d6e8e8, both status guides were corrected to identify evidence by IHX and the policy was regenerated. These scoped reviews support CI reproduction. They do not validate physical hardware, native installation or settings transfer. Live v4 settings transfer remains blocked.",
  "status": "passed",
  "symbols_sha256": "809f349e1a856bcf9de7df5ef0d4f15be866e1f2be837c2809739775c271a5da"
}
```
