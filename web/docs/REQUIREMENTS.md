Русский перевод: [Требования](ru/REQUIREMENTS.md).

# AK820 Web Requirements

**Status:** agreed requirements for future work

**Version:** 0.2

**Date:** 2026-10-24

This document describes requirements for the AK820 web prototype. The native AK Configurator is a separate project at https://github.com/dvino/ak-configurator; this prototype is not its release installer. It does not confirm implementation or authorize physical keyboard operations. Current source, built artifacts, installed firmware and proposed web behavior remain separate. The 0.7.0-beta.2 pilot has one `main` image with all 17 modules, schema `0x082004` and QS v4. Its exact IHX SHA256 is `e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661`. This is a pilot identity, with no claim of publication or physical validation. Its firmware-only public package contains `firmware-bundle.zip`, `firmware-matrix.json`, `capability-catalog.json`, `release-catalog.json` and `SHA256SUMS`; it has no standalone installer. Manual commands are documented in [MANUAL.md](../../docs/MANUAL.md). An OEM backup is optional and is not required for first installation or updates. The 0.7.0-beta.1 published-catalog authorization rule is historical and does not approve beta.2. Live v4 settings transfer remains blocked. Settings sources and targets are limited to the exact current image.

Requirements for the web prototype are marked **Web**; requirements for the separate native AK Configurator are marked **Desktop** and do not describe branches or future work in this repository. Each acceptance criterion is checked against the exact target image and stated keyboard model.

## 1. Goal and scope

**AKW-001 · Web.** Users can configure a supported keyboard and install firmware directly from the website. A separate installer does not replace browser-based flashing. The first version includes all user-facing firmware features already implemented: layers, key and encoder mappings, macros, Combo, lighting, and other supported settings.

**Acceptance:** all user settings and mappings for supported features are available in the editor. Actions that cannot be configured and relevant limits are described in the help. A build or release is blocked if a user-facing feature implemented in the firmware is missing from the editor and help.

**AKW-002 · Web.** The current target is the wired AK820 keyboard with the VS11K28A controller in explicitly confirmed revisions. Other project-owned models may be added later after separate checks. A general Vial/QMK editor, bootloader replacement, and writes to protected areas outside the permitted image are out of scope.

**Acceptance:** flashing is available only for the listed model and a confirmed revision. An unknown device or protected area blocks the write and explains why.

**AKW-003 · Web/Desktop.** The current release configuration has one selectable `main` image containing all 17 selectable modules. Do not present historical source profiles as release choices. Candidate catalog data is read-only and does not authorize device writes. A package is available for download or installation only after its exact image has passed the required checks and release approval. Users cannot compile an image on demand.

**Acceptance.** The package matrix lists only `main`. It shows enabled features and the size measured during the build. Only an independently checked and approved image can be offered for installation.

**AKW-004 · Foundation.** Compare Pipette and Entropy before choosing a foundation. Entropy is the first candidate for testing a shared Rust interface on desktop and in WebAssembly; Pipette is the fallback with a ready web version. Vialite remains an alternative. No fork has been selected.

**Acceptance:** the decision is based on a working end-to-end prototype, feature coverage, maintenance, licensing, and the amount of change required. WebAssembly support alone does not count as a ready web version.

**AKW-005 · Interface.** Keep the selected foundation's interface and prioritize feature completeness. Redesign the interface separately. All features and help are available in Russian and English.

**Acceptance:** switching RU/EN changes all user-facing labels and help, and the selection is remembered. On first launch, the browser language sets the language.

## 2. Connection and firmware capabilities

**AKW-010 · Web.** The website uses a desktop Chromium browser with WebHID for direct connection. If the API is unavailable, the site explains the requirement; help remains available. The native AK Configurator is a separate project; this requirement covers the web prototype only.

**Acceptance:** the supported browser, missing WebHID, and access denial are checked. None of these failures starts a write.

**AKW-011 · Web.** The user selects a device. Reconnection is automatic only when permission is saved and the match is unambiguous; otherwise, the site asks the user to select a device. Selecting again after entering the bootloader is allowed. An ambiguous device receives no write commands.

**Acceptance:** identity and permission are checked before each write operation. If there is any doubt, the operation is blocked.

**AKW-012 · Web.** Capabilities are determined from the exact installed image. Features for missing modules are hidden. A new feature in an already enabled module is marked “Available after update” and has an update button. A release's capabilities are not attributed to an older or custom build.

**Acceptance:** the interface, help, and available actions match the catalog entry for the current image. Unknown firmware blocks setting changes; unknown capabilities in a custom build also block the editor.

**AKW-013 · Web.** Only one configurator tab can use the device at a time. Other tabs say that it is busy. If Vial or another application blocks the connection, the site explains why and suggests closing it; the user retries the connection with a button.

**Acceptance:** a busy device receives no parallel commands, and retries do not happen automatically.

**AKW-014 · Web/Desktop.** A disconnect during an operation stops it. After reconnection, the state is checked again. Erase, write, and flash operations are never retried automatically.

**Acceptance:** after a disconnect, the interface does not show success or continue without a new check and confirmation.

## 3. Settings and help

**AKW-020 · Web/Desktop.** A setting change is applied immediately, then read back and compared with the expected value. An error or mismatch stops further changes. “Read settings again” shows the actual state; editing is available after a successful read. Writes are not retried automatically.

**Acceptance:** successful readback, an error, timeout, readback mismatch, and a second manual read are checked.

**AKW-021 · Web/Desktop.** Users can undo the last key or encoder mapping (both directions and the press action), restore the previous lighting, reset the current firmware's settings with confirmation and a prior backup, and test keypresses received by the page without writing to firmware.

**Acceptance:** an undone mapping is read back. The test clearly explains that the browser intercepts some key combinations and that the test does not prove all physical keys or both encoder directions work.

**AKW-022 · Web/Desktop.** A setting's ⓘ icon shows a short tooltip on hover; clicking it opens the related help section. Tooltips are keyboard-accessible. Help explains actions, examples, and module limits.

**Acceptance:** every visible feature has current help. Missing QMK Settings is not described as a connection error; support for NKRO reports is not described as NKRO control; temporary RGB state in RAM is not described as a saved setting.

**AKW-023 · Web.** After the first load, the site can use settings, local backups, and saved help offline. New releases are downloaded from the network; firmware can be selected from a local file.

**Acceptance:** after caching, the editor and help open offline. Availability of a new release offline is not promised.

## 4. Releases and image compatibility

**AKW-030 · Web/Desktop.** Release, feature, help, and change description data come from published project materials. By default, the latest stable, non-revoked release is offered. Pre-releases appear behind a separate checkbox; if there is no stable release yet, installing a pre-release requires that checkbox to be enabled. Checking for an update does not start installation.

**Acceptance:** user-visible changes and their effect on settings are shown separately before installation. Installation starts only after a user action.

**AKW-031 · Web/Desktop.** Earlier non-revoked versions are available, with settings compatibility checked. A known revoked file is blocked even when selected manually. When online, the site reports if the installed version has been revoked. Offline, it uses the latest saved information, and a later revocation may be unknown.

**Acceptance:** a revoked file cannot be installed. Offline status is not presented as a current revocation check.

**AKW-032 · Web/Desktop.** A custom build is accepted only in the project format. The format, model, addresses, checksums, and protected areas are checked. A damaged, incompatible, or unverifiable file is blocked without a way to bypass the block. A warning that the project has not checked a build does not replace these checks or make the build official.

**Acceptance:** the exact selected file is checked; information about its features and settings applies to that file. If settings are incompatible, the user is offered a backup and default values.

**AKW-033 · Web/Desktop.** All files needed for flashing are fully downloaded and checked before erase. No internet connection is needed to finish afterward. IHX, CODE, full ROM, and package hashes remain separate values; IHX is not presented as a ready ROM.

**Acceptance:** before erase begins, the actual bytes, target image, and required files are checked. Losing the network after that point does not prevent completion.

**AKW-034 · Catalog.** The editor, help, backup checks, compatibility checks, and release process use one catalog. It contains the bilingual feature-description registry, the single selectable `main` image with all 17 modules, and a catalog of exact images with model, confirmed revision, settings schema, enabled features, measured resources, compatible transitions, release status, and file hashes. Stability, project verification, and revocation are separate properties.

**Acceptance:** CI checks the catalog against release files. The latest version is selected with pre-releases taken into account, not only from the moving `releases/latest` link. A manifest asserts identity but does not replace checking the actual CODE.

## 5. Settings backups and OEM firmware

**AKW-040 · Web/Desktop.** Future website and application work may use one backup format containing supported, saveable settings: key and encoder mappings, macros, Combo, lighting, and required extensions. RAM-only state is not described as saveable. The file records the format version, source image, and data needed to check compatibility.

**Acceptance:** before applying, the file is checked for format, ranges, mappings, and compatibility. Incompatibility is explained along with the required version.

**AKW-041 · Web/Desktop.** A backup can be downloaded, imported from a local file, viewed, restored, or deleted. Before import, the changes are summarized and the current state is backed up. “Undo settings import” restores the previous configuration and checks the result. Optional automatic backups made before firmware installation, reset, or import are shown with their date and reason. A backup failure does not block first installation or firmware updates.

**Acceptance.** Import or reset stops before writing if its required backup cannot be read, verified or saved. The user sees the error and retains the original data. Selecting defaults still requires a verified settings backup for those operations.

**AKW-042 · Web/Desktop.** A future update flow may offer a settings backup before an update, then restore and check it afterward when compatible. The backup is optional and its absence does not block first installation or updates. The “Start with default settings” checkbox disables restoration. When returning from OEM firmware, the user is offered a compatible saved backup or default values.

**Acceptance:** a restoration failure is shown separately from the firmware result; the original backup remains available.

**AKW-043 · Web.** Initial installation from OEM firmware is separate. Live v4 settings transfer remains blocked. A fresh device read and validation are required before preparing an image, but an OEM backup file is optional and is not a prerequisite for first installation or updates. The site may save a local recovery copy and offer a separate download. Preserve any existing copy during updates. Before deleting it, offer a download and request separate confirmation.

**Acceptance:** an unverified OEM file cannot be used for rollback. If the browser copy is missing, the selected file is opened and checked before use. The user is told that local browser data may be lost.

**AKW-044 · Web/Desktop.** A prior factory archive is optional for initial installation. The packer must check a fresh device read. A failed read, verification or image preparation stops the operation with a specific reason. ROM and recovery data stay local.

**Acceptance:** all required device-specific data and protected areas are checked before writing; an archived file does not replace these checks.

## 6. Firmware installation and OEM rollback

**AKW-050 · Web.** The complete first-version workflow runs on the website. A separate installer does not satisfy this requirement. Browser flashing is not considered ready unless a safe path through the factory bootloader has been confirmed.

**AKW-051 · Web/Desktop.** Before writing, select an image and check the device, compatibility, revocation status, and files; optionally prepare a backup and prepare the final image; show the operation contents and effect on settings. After files are downloaded and checked, warn the user to keep power stable and not disconnect the keyboard. Recheck the device and pause the helper before erase. After writing, reconnect, check installed contents, restore selected settings, and read them back.

**Acceptance:** success is shown only after checking the image and selected settings. A bootloader checksum alone does not prove successful installation.

**AKW-052 · Confirmation.** For an update, select the image and click Update. Then start a fresh three-second hold of Esc and left Ctrl. The interface shows progress. If the installed image cannot verify this hold, the update is unavailable. Initial installation from OEM firmware has its own confirmation with the Start installation button.

**Acceptance.** The hold confirms the displayed image and planned settings changes. A different image or plan requires fresh confirmation. An earlier unlock, a button click, typed input, a separate Vial session or manual bootloader entry cannot replace the hold for an update.

**AKW-053 · Web/Desktop.** The operation can be cancelled before erase. Cancellation is unavailable after erase starts. On timeout, disconnect, storage error, or readback mismatch, the operation stops: no blind restore, automatic retry, reset, or continuation. The web page warns against closing or reloading; the application blocks ordinary closing until the operation ends.

**Acceptance:** each failure leaves the state clearly unknown or failed and never shows success. A new action is possible only after checking the state and obtaining any required confirmation.

**AKW-054 · Web/Desktop.** OEM rollback uses a factory dump saved in the browser or selected manually. Its ownership by the connected keyboard must be confirmed; the filename and VID/PID are not enough. Only permitted areas are written; the bootloader is not overwritten and project firmware settings are not applied. Project settings backups are kept.

**Acceptance:** rollback is blocked unless dump ownership is proven; success is checked after reconnection.

## 7. Standalone application and system helper

**AKW-060 · Desktop.** Native AK Configurator is maintained separately at https://github.com/dvino/ak-configurator. Its platforms, packaging and release are outside this web prototype's scope. This prototype is not a release installer for that application or the beta.2 firmware package.

**Acceptance:** build, USB connection, memory use, startup speed, and required features are confirmed separately for each target OS; a build on one OS does not confirm the others.

**AKW-061 · Desktop.** Application updates are offered separately and started only by the user; they do not start firmware flashing and preserve helper settings. If new firmware needs a newer configurator, offer the application update first. A compatible bundled firmware remains available offline.

**Acceptance:** an application update sends no commands to the keyboard.

**AKW-062 · Desktop.** A small helper runs in the background. The full interface is created when opened and released when closed. The layout helper shows the active window's system keyboard layout, including when different applications use different layouts. The helper and its autostart can be enabled or disabled.

**Acceptance:** helper settings (layout mappings, enabled state, and autostart) are stored separately from the keyboard and survive its firmware reset or update.

**AKW-063 · Desktop/Firmware.** Users map system keyboard layouts to three OS indicator states: off, on, and slow breathing. One state may be assigned to several layouts. The helper sends the state; firmware performs the breathing effect. The target is OS, separate from C and W. The optional Mac/PC module supplies the normal OS state: on in Mac mode, off in PC mode. If the helper stops, the connection is lost, or the layout cannot be determined, firmware returns OS to its normal behavior; the menu shows the reason.

**Acceptance:** all three states, connection loss, and an unknown layout are checked. The helper periodically confirms that it is connected.

**AKW-064 · Desktop.** The helper pauses device access while firmware is flashed or rolled back from the application or website. After the operation is checked, it resumes indication. After an ordinary USB reconnection, it resumes without opening the configurator.

**Acceptance:** while an operation is in progress, the helper does not compete for the device or send commands.

## 8. Privacy and diagnostics

**AKW-070 · Web/Desktop.** There is no analytics, telemetry, hidden collection, or automatic error reporting. Settings, macros, and backups stay local by default; core features do not require an account or cloud service. Optional cloud features are off by default and enabled only by an explicit choice after explaining their purpose, recipient, and data. OEM ROM and recovery session data are never sent to the cloud.

**Acceptance:** no data is sent unless a feature is enabled. Each connected provider is checked separately for its terms and data handling. Encryption and provider security are not promised before verification.

**AKW-071 · Web/Desktop.** Without cloud features, network access is used for releases, the catalog, help, and application updates. The application contains no GitHub tokens. Downloads are checked; arbitrary HTML is not executed, and external links are not treated as firmware sources without project rules. A hash from the same source detects corruption but not compromise of that source.

**Acceptance:** incoming files and the absence of client-side secrets are checked; published firmware is tied to a verified catalog.

**AKW-072 · Web/Desktop.** An error gives a short reason and lets the user download a technical report with versions, operation stage, checks, and details. The report contains no macros, keyboard layout, factory dump, tokens, or personal paths. An issue link opens for manual submission; the site does not publish anything.

**Acceptance:** the report is checked for the listed data; submission requires a separate user action.

## 9. Checks, CI, and release

**AKW-080 · CI.** A feature ships with configurator support and help. CI checks consistency among the catalog, files, documentation, commands, final image memory use, backups and compatibility, revocations, transport errors, and packaging. A packer port requires bit-for-bit comparisons on identical inputs and matching failures on invalid data.

**Acceptance:** inconsistencies block release. A feature is not ready until the configurator and help are ready. Memory checks use complete final images, not estimates of feature costs in the interface.

**AKW-081 · Checks.** Static checks, builds, CPU/host models, protocol checks, and device tests are tracked separately. Host tests do not prove bootloader behavior, physical input, durable storage, or both encoder directions. Default test commands are offline or read-only; changing settings requires an explicit run option and separate authorization. A timeout, storage error, or bad readback is a failure that stops the operation, with no blind restore, retry, or reset.

**Acceptance:** reports name skipped checks and physical behavior the tests did not confirm. No CI result is presented as a device test. Readback errors are reported as a mismatch between expected and actual values.

**AKW-082 · Check before choosing a foundation.** Compare current source, artifacts, and documentation; check the license and origin of code to be ported. For Entropy, test one end-to-end browser operation using a recorded device response, the AK820 editor, and readback through a fake transport. For Pipette, check a Pages build, full feature coverage, and comparable errors. Check WebHID, the loader, and OEM separately; entering the loader, reset, erase, and writes on a physical device require separate authorization.

**Acceptance:** the prototype confirms a working operation, not only that the interface launches. Record the source commit, licenses, feature gaps, and untested conditions.

**AKW-083 · Release.** Before a commit, obtain an independent review of code, documentation, and verification evidence. Close findings and recheck substantive fixes. The beta.2 firmware package contains only `firmware-bundle.zip`, `firmware-matrix.json`, `capability-catalog.json`, `release-catalog.json` and `SHA256SUMS`. Do not add standalone firmware installers. Keep manual installation commands in `docs/MANUAL.md`. The native AK Configurator is a separate project at https://github.com/dvino/ak-configurator; this web prototype is not its release installer.

**Acceptance:** manual instructions match the actual package and commands. The site offers a button to reload an updated version. It does not reload the page during a write, firmware installation, or rollback.

**AKW-084 · Hosting.** Website source is in `web/` in the shared repository. Web development uses the `web-dev` branch; GitHub Actions builds and publishes the site to GitHub Pages. Built files do not need to be copied manually to a separate branch.

Native AK Configurator development and release are maintained in the separate https://github.com/dvino/ak-configurator project. This repository's branches and Pages workflow apply to the web prototype only.

**Acceptance:** CI checks site, firmware, and help compatibility before publication.

Release checks follow the requirements above and the [work plan](PLAN.md). They cover successful operations and safe stops for a damaged file, failed optional backup read or save, wrong device, incompatible settings, revocation, timeout and readback mismatch. Separate cases cover initial installation without a pre-existing OEM backup, selecting defaults when a settings backup exists and rejecting an unsuitable recovery file. The site and application show only capabilities confirmed for the exact model and image.
