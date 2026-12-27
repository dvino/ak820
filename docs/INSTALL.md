Русский перевод: [Установка](ru/INSTALL.md).

# Installation

Beta.7 has one profile, `main`, with all 17 modules. Use the installer only with a wired AJAZZ AK820 with the supported VS11K28A
controller and PCB revision. V2, Pro and Max are not supported. The model
name and USB ID `320F:505B` alone do not confirm compatibility.

## Release packages

For a branch build, follow the [GitHub Actions instructions](#branch-builds-in-github-actions).
After publication, download both files for your system from the release page for
[beta.7](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.7) into the same folder. Check the archive before extracting or
running it.

| System | Python package | Checksum |
| --- | --- | --- |
| Windows | `AK820-Windows.zip` | `AK820-Windows.zip.sha256` |
| Linux x86_64 | `AK820-Linux-x86_64.tar.gz` | `AK820-Linux-x86_64.tar.gz.sha256` |

On Windows, open PowerShell in that folder and run the check.

```powershell
function Test-Sha256($Name) {
    $expected = (Get-Content ".\$Name.sha256" -Raw -ErrorAction Stop).Trim().Split()[0]
    $actual = (Get-FileHash ".\$Name" -Algorithm SHA256 -ErrorAction Stop).Hash
    if ($actual -ne $expected) { throw "SHA256 mismatch for $Name" }
}
Test-Sha256 'AK820-Windows.zip'
```

On Linux, run the following command in the download folder.

```sh
sha256sum -c AK820-Linux-x86_64.tar.gz.sha256
```

If the check fails, stop. Download both files again and repeat the check.
The release `SHA256SUMS` lists the other 15 files uploaded by the workflow.
You only need the matching `.sha256` file to check a single archive.

If a companion catalog is provided, its archive has a matching `.sha256` file.
A release catalog must identify the exact `main` image. It does not authorize
settings writes or confirm hardware behavior.

## Branch builds in GitHub Actions

For a branch build, open its completed successful
[workflow run](https://github.com/dvino/ak820/actions/workflows/windows-installer.yml)
and download `ak820-beta7-version-assets` if that artifact is available.
Extract the outer ZIP first. Check the inner archive as described above.
The branch catalog is read-only.

The artifact has a separate `SHA256SUMS` for the catalog contents and
archives. It excludes the outer ZIP and the `.sha256` files. On Linux,
verify the whole extracted artifact from its folder.

```sh
sha256sum -c SHA256SUMS
```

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
keyboard, prepare alternate input, and provide stable power. The optional
`prepare` command reads the OEM ROM and creates a personal recovery session
without resetting, erasing, or writing the keyboard. Keep the complete session
directory private. It does not replace the fresh backup made by `install`.

The `install` command writes the image. It starts only from OEM firmware and
asks for `y` before reading and saving a fresh full OEM ROM. It then prepares
and displays the exact image. After selecting **Update**, make a fresh
three-second hold of Esc and left Control to confirm that displayed image.
The installer then unlocks the keyboard, enters its loader, writes once and
verifies the image. Cancel before erase if the displayed identity or SHA256 is
not the expected one. Prepare for the keyboard to stop responding during the
operation.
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
blocked for v3 and v4 settings, including NVM schema `0x082004`. Earlier
firmware versions are unsupported as settings sources. No backward migration
or cross-version transfer is supported. Do not run the `backup`, `restore`, or
`update` commands. See [settings backup and restore](SETTINGS-BACKUP.md).
The same guide is in `docs/SETTINGS-BACKUP.md` in the extracted package.
