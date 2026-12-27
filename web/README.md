Русский перевод: [AK820 Web](docs/ru/README.md).

# Firmware contracts for AK Configurator

Application source and current planning are maintained in [AK Configurator](https://github.com/dvino/ak-configurator). The imported Entropy source still needs adaptation for AK820. Beta.7 uses schema `0x082004` and settings version 4. Live settings backup, export, update transfer and restore remain blocked. The repository and branch builds provide read-only catalogs. For beta.7, require the published [v0.6.0-beta.7](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.7) catalog and explicit installation authorization for the exact `main` image. If either is missing, block installation.

This directory supplies firmware image data, bilingual descriptions and protocol contracts. It does not provide a writable companion. The requirements and plan below describe future integration work; application development is tracked in the separate repository. Start with the [firmware handoff](docs/FIRMWARE-HANDOFF.md).

- [Requirements](docs/REQUIREMENTS.md): behavior and acceptance criteria.
- [Capability catalog](docs/CAPABILITY-CATALOG.md): generate and validate local image data.
- [OS indicator protocol](docs/OS-INDICATOR-PROTOCOL.md): FD02 contract for the firmware module.
- [Implementation plan](docs/PLAN.md): stages, dependencies and completion checks.
- [Status and review](docs/REVIEW.md): source references, completed checks and limits.

Firmware installation instructions remain in the project
[installation guide](../docs/INSTALL.md).
