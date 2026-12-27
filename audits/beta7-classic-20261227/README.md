# AK820 beta.7 offline evidence

The [main build](configuration-report.json) and the separate [Vial 0.7.5
replay](gui-classic.json) use IHX SHA256
`f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786`.
The two linker maps differ only in the checkout and build directory names.
The build report records qualification before the separate policy review.

The editor sent 1,836 requests to the host fixture. The C52 replay checked
each reply and the settings state. It recorded 68 changes and 951 modeled
flash commands. Import covers the settings section of a layout. No physical
keyboard, desktop USB transport or actual flash was involved.

| Check | Cases | Report |
| --- | ---: | --- |
| Input, including a 16-event queue | 81 | [Input](classic-input.json) |
| Settings and storage faults | 18 | [Storage](classic-storage.json) |
| Key Overrides | 15 | [Overrides](ak820_key_overrides.json) |
| Mouse Keys | 49 | [Mouse](mouse-keys.json) |
| Alt Repeat | 17 | [Repeat](alt-repeat.json) |

The [cycle comparison](latency.tsv) uses the matching helpers for each
image. The [stream model](stream.json) checks delivery under bounded USB
backpressure and final release after longer stalls. See the [timing
limits](../../docs/INPUT-TIMING.md).

The host tools ran 422 tests with one skip for a separate historical pointer
profile. The [installer run](../beta7-proof-settings-20261227/settings-tests.log)
ran 249 tests without skips. The [packaging check](../beta7-proof-policy-20261227/packing-preflight.json)
used local OEM references. Only the exact current synthetic settings fixture
was used for the [transition model](../beta7-proof-policy-20261227/transition-preflight.json).
These checks do not authorize a live settings transfer.

Independent reviews covered changed input and storage paths, the 8051 calling
convention and interrupt bounds, installer and protocol guards, and the
English and Russian guides. [Findings and corrections](../../docs/REVIEW.md)
include the stuck override and shared mouse actions. The Combo oracle now
accepts bare mouse actions. The packet fixture uses the current override
source variable. Package links to technical reports use the repository.
The [profile policy](../../ci/profiles/main/release-policy.json) is the
input for CI. Its top-level copies in `ci` describe the same single profile.
