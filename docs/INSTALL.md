Русский перевод: [Установка](ru/INSTALL.md).

# Installation

The beta.6 candidate has one firmware profile, `main`, with all 17 selectable
modules. It is not a published release. A successful push to a branch or `main`
builds candidate Windows and Linux Python packages and
`AK820-Beta6-Catalog.zip`. The workflow uploads them as the
`ak820-beta6-version-assets` Actions artifact. Open the
[AK820 workflow runs](https://github.com/dvino/ak820/actions/workflows/windows-installer.yml),
select a successful run for the branch, and download that artifact.

The downloaded Actions artifact is an outer ZIP. Extract it first. Its contents
include `AK820-Windows.zip`, `AK820-Linux-x86_64.tar.gz`,
`AK820-Beta6-Catalog.zip`, their `.sha256` files, and `SHA256SUMS`. Verify the
package archive before extracting or running it. On Linux, verify all catalog
contents from the extracted artifact with:

```sh
sha256sum -c SHA256SUMS
```

On Windows, verify the package you intend to use and the companion catalog in
PowerShell:

```powershell
function Test-Sha256($Name) {
    $expected = (Get-Content ".\$Name.sha256" -Raw).Trim().Split()[0]
    $actual = (Get-FileHash ".\$Name" -Algorithm SHA256).Hash
    if ($actual -ne $expected) { throw "SHA256 mismatch for $Name" }
}
Test-Sha256 'AK820-Windows.zip'
Test-Sha256 'AK820-Beta6-Catalog.zip'
```

If a checksum does not match, do not extract or run that file. Download the
Actions artifact again and repeat the check.

Use the installer only with a wired AJAZZ AK820 with the supported VS11K28A
controller and PCB revision. V2, Pro and Max are not supported. The model name
and USB ID `320F:505B` alone do not confirm compatibility. The companion catalog
is read-only and does not authorize firmware or settings writes.

## Windows

Install Python 3.10 or newer. Extract the verified `AK820-Windows.zip`, open
`AK820-Python`, then create and check its local Python environment:

```powershell
cd AK820-Python
.\AK820.cmd setup
.\AK820.cmd verify
```

`setup` installs the package's pinned `hidapi` dependency. The launcher uses
the local environment automatically. `verify` checks the package offline and
does not access USB. `.\AK820.cmd diagnose` lists matching USB interfaces
without opening them.

## Linux

Install Python 3.10 or newer, `python3-venv`, a C compiler, Python development
headers, and `libudev` development files. On Debian or Ubuntu, install
`python3`, `python3-venv`, `python3-dev`, `build-essential`, and `libudev-dev`.
Extract the verified `AK820-Linux-x86_64.tar.gz`, open `AK820-Python`, then run:

```sh
cd AK820-Python
./AK820.sh setup
./AK820.sh verify
```

`setup` creates a local environment and installs the pinned `hidapi`
dependency. `verify` checks the package offline and does not access USB. The
installer needs ordinary user access to the keyboard. If access is denied,
`./AK820.sh udev --install` installs the supplied rules. Do not run the
installer with `sudo`.

## Prepare and install

Before device access, close the OEM configurator, connect one supported
keyboard, prepare alternate input, and provide stable power. `prepare` reads
the OEM ROM and creates a personal recovery session without resetting,
erasing, or flashing the keyboard. Keep the complete session directory private.

The `install` command is a firmware write. It starts only from OEM firmware,
asks for `y` before it reads the fresh full OEM backup, then prepares and
displays the exact candidate image. It asks for the typed confirmation `yes`
before loader entry, erase, write, and restart. Confirm only after checking the
displayed image identity and SHA256 and preparing for the keyboard to stop
responding during the operation.
The installer checks the image readback and keyboard typing afterward. This
does not test persistence after power loss. Stop on any error. Do not retry,
reset, restore, or use a loader recovery route blindly.

Run the commands from `AK820-Python`:

```powershell
.\AK820.cmd prepare
.\AK820.cmd install
```

On Linux, use `./AK820.sh prepare` and `./AK820.sh install`. Each command
creates a separate session. The `install` command prints `Personal recovery
session:` followed by the path to its `permanent-session` directory. Back up
the entire parent directory privately, including `permanent-session` and the
original OEM copy.

## OEM recovery

The recovery command requires the keyboard to already be in its loader. When
the installed application still responds, use Vial Unlock and Bootloader to
enter the loader. Replace `OEM_DIR` below with the path printed by `install`.
It ends in `permanent-session` and contains `images.json`. Enclose the path in
quotes if it contains spaces.

```powershell
.\AK820.cmd recover --session OEM_DIR
```

On Linux, use `./AK820.sh recover --session OEM_DIR`. The command does not send
a reset to enter the loader. Recovery is not guaranteed if the application has
failed. The command displays the exact OEM image and asks for typed `yes`
before erase, write, and restart. Stop if the session, image, or device does
not match the expected OEM recovery.

## Settings backup and update

Live settings backup/export, restore, and update with settings transfer are
not authorized for the beta.6 candidate. The current v3 settings identity and
migration gates are not qualified for live use. Earlier firmware versions are
unsupported as settings sources. Do not run the `backup`, `restore`, or
`update` commands. See [settings backup and restore](SETTINGS-BACKUP.md) for
the current limits.
