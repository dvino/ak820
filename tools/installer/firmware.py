#!/usr/bin/env python3
"""Source-only AK820 firmware commands. No HID access on import or verify."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import signal
import struct
import sys
import time
import zipfile

import ak820 as host
from ak820 import diagnostic, packer as pack, require, sha, transport
import settings_backup as settings


# These two permanent releases use the same schema and read-only FD00/FD01 contract.
PREVIOUS_CODE = '653a3e11c7df702fe675c20e0b6f3240b8e215ceb5851f3fd543b6d719164f26'
CURRENT_CODE = '796167e876d67ac3a0f378210977e737548b101b39c905fba023bf669c2de91b'
RESET_PAYLOAD = '48771df54503b3611dbea396d5b702b1c03b8a121dab3d8f0d65eae741906759'
SOURCES = {PREVIOUS_CODE: 'v0.7.0-beta.1', CURRENT_CODE: 'v0.7.0-beta.2'}
PREFIX = 'profiles/main/'


@dataclass(frozen=True)
class Firmware:
    path: Path
    digest: str
    ihx: bytes
    map_bytes: bytes

    def unchanged(self):
        require(sha(self.path.read_bytes()) == self.digest, 'The selected firmware archive changed')

    def payload(self, live, native):
        data = pack.parse_ihex_bytes(self.ihx)
        symbols = pack.parse_symbols_bytes(self.map_bytes)
        nvm = pack.factory_nvm(data, self.map_bytes)
        if native:
            payload = pack.pack(data, symbols, live, nvm, False)
        else:
            payload = pack.pack_update(data, symbols, live, nvm, SOURCES)
        info = pack.verify_payload(payload)
        require(not info['trial'] and info['sha256'] == RESET_PAYLOAD
                and sha(payload[:pack.CODE_END - pack.APP_START]) == CURRENT_CODE,
                'Packed image does not match the approved permanent image and factory settings')
        return payload


def verify_bundle(path: Path) -> Firmware:
    """Check release approval against the tagged source tree without extracting the ZIP."""
    raw = path.read_bytes()
    expected = host.REQUIRED_FILES | host.CI_EXTRA_FILES | {
        host.REPRODUCTION_BUILDER, 'approved-release.json', 'installer-release.json'}
    catalog = (host.ROOT / 'tools/installer/profile-catalog.json').read_bytes()
    host._profile_catalog_bytes(catalog)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        require(len(members) == len(expected) and {entry.filename for entry in members}
                == {PREFIX + name for name in expected}, 'Unexpected firmware archive contents')
        require(sum(entry.file_size for entry in members) <= 64 * 1024 * 1024, 'Oversized firmware archive')
        folder = zipfile.Path(archive, at=PREFIX)
        snapshot = host._release_snapshot(folder, folder / 'approved-release.json',
                                          approved=True, catalog_bytes=catalog)
    files = snapshot.files
    policy = host.ROOT / 'ci/profiles/main'
    for name, local in (('reviews/program-policy.json', 'release-policy.json'),
                        ('reviews/program-review.md', 'program-review.md'),
                        ('reports/packing-validation.json', 'packing-validation.json')):
        require(files[name] == (policy / local).read_bytes(), 'The firmware and source releases differ: ' + name)
    require(snapshot.manifest.get('install_modes') == ['permanent', 'trial'],
            'This firmware has no permanent installation approval')
    config = json.loads(files['reports/build-report.json'])['configuration']
    require(config == host.ak820_profiles.configuration('main') and config['nvm_schema'] == pack.EXTENSION_BUILD_ID,
            'Expected the reviewed Main configuration')
    data = json.loads(snapshot.host_files['tools/installer/settings-catalog.json'])
    ihx = files['firmware/application.ihx']
    images = settings._catalog_images(data)
    require(set(images) == {settings.BETA2_ACTIONS_IHX} and sha(ihx) == settings.BETA2_ACTIONS_IHX,
            'Firmware and settings image identities differ')
    identity = images[sha(ihx)]
    require(identity['code_sha256'] == CURRENT_CODE and identity['definition_sha256'] ==
            sha(settings.canonical(json.loads(files['reference/vial.json']))),
            'Wrong Main program or keyboard definition')
    return Firmware(path, sha(raw), ihx, files['firmware/application.map'])


class Console:
    """Keep the live image in RAM. Writing a backup is a separate command."""
    folder = None

    @staticmethod
    def record(event, **fields):
        if event in ('command_accepted', 'transferred'):
            print(event, *fields.values(), flush=True)


def read_rom(app):
    rom = app.rom(0, 65536)
    require(len(rom) == 65536, 'Incomplete ROM read')
    return rom


def snapshot_oem(app):
    require(app.native, 'Expected the wired OEM application')
    rom = read_rom(app)
    pack.validate_native(rom)
    require(app.rom(0xA000, 0x3380) == rom[0xA000:0xD380], 'OEM settings changed during capture')
    return rom


def save_oem(hid, destination):
    """Produce a recovery session that can be used without the Vial firmware bundle."""
    require(not destination.exists() and not destination.is_symlink(), 'Choose a new backup directory')
    selected = host.require_state(hid, 'OEM_APP')
    app = transport.Application(selected)
    try:
        rom = snapshot_oem(app)
        require(read_rom(app) == rom, 'OEM image changed between reads')
    finally:
        app.close()
    host.require_state(hid, 'OEM_APP', selected['path'])
    recovery = rom[pack.APP_START:pack.APP_END]
    destination.mkdir(mode=0o700, exist_ok=False)
    (destination / 'before-full-rom.bin').write_bytes(rom)
    (destination / 'restore-native.bin').write_bytes(recovery)
    host.json_write(destination / 'images.json', {
        'backup_sha256': sha(rom), 'images': {
            'restore-native.bin': {'size': len(recovery), 'sha256': sha(recovery)}}})
    host.require_operation_recovery(destination, rom)
    print('OEM recovery folder:', destination)
    print('Full OEM ROM SHA256:', sha(rom))


def check_status(app):
    value = diagnostic.decode_status(app.raw(bytes((0xFD, 1)) + bytes(30)))
    require(not value['storage_failed'] and value['first_failure_stage'] == 0
            and not value['page_dirty'] and value['batch_depth'] == 0
            and not value['vial_unlock_in_progress'], 'Storage fault, busy storage or active unlock')


def snapshot_vial(app):
    require(not app.native, 'Expected a running AK820 Vial application')
    rom = read_rom(app)
    pack.validate_update_source(rom, SOURCES)
    check_status(app)
    require(app.raw(b'\x01' + bytes(31))[:3] == b'\x01\x00\x09', 'Unexpected VIA version')
    ident = app.raw(b'\xfe\x00' + bytes(30))
    require(ident[:13] == b'\x06\x00\x00\x00' + bytes.fromhex(settings.UID) + b'\x01',
            'Unexpected Vial version, UID or RGB support')
    require(app.rom(pack.NVM_START, pack.APP_END - pack.NVM_START) == rom[pack.NVM_START:pack.APP_END],
            'Live Vial settings or manifest changed')
    check_status(app)
    return rom


def capture(hid, state, selected):
    host.require_state(hid, state, selected['path'])
    device = transport.Application(selected)
    try:
        return snapshot_oem(device) if state == 'OEM_APP' else snapshot_vial(device)
    finally:
        device.close()


def describe_entries(saved):
    """Keep the Vial field order and render each packed record as named values."""
    for item in saved['encoders']:
        item['rotation'] = ('counterclockwise', 'clockwise')[item['direction']]
    saved['combos'] = [
        {'inputs': [code for code in codes[:4] if code], 'output': codes[4]}
        for codes in (struct.unpack('<5H', bytes.fromhex(raw)) for raw in saved['combos']['entries_hex'])
    ]
    ext = saved['extensions']
    for group, layout, fields in (
            ('tap_dance', '<5H', ('tap', 'hold', 'double_tap', 'tap_hold', 'term_ms')),
            ('key_overrides', '<HHHBBBB', ('trigger', 'replacement', 'layers', 'trigger_mods',
                                           'negative_mods', 'suppressed_mods', 'options')),
            ('alt_repeat_keys', '<HHBB', ('keycode', 'alternate', 'mods', 'options'))):
        ext[group] = [dict(zip(fields, struct.unpack(layout, bytes.fromhex(raw)), strict=True))
                      for raw in ext[group]]


def save_settings(hid, destination):
    """Report durable assignments only. A report never authorizes or supplies a flash."""
    require(not destination.exists() and not destination.is_symlink(), 'Choose a new report file')
    selected = host.require_state(hid, 'VIAL_APP')
    rom = capture(hid, 'VIAL_APP', selected)
    source = pack.validate_update_source(rom, SOURCES)
    nvm = rom[pack.NVM_START:pack.NVM_END]
    saved = settings.settings_from_nvm(nvm, b'', combos=True, direct_capable=True,
                                       settings_version=4, default_leader=300)
    describe_entries(saved)
    # This command reads NVM. It never requests a live Direct frame.
    saved['rgb'] = {'saved_config_hex': nvm[24:32].hex(),
                    'enabled': bool(nvm[24] & 3), 'mode': nvm[24] >> 2,
                    'hue': nvm[25], 'saturation': nvm[26], 'brightness': nvm[27],
                    'speed': nvm[28], 'flags': nvm[29]}
    saved['limitations'] = ['For manual recreation only. No automatic import.',
                            'Saved settings only. Live RGB frames and transient state are omitted.']
    report = {'format': 'ak820-settings-report-1', 'version': SOURCES[source],
              'code_sha256': source, 'nvm_sha256': sha(nvm), 'settings': saved}
    host.require_state(hid, 'VIAL_APP', selected['path'])
    data = (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()
    with open(destination, 'xb', opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        f.write(data)
    require(destination.read_bytes() == data, 'Settings report readback failed')
    print('Private settings report:', destination)


class UpdateSession(transport.Application):
    """Only close a physical unlock that this command started, on its original handle."""

    pending = False
    in_sync = True

    def raw(self, packet):
        # A failed transfer can leave a late reply queued. Do not send anything else on that channel.
        self.in_sync = False
        reply = super().raw(packet)
        self.in_sync = True
        return reply

    def cancel_unlock(self, hid):
        if not self.pending:
            return
        try:
            require(self.in_sync, 'USB transaction did not finish')
            host.require_state(hid, 'VIAL_APP', self.descriptor['path'])
            state = self.vial_unlock_status()
            require(state in ((0, 0), (0, 1), (1, 0)), 'Unexpected unlock state')
            if state != (0, 0):
                self.vial_unlock_command(8)
                require(self.vial_unlock_status() == (0, 0), 'Lock verification failed')
            self.pending = False
        except (Exception, KeyboardInterrupt) as error:
            print('Could not confirm Vial lock. Release both keys and check the keyboard state.',
                  error, file=sys.stderr)


def request_update(device, hid, selected, digest, check_inputs):
    """Start a new physical unlock only after the user selects Update."""
    def before():
        host.require_state(hid, 'VIAL_APP', selected['path'])
        check_inputs()

    before()
    device.vial_unlock_command(8)
    require(device.vial_unlock_status() == (0, 0), 'Could not establish a fresh Vial lock')
    before()
    device.pending = True
    device.vial_unlock_command(6)
    require(device.vial_unlock_status() == (0, 1), 'Vial unlock did not start')
    start = time.monotonic()
    # While the user waits for the prompt, reject a hold that was already counting down.
    time.sleep(0.25)
    require(device.vial_unlock_status(poll=True) == (0, 1, 30),
            'Release Esc and left Ctrl before choosing Update')
    print('Hold Esc + left Ctrl now for three seconds to confirm SHA256', digest, flush=True)
    while True:
        host.require_state(hid, 'VIAL_APP', selected['path'])
        unlocked, active, counter = device.vial_unlock_status(poll=True)
        elapsed = time.monotonic() - start
        require(elapsed < 120, 'Physical confirmation timed out')
        if (unlocked, active, counter) == (1, 0, 0):
            require(elapsed >= 3, 'Physical confirmation completed too early')
            break
        require((unlocked, active) == (0, 1) and 1 <= counter <= 30, 'Invalid physical confirmation')
        time.sleep(0.1)
    before()
    require(device.vial_unlock_status() == (1, 0), 'Vial lock changed before loader entry')


def allow_flash(firmware, payload, native):
    print('Wired AK820', SOURCES[CURRENT_CODE], 'Main. All settings will be reset.')
    print('Firmware bundle SHA256:', firmware.digest)
    print('Permanent image SHA256:', sha(payload))
    print('Application only, 0x2800..0xEFBF. Keep stable power and alternate input available.')
    print('This software has not been verified on a physical keyboard.')
    if native:
        print('No OEM copy will be saved. For a personal copy, cancel and use backup-oem first.')
        word = 'yes'
        message = 'Type yes to enter the loader, erase the application, flash once and restart: '
    else:
        print('Release Esc and left Ctrl. Wait for the hold prompt after selecting Update.')
        word = 'update'
        message = 'Type Update to start physical confirmation: '
    if host.read_input(message).strip().lower() != word:
        raise host.Cancelled('Cancelled before the loader transition')


def flash(firmware, hid):
    state, selected, _ = host.inspect(hid)
    require(state in ('OEM_APP', 'VIAL_APP'), 'Connect one running, supported AK820')
    native = state == 'OEM_APP'
    source = capture(hid, state, selected)
    payload = firmware.payload(source, native)
    digest = sha(payload)
    allow_flash(firmware, payload, native)

    def check_inputs():
        firmware.unchanged()
        require(sha(payload) == RESET_PAYLOAD == digest, 'The confirmed image changed')

    check_inputs()
    host.require_state(hid, state, selected['path'])
    device = UpdateSession(selected)
    try:
        current = snapshot_oem(device) if native else snapshot_vial(device)
        require(current == source, 'The running image changed before confirmation')
        if not native:
            request_update(device, hid, selected, digest, check_inputs)
            current = snapshot_vial(device)
            require(current == source and device.vial_unlock_status() == (1, 0),
                    'Source image, settings or physical unlock changed')
        host.require_state(hid, state, selected['path'])
        check_inputs()
        if native:
            device.enter_native_loader()
        else:
            device.enter_vial_loader()
        # A command echo alone does not establish a transition. Keep the original
        # application handle for cancellation until the loader actually appears.
        loader = host.wait_state(hid, 'LOADER')
        device.pending = False
    except (Exception, KeyboardInterrupt):
        device.cancel_unlock(hid)
        raise
    finally:
        device.close()

    def guard(phase, *, image, sha256, loader_path):
        require(phase in ('erase_and_flash', 'restart') and image == 'permanent'
                and sha256 == digest and loader_path == loader['path'], 'Loader or confirmed image changed')
        host.require_state(hid, 'LOADER', loader_path)
        if phase == 'erase_and_flash':
            check_inputs()

    # Ctrl+C can cancel until the last check before erase. Interrupting a block transfer
    # would leave the application partially programmed.
    def before_erase():
        check_inputs()
        host.require_state(hid, 'LOADER', loader['path'])
        signal.signal(signal.SIGINT, signal.SIG_IGN)

    previous = signal.getsignal(signal.SIGINT)
    try:
        transport._write_loader(payload, 'permanent', loader, guard, Console.record, before_erase)
    finally:
        signal.signal(signal.SIGINT, previous)
    running = host.wait_state(hid, 'VIAL_APP')
    host.boot_status(hid, running, Console)
    typed = host.keyboard_smoke(Console)
    readback = capture(hid, 'VIAL_APP', running)
    host.require_state(hid, 'VIAL_APP', running['path'])
    # Only the first four marker bytes have a fixed value. The whole page observed
    # before the update must survive a permanent installation unchanged.
    require(readback[:pack.APP_START] == source[:pack.APP_START] and readback[pack.APP_END:] == source[pack.APP_END:],
            'The protected ROM regions changed')
    require(readback[pack.APP_START:pack.APP_END] == payload,
            'Permanent image or initial settings readback mismatch')
    require(typed, 'Typing check failed')
    print('Boot heartbeat, typing check and permanent image readback passed.')


def parser():
    commands = argparse.ArgumentParser(description=__doc__)
    group = commands.add_subparsers(dest='command', required=True)
    for name in ('verify', 'flash'):
        help_text = ('Verify a release offline' if name == 'verify' else
                     'Install or update Main with factory settings after confirmation')
        group.add_parser(name, help=help_text).add_argument('--bundle', required=True, type=Path)
    for name, usage in (('backup-oem', 'Save the current OEM ROM in a new private folder'),
                        ('settings-report', 'Save a readable Vial settings report in a new JSON file')):
        group.add_parser(name, help=usage).add_argument('--output', type=Path, required=True)
    group.add_parser('recover', help='Restore a personal OEM copy from an existing loader').add_argument(
        '--session', type=Path, required=True)
    group.add_parser('setup', help='Install hidapi in a local Python environment')
    group.add_parser('udev', help='Show Linux access rules').add_argument('--install', action='store_true')
    group.add_parser('diagnose', help='Enumerate HID interfaces without opening a device')
    return commands


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command in ('setup', 'udev', 'recover', 'diagnose'):
            return host.main(argv)
        if args.command in ('verify', 'flash'):
            firmware = verify_bundle(args.bundle)
            print('Wired AK820', SOURCES[CURRENT_CODE], 'Main')
            print('Firmware bundle SHA256:', firmware.digest)
            print('Linked image SHA256:', sha(firmware.ihx))
            if args.command == 'verify':
                return 0
            require(sys.stdin is not None and sys.stdin.isatty(), 'An interactive terminal is required')
            flash(firmware, host.hid_module())
        elif args.command == 'backup-oem':
            save_oem(host.hid_module(), args.output)
        else:
            save_settings(host.hid_module(), args.output)
        return 0
    except (KeyboardInterrupt, host.Cancelled) as error:
        print('Stopped. No automatic retry or recovery.', error, file=sys.stderr)
        return 2
    except Exception as error:
        print('Stopped. Check the device state before any further operation.', error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
