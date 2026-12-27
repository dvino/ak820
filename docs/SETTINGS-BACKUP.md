Русский перевод: [Сохранение настроек](ru/SETTINGS-BACKUP.md).

# Settings backup and restore

Beta.6 has one profile, `main`. The installer blocks backup, export, restore
and update with transfer for version 3 settings. Its `backup`, `restore`
and `update` commands stop before contacting a device for this image.
Earlier versions are unsupported as settings sources.

If a later version allows transfer, updating will require a fresh settings
backup and exact source and target image checks. After selecting Update,
confirm the displayed image with a new three-second hold of Esc and left
Control. Cancellation is available before erase. A timeout, transport failure
or readback mismatch stops the operation without an automatic retry, restore
or reset.

## OEM recovery data

The initial OEM install reads and saves a fresh full OEM ROM in a personal
installation session before it prepares the candidate image. Keep the complete
session directory private and separate from the Python package. It is the
recovery source for the matching keyboard. Do not use settings export or a
settings backup as a replacement for these OEM files.

See [installation and OEM recovery](INSTALL.md#oem-recovery) for the package
setup, install confirmation, and recovery steps. Recovery requires the
keyboard to already be in its loader and is not guaranteed if the installed
application has failed.

## Exact image identity

The offline settings check accepts only the exact beta.6 image as a source.
Earlier images are unsupported. Live v3 backup, export, restore and update
with settings transfer remain blocked even for a matching image.

The catalog in the tagged release lists the image for installation. It does
not authorize settings writes or establish that a restore works on hardware.
