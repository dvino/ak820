"""Restricted VIA/Vial adapter. Importing this module never imports HID."""
from __future__ import annotations
import importlib.util
import copy
from functools import wraps
import io
import json
from pathlib import Path
import re
import sys
import threading
import time
import lzma

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / 'qmk-8051-ak820/util'))
import pack_ak820 as pack
import ak820_diagnose as diag
import ak820_tool as transport
import ak820_extension_settings as extensions
import ak820_profiles as profiles
import ak820_leader_marker

_LIVE_APPLICATION_TYPE = transport.Application


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _installer():
    spec = importlib.util.spec_from_file_location('ak820_test_installer', ROOT / 'tools/installer/ak820.py')
    installer = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = installer
    try:
        spec.loader.exec_module(installer)
    except BaseException:
        sys.modules.pop(spec.name, None)
        raise
    return installer


def bind(release: Path, session: Path, approval: Path):
    """Validate reviewed release and personal recovery inputs before opening HID."""
    installer = _installer()
    installer.BUNDLE, installer.APPROVAL = release, approval
    manifest_bytes = (release / 'installer-release.json').read_bytes()
    with io.TextIOWrapper(io.BytesIO(manifest_bytes), encoding='utf-8') as stream:
        manifest = json.loads(stream.read())
    installer.RELEASE = manifest['release']
    snapshot = installer._release_snapshot(release, approval, approved=True, manifest_bytes=manifest_bytes)
    manifest = snapshot.manifest
    build_report = json.loads(snapshot.files['reports/build-report.json'].decode('utf-8'))
    configuration = build_report.get('configuration')
    require(isinstance(configuration, dict), 'Missing approved build configuration')
    require(configuration.get('profile') in profiles.RELEASE_PROFILES, 'Not a current release profile')
    selected = profiles.validate_configuration(configuration)
    schema = selected['nvm_schema']
    images, payload, backup = transport.session_image(session, 'permanent', target_build_id=schema)
    pack.validate_native(backup)
    for key, name in (('ihx_sha256', 'firmware/application.ihx'), ('map_sha256', 'firmware/application.map')):
        require(images.get(key) == pack.digest(snapshot.files[name]), 'Personal image belongs to a different build')
    code = diag.diagnostic_build_bytes(snapshot.files['firmware/application.ihx'], snapshot.files['firmware/application.map'],
                                      snapshot.files['reports/build-report.json'])
    # The manifest binds CODE, while the personal payload binds its own NVM.
    require(all(payload[a-pack.APP_START] == v for a, v in code.items()
                if pack.APP_START <= a < pack.CODE_END), 'Personal payload CODE differs from release')
    version = selected.get('compact_controls_version', 1)
    marker = ak820_leader_marker.extract(snapshot.files['firmware/application.map'].decode('ascii'),
                                         code, payload[:pack.CODE_END-pack.APP_START]) if version >= 3 else None
    return {'combo_media': version >= 2, 'settings_record_version': version,
            'leader_default': marker, 'nvm_schema': schema, 'release': manifest['release'], 'release_dir': str(release.resolve()),
            'session': str(session.resolve()), 'approval': str(approval.resolve()), 'payload_sha256': pack.digest(payload),
            'backup_sha256': pack.digest(backup), 'payload': payload, 'backup': backup,
            'code': code, 'definition': json.loads(snapshot.files['reference/vial.json'].decode('utf-8'))}


def _approved_write_profile(paths):
    """Reconstruct an exact target from freshly checked release and recovery files."""
    require(type(paths) is tuple and len(paths) == 3 and all(isinstance(p, (str, Path)) and p for p in paths),
            'Approved release, recovery session and approval are required')
    release, session, approval = map(Path, paths)
    checked = bind(release, session, approval)
    installer = _installer()
    installer.RELEASE = checked['release']
    snapshot = installer._release_snapshot(release, approval, approved=True)
    require('tools/installer/settings-catalog.json' in snapshot.host_files,
            'Approved settings catalog is missing')
    catalog = json.loads(snapshot.host_files['tools/installer/settings-catalog.json'].decode('utf-8'))
    spec = importlib.util.spec_from_file_location('ak820_device_settings_backup', ROOT / 'tools/installer/settings_backup.py')
    settings = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(settings)
    profile = settings.load_profile(release, checked['backup'], trusted_catalog=catalog,
                                    release_files=snapshot.files)
    require(profile['payload'] == checked['payload'], 'Approved target payload changed')
    return settings, profile


def owned_setter(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        require(self._operation_lock.acquire(blocking=False), 'DeviceAPI is owned by another operation')
        try:
            require(not self._guard_active, 'Reentrant setter from guard is forbidden')
            self._setter_depth += 1
            try:
                return method(self, *args, **kwargs)
            finally:
                self._setter_depth -= 1
                if not self._setter_depth and not self._restore_active:
                    self._invalidate_write_identity()
        finally:
            self._operation_lock.release()
    return invoke


class DeviceAPI:
    def __init__(self, binding, output, app_factory=None, *, allow_writes=False, verification=None):
        self.binding, self.output = binding, output
        # verification=None derives the approved triple from the binding.
        # verification=() explicitly selects the non-production unverified
        # write context (offline test doubles and models); partial triples
        # are refused by _require_writes.
        self._verification_paths = verification if verification is not None else tuple(
            binding.get(name) for name in ('release_dir', 'session', 'approval'))
        self._verified_handle = None
        self._verified_binding = None
        self._direct_active = None
        self._setter_depth = 0
        require(type(allow_writes) is bool, 'allow_writes must be an explicit boolean')
        self.allow_writes = allow_writes
        self._operation_lock = threading.RLock()
        self._restore_active = False
        self._guard_active = False
        self.trace = (output / 'transport.jsonl').open('a', encoding='utf-8')
        self.app = None
        try:
            require(self._verification_paths != () or app_factory is not None,
                    'Unverified context requires an offline application double')
            if app_factory is not None:
                self.app = app_factory()
                require(self._verification_paths != () or not isinstance(self.app, _LIVE_APPLICATION_TYPE),
                        'Unverified context cannot use a live application')
            else:
                selected = transport.select_application()
                require((selected.get('vendor_id'), selected.get('product_id'), selected.get('usage_page'), selected.get('usage'))
                        == (0x320F, 0x505B, 0xFF60, 0x61), 'Expected exactly one Vial application')
                self.app = transport.Application(selected)
        except Exception:
            if self.app is not None:
                self.app.close()
            self.trace.close()
            raise
        self.baseline = None
        self.pending = None

    def close(self):
        require(self._operation_lock.acquire(blocking=False), 'DeviceAPI is owned by another operation')
        try:
            require(not self._restore_active, 'Cannot close DeviceAPI during settings restore')
            try:
                self._invalidate_write_identity()
                if self.app is not None:
                    self.app.close()
            finally:
                self.trace.close()
        finally:
            self._operation_lock.release()

    def packet(self, *values):
        return bytes(values) + bytes(32-len(values))

    def exchange(self, packet):
        require(self._operation_lock.acquire(blocking=False), 'DeviceAPI is owned by another operation')
        try:
            try:
                return self._exchange(packet)
            except BaseException:
                self._invalidate_write_identity()
                raise
            finally:
                if not self._setter_depth and not self._restore_active and self._direct_active is None:
                    self._invalidate_write_identity()
        finally:
            self._operation_lock.release()

    def _exchange(self, packet):
        write = self._validate_request(packet)
        if write:
            require(not self._guard_active, 'Reentrant setter from guard is forbidden')
            if self._direct_active is not None:
                ident, deadline = self._direct_active
                require(time.monotonic() < deadline and packet[0] == 7 and packet[1] in (0x44, 0x45, 0x46)
                        and packet[2:4] == ident, 'Direct transaction changed or expired')
            elif packet[0] == 7 and packet[1] in (0x44, 0x45):
                raise ValueError('Direct transaction has no verified begin')
            guard = getattr(self, '_before_setter', None)
            if guard is not None:
                self._guard_active = True
                try:
                    guard()
                finally:
                    self._guard_active = False
        row = {'request_hex': packet.hex()}
        try:
            sent_at = time.monotonic()
            reply = bytes(self.app.raw(packet))
            row['reply_hex'] = reply.hex()
            require(len(reply) == 32, 'Short protocol response')
            if write and packet[0] == 7 and packet[1] in (0x43, 0x44, 0x45, 0x46):
                if reply[:2] != packet[:2] or reply[2] != 0 or reply[3:] != packet[3:]:
                    self._invalidate_write_identity()
                elif packet[1] == 0x43:
                    self._direct_active = (packet[4:6], sent_at + 1)
                elif packet[1] == 0x44:
                    self._direct_active = (packet[2:4], sent_at + 1)
                elif packet[1] in (0x45, 0x46):
                    self._direct_active = None
            return reply
        except Exception as exc:
            row['error'] = repr(exc)
            raise
        finally:
            self.trace.write(json.dumps(row)+'\n'); self.trace.flush()

    def _validate_request(self, packet):
        """Accept only fixed, typed VIA/Vial requests used by this adapter."""
        require(isinstance(packet, bytes) and len(packet) == 32, 'Protocol request must be exactly 32 bytes')
        command, sub = packet[0], packet[1]
        zero_tail = lambda start: packet[start:] == bytes(32-start)
        write = False
        if command == 1:
            require(zero_tail(1), 'Malformed protocol-version request')
        elif command == 2:
            require(sub == 2 and zero_tail(2), 'Unknown or malformed keyboard-value request')
        elif command == 3:
            write = True
            require(sub == 2 and packet[2:5] == bytes(3) and zero_tail(6),
                    'Unknown or malformed keyboard-value setter')
        elif command == 4:
            require(packet[1] < 6 and packet[2] < 16 and packet[3] < 6 and zero_tail(4), 'Malformed key getter')
        elif command == 5:
            write = True
            require(packet[1] < 6 and packet[2] < 16 and packet[3] < 6 and zero_tail(6), 'Malformed key setter')
        elif command == 7:
            write = True
            if sub == 0x41:
                require(zero_tail(8), 'Malformed RGB setter')
            elif sub == 0x43:
                require(packet[2] == 1 and packet[3] == 82 and any(packet[4:6]) and zero_tail(10), 'Malformed Direct begin')
            elif sub == 0x44:
                require(any(packet[2:4]) and 1 <= packet[5] <= 8 and packet[4] <= 82-packet[5]
                        and zero_tail(6+3*packet[5]), 'Malformed Direct chunk')
            else:
                require(sub in (0x45, 0x46) and any(packet[2:4]) and zero_tail(4), 'Unknown or malformed Direct setter')
        elif command == 8:
            require(sub in (0x40, 0x41, 0x42, 0x43, 0x44, 0x45, 0x46, 0x47), 'Unknown VialRGB getter')
            if sub in (0x40, 0x41, 0x43, 0x45, 0x47): require(zero_tail(2), 'Malformed VialRGB getter')
            elif sub == 0x42: require(zero_tail(4), 'Malformed VialRGB effect query')
            elif sub == 0x46:
                require(1 <= packet[7] <= 7 and packet[6] <= 82-packet[7] and zero_tail(8), 'Malformed Direct read')
            else: require(packet[2] < 82 and packet[3] == 0 and zero_tail(4), 'Malformed VialRGB LED query')
        elif command == 9:
            write = True
            require(zero_tail(1), 'Malformed RGB save request')
        elif command in (12, 13):
            require(zero_tail(1), 'Malformed macro metadata getter')
        elif command == 14:
            offset, count = int.from_bytes(packet[1:3], 'big'), packet[3]
            require(1 <= count <= 28 and offset <= self._macro_size()-count and zero_tail(4), 'Malformed macro getter')
        elif command == 15:
            write = True
            offset, count = int.from_bytes(packet[1:3], 'big'), packet[3]
            require(1 <= count <= 28 and offset <= self._macro_size()-count and zero_tail(4+count), 'Malformed macro upload chunk')
        elif command == 17:
            require(zero_tail(1), 'Malformed layer-count getter')
        elif command in (0xfd, 0xfe) and sub in (10, 11):
            self._require_extension_schema()
            version = self._settings_record_version()
            qsid = int.from_bytes(packet[2:4], 'little')
            key = f'ak820_{qsid}' if version == 4 and command == 0xfd else qsid
            require(command == extensions.setting_prefix(key, version), 'Wrong settings command prefix')
            if sub == 10:
                require(zero_tail(4), 'Malformed settings getter')
            else:
                write = True
                width = self._setting_width(key, version)
                extensions.field_value(key, int.from_bytes(packet[4:4+width], 'little'), version=version)
                require(zero_tail(4+width), 'Malformed settings setter')
        elif command == 253:
            require(sub in (0, 1), 'Unknown FD diagnostic command')
            if sub == 0:
                address, count = int.from_bytes(packet[2:4], 'big'), packet[4]
                require(1 <= count <= 27 and address <= 65536-count and zero_tail(5), 'Malformed FD00 read')
            else: require(zero_tail(2), 'Malformed FD01 status request')
        elif command == 254:
            require(sub in (0, 1, 2, 3, 4, 9, 12, 13), 'Unknown FE Vial command')
            if sub in (0, 1): require(zero_tail(2), 'Malformed Vial metadata request')
            elif sub == 2: require(packet[4:6] == bytes(2) and zero_tail(6), 'Malformed Vial definition page request')
            elif sub == 3: require(packet[2] < 6 and packet[3] == 0 and zero_tail(4), 'Malformed encoder getter')
            elif sub in (9, 12):
                self._require_extension_schema()
                if sub == 9:
                    require(zero_tail(4), 'Malformed settings query')
                else:
                    write = True
                    require(zero_tail(2), 'Malformed settings reset')
            elif sub == 13:
                require(packet[2] in ((0, 1, 2, 3, 4, 5, 6, 7, 8) if self._settings_record_version() == 4 else (0, 1, 2, 3, 4, 5, 6)), 'Unknown dynamic operation')
                if packet[2] in (1, 2, 5, 6, 7, 8):
                    self._require_extension_schema()
                if packet[2] == 0:
                    require(zero_tail(3), 'Malformed Combo count request')
                else:
                    require(packet[3] < 8, 'Invalid Combo index')
                    if packet[2] in (1, 3, 5, 7):
                        require(zero_tail(4), 'Malformed Combo getter')
                    else:
                        write = True
                        if packet[2] == 4:
                            self.validate_combo(packet[4:14], version=2 if self._settings_record_version() == 4 else 1)
                        elif packet[2] == 8:
                            extensions.validate_alt_repeat(packet[4:10])
                        else:
                            extensions.validate_entry('tap_dance' if packet[2] == 2 else 'key_overrides', packet[4:14])
                        require(zero_tail(10 if packet[2] == 8 else 14), 'Malformed Combo setter')
            else:
                write = True
                require(packet[2] < 6 and packet[3] == 0 and packet[4] in (0, 1) and zero_tail(7), 'Malformed encoder setter')
        else:
            raise ValueError('Forbidden command')
        if write:
            self._require_writes()
        return write

    def _require_extension_schema(self):
        payload = self.binding.get('payload', b'')
        offset = pack.NVM_START - pack.APP_START + 37
        require(int.from_bytes(payload[offset:offset+3], 'little') == extensions.SCHEMA,
                'Typed extensions require the bound extension schema')

    def _invalidate_write_identity(self):
        self._verified_handle = None
        self._verified_binding = None
        self._direct_active = None

    def _require_writes(self):
        require(self.allow_writes, 'Writes are disabled for this DeviceAPI instance')
        if self._verified_handle is self.app and self._verified_handle is not None:
            require(self.binding == self._verified_binding, 'Verified image binding changed during transaction')
            return
        if self._verification_paths == ():
            # Explicit non-production unverified write context: no approved
            # release is bound, so the exact approved-write gate does not
            # apply. Only test doubles and offline models may pass ().
            require(not isinstance(self.app, _LIVE_APPLICATION_TYPE),
                    'Unverified context cannot use a live application')
            return
        require(all(self._verification_paths),
                'Approved release, recovery session and approval are required')
        self._invalidate_write_identity()
        settings, profile = _approved_write_profile(self._verification_paths)
        rom = self.read_code(0, 65536)
        settings.validate_rom(rom, profile, (profile['ihx_sha256'], profile['code_sha256']))
        self.binding = profile
        require(self._settings_record_version() < 3, 'Settings v3+ exact-image qualification and identity gates are pending')
        self._verified_binding = copy.deepcopy(profile)
        self._verified_handle = self.app

    def read_code(self, address, size):
        require(0 <= address <= 65536 and 0 <= size <= 65536 and address <= 65536-size,
                'Invalid CODE read range')
        data = bytearray()
        for delta in range(0, size, 27):
            at, count = address+delta, min(27, size-delta)
            request = self.packet(253, 0, at >> 8, at & 255, count)
            reply = self.exchange(request)
            require(reply[:5] == request[:5], 'FD00 response mismatch')
            data.extend(reply[5:5+count])
        return bytes(data)

    def boot_liveness(self):
        previous = None
        samples = []
        try:
            deadline = time.monotonic()+5
            while time.monotonic() < deadline:
                row = {'get_feature_report': [0, 9]}
                try:
                    raw = bytes(self.app.dev.get_feature_report(0, 9))
                    row['reply_hex'] = raw.hex()
                except Exception as exc:
                    row['error'] = repr(exc)
                    raise
                finally:
                    self.trace.write(json.dumps(row)+'\n'); self.trace.flush()
                require(len(raw) == 9 and raw[:6] == b'\0AKBT\1', 'Invalid boot feature')
                stage, heartbeat, flags = raw[6:]
                require(stage in (1, 2, 3) and not flags & 252, 'Unknown boot feature fields')
                samples.append(list(raw))
                if stage == 3 and flags == 1:
                    if previous is not None and previous != heartbeat:
                        return
                    previous = heartbeat
                else:
                    previous = None
                time.sleep(.2)
            raise TimeoutError('Main loop liveness not observed; stop without reset')
        finally:
            (self.output / 'boot-status.json').write_text(json.dumps(samples), encoding='utf-8')

    def initialize(self):
        self.boot_liveness()
        rom = self.read_code(0, 65536)
        (self.output / 'before-rom.bin').write_bytes(rom)
        require(all(rom[a] == v for a, v in self.binding['code'].items()), 'Live diagnostic CODE differs')
        transport.verify_live(rom, self.binding['payload'], 'permanent', self.binding['backup'],
                              target_build_id=self.binding.get('nvm_schema', self.binding.get('schema', pack.BUILD_ID)),
                              allow_legacy=False)
        self.baseline = rom[pack.NVM_START:pack.NVM_END]
        (self.output / 'baseline-nvm.bin').write_bytes(self.baseline)
        require(self.read_nvm() == self.baseline, 'NVM unstable or stale')
        self.status()

    def status(self):
        status = diag.decode_status(self.exchange(self.packet(253, 1)))
        require(status['first_failure_stage'] == 0 and not status['storage_failed'] and not status['page_dirty'] and status['batch_depth'] == 0
                and not status['vial_unlock_in_progress'], 'Storage failure, busy storage or unlock in progress')
        return status

    def _validate_nvm(self, nvm):
        schema = self.binding.get('nvm_schema', self.binding.get('schema'))
        if self._settings_record_version() >= 3:
            require(schema == extensions.SCHEMA, 'Settings v3+ requires the bound extension schema')
            return pack.validate_image_nvm(nvm, schema, allow_blank=True)
        return pack.validate_nvm(nvm, schema if schema is not None else int.from_bytes(nvm[37:40], 'little'))

    def read_nvm(self, *, require_unlocked=False):
        region = self.read_code(pack.NVM_START, pack.MANIFEST_START-pack.NVM_START)
        (self.output / 'current-nvm-journal.bin').write_bytes(region)
        require(not any(region[pack.NVM_END-pack.NVM_START+64:]), 'Dirty journal header')
        nvm = region[:pack.NVM_END-pack.NVM_START]
        self._validate_nvm(nvm)
        require(self.read_code(pack.NVM_START, len(nvm)) == nvm, 'Unstable NVM')
        status = self.status()
        if require_unlocked:
            require(status['vial_unlocked'], 'Vial locked during pre-write NVM read')
        return nvm

    def definition(self):
        require(self.exchange(self.packet(1))[1:3] == b'\0\x09', 'VIA version mismatch')
        ident = self.exchange(self.packet(254, 0))
        require(ident[:4] == (6).to_bytes(4, 'little') and ident[4:12] == bytes.fromhex('0470ff9001b915d3') and ident[12] == 1,
                'Vial identity/version/RGB mismatch')
        size = int.from_bytes(self.exchange(self.packet(254, 1))[:4], 'little')
        require(0 < size <= 65504, 'Definition size invalid')
        compressed = b''.join(self.exchange(self.packet(254, 2, p & 255, p >> 8, 0, 0))
                              for p in range((size+31)//32))[:size]
        definition = json.loads(lzma.decompress(compressed))
        require(definition == self.binding['definition'], 'Live definition differs from release')
        matrix, rotations = [], []
        for row in definition['layouts']['keymap']:
            for key in row:
                if isinstance(key, str):
                    coordinate = key.split('\n')[0]
                    if re.fullmatch(r'\d+,\d+', coordinate):
                        pair = tuple(map(int, coordinate.split(',')))
                        if '\ne' in key: rotations.append(pair)
                        else: matrix.append(pair)
        require(len(matrix) == len(set(matrix)) == 83 and len(rotations) == 2, 'Definition key/rotation count mismatch')
        require(self.exchange(self.packet(17))[1] == 6, 'Layer count mismatch')
        return matrix

    @staticmethod
    def key_offset(layer, key):
        return pack.KEYMAP_ADDR+layer*256+key[0]*16+key[1]*2

    @staticmethod
    def encoder_offset(layer, direction):
        # Wire direction 0=CCW, 1=CW; persistent order is CW, CCW.
        return pack.ENCODER_ADDR+layer*4+(1-direction)*2

    def get_key(self, layer, key):
        require(0 <= layer < 6 and len(key) == 2 and 0 <= key[0] < 16 and 0 <= key[1] < 6,
                'Invalid key getter arguments')
        reply = self.exchange(self.packet(4, layer, *key))
        require(reply[:4] == bytes((4, layer, *key)), 'Key getter header mismatch')
        return int.from_bytes(reply[4:6], 'big')

    def get_encoder(self, layer, direction):
        require(0 <= layer < 6 and direction in (0, 1), 'Invalid encoder getter arguments')
        reply = self.exchange(self.packet(254, 3, layer, 0))
        return int.from_bytes(reply[direction*2:direction*2+2], 'big')

    @owned_setter
    def set_key(self, layer, key, value):
        self._require_writes()
        require(0 <= layer < 6 and len(key) == 2 and 0 <= key[0] < 16 and 0 <= key[1] < 6
                and 0 <= value <= 0xFFFF, 'Invalid key setter arguments')
        packet = self.packet(5, layer, *key, value >> 8, value & 255)
        return self.exchange(packet) == packet

    @owned_setter
    def set_encoder(self, layer, direction, value):
        self._require_writes()
        require(0 <= layer < 6 and direction in (0, 1) and 0 <= value <= 0xFFFF, 'Invalid encoder setter arguments')
        packet = self.packet(254, 4, layer, 0, direction, value >> 8, value & 255)
        return self.exchange(packet) == packet

    COMBO_OFFSET = 0x658
    COMBO_MARKER = b'\x20\x08\x01\x00'

    @staticmethod
    def validate_combo(data, version=1):
        require(isinstance(data, bytes) and len(data) == 10, 'Combo requires ten bytes')
        a, b, c, d, output = (int.from_bytes(data[i:i+2], 'little') for i in range(0, 10, 2))
        require(version in (1, 2), 'Unsupported Combo format/version')
        if version == 2:
            keys = [key for key in (a, b, c, d) if key]
            require(all(4 <= key <= 0xC2 or 0xCD <= key <= 0xDF for key in keys) and len(keys) == len(set(keys)), 'Unsupported Combo keys/output')
            require(extensions.generated_output_valid(output), 'Unsupported Combo keys/output')
            return data
        require(c == d == 0, 'Unsupported Combo format/version')
        valid = (a == b == output == 0) or (4 <= a <= 0xA4 and 4 <= b <= 0xA4 and a != b
                and (0xA8 <= output <= 0xC2 or output == 0x7C73 or (output < 0x2000 and
                     (4 <= (output & 255) <= 0xA4 or 0xE0 <= (output & 255) <= 0xE7))))
        require(valid, 'Unsupported Combo keys/output')
        return data

    @classmethod
    def stored_combo(cls, data, version=1):
        data = cls.validate_combo(data, version=version)
        return data if version == 2 else data[:4] + cls.COMBO_MARKER + data[8:]

    def dynamic_entry_counts(self):
        reply = self.exchange(self.packet(254, 13, 0))
        if self._settings_record_version() == 4:
            require(reply[:4] == bytes((8, 8, 8, 8)) and reply[4:] == bytes(27) + b'\x03',
                    'Dynamic capabilities differ')
            return tuple(reply[:4])
        require(reply[0] in (0,8) and reply[1] == 8 and reply[2] in (0,8)
                and reply[3:] == bytes(28) + b'\x01', 'Dynamic capabilities differ')
        return tuple(reply[:3])

    def combo_count(self):
        return self.dynamic_entry_counts()[1]

    def get_combo(self, index):
        require(type(index) is int and 0 <= index < 8, 'Invalid Combo index')
        packet = self.packet(254, 13, 3, index)
        reply = self.exchange(packet)
        require(reply[0] == 0 and reply[11:] == packet[11:], 'Combo getter ACK mismatch')
        return self.validate_combo(reply[1:11], version=2 if self._settings_record_version() == 4 else 1)

    @owned_setter
    def set_combo(self, index, data):
        self._require_writes()
        require(type(index) is int and 0 <= index < 8, 'Invalid Combo index')
        data = self.validate_combo(data, version=2 if self._settings_record_version() == 4 else 1)
        image = self.binding.get('compatible_images', {}).get(self.binding.get('ihx_sha256'))
        output = int.from_bytes(data[8:10], 'little')
        capability = image if image is not None else self.binding
        require(not 0xCD <= output <= 0xDF or 'mouse-keys' in capability.get('combo_actions', []),
                'Mouse Keys Combo unsupported by exact image')
        require(not 0xA8 <= output <= 0xC2 or (capability.get('combo_media') is True and self._settings_record_version() >= 2), 'Media Combo unsupported by exact image')
        before = self.read_nvm(require_unlocked=True)
        packet = self.packet(254, 13, 4, index, *data)
        require(self.exchange(packet) == b'\0' + packet[1:], 'Combo setter ACK mismatch')
        self.status()
        require(self.get_combo(index) == data, 'Combo getter readback differs')
        expected = bytearray(before)
        offset = self.COMBO_OFFSET + 10*index
        expected[offset:offset+10] = self.stored_combo(data, version=2 if self._settings_record_version() == 4 else 1)
        require(self.read_nvm() == bytes(expected), 'Combo durable settings or neighboring bytes differ')
        return True

    def get_extension(self, kind, index):
        extensions.slot_offset(kind, index)
        op = 1 if kind == 'tap_dance' else 5
        packet = self.packet(254, 13, op, index)
        reply = self.exchange(packet)
        require(reply[0] == 0 and reply[11:] == packet[11:], 'Extension getter ACK mismatch')
        return extensions.validate_entry(kind, reply[1:11])

    @owned_setter
    def set_extension(self, kind, index, data):
        self._require_writes()
        offset = extensions.slot_offset(kind, index)
        extensions.validate_entry(kind, data)
        before = self.read_nvm(require_unlocked=True)
        require(int.from_bytes(before[37:40], 'little') == extensions.SCHEMA, 'Extension schema differs')
        packet = self.packet(254, 13, 2 if kind == 'tap_dance' else 6, index, *data)
        require(self.exchange(packet) == b'\0' + packet[1:], 'Extension setter ACK mismatch')
        self.status()
        require(self.get_extension(kind, index) == data, 'Extension getter readback differs')
        expected = bytearray(before)
        expected[offset:offset+10] = data
        require(self.read_nvm() == bytes(expected), 'Extension durable readback or neighboring bytes differ')
        return True

    def get_alt_repeat(self, index):
        require(self._settings_record_version() == 4 and type(index) is int and 0 <= index < 8,
                'Alt Repeat unsupported or invalid index')
        packet = self.packet(254, 13, 7, index)
        reply = self.exchange(packet)
        require(reply[0] == 0 and reply[7:] == packet[7:], 'Alt Repeat getter ACK mismatch')
        return extensions.validate_alt_repeat(reply[1:7])

    @owned_setter
    def set_alt_repeat(self, index, data):
        self._require_writes()
        require(self._settings_record_version() == 4 and type(index) is int and 0 <= index < 8,
                'Alt Repeat unsupported or invalid index')
        extensions.validate_alt_repeat(data)
        before = self.read_nvm(require_unlocked=True)
        packet = self.packet(254, 13, 8, index, *data)
        require(self.exchange(packet) == b'\0' + packet[1:], 'Alt Repeat setter ACK mismatch')
        self.status()
        require(self.get_alt_repeat(index) == data, 'Alt Repeat getter readback differs')
        expected = bytearray(before)
        expected[extensions.alt_repeat_slice(index)] = data
        require(self.read_nvm() == bytes(expected), 'Alt Repeat durable readback or neighboring bytes differ')
        return True

    def settings_query(self, greater_than=0):
        require(type(greater_than) is int and 0 <= greater_than <= 65535, 'Invalid settings query ID')
        reply = self.exchange(self.packet(254, 9, greater_than & 255, greater_than >> 8))
        ids = [int.from_bytes(reply[i:i+2], 'little') for i in range(0,32,2)]
        values = [i for i in ids if i != 65535]
        version = self._settings_record_version()
        require(ids == values + [65535]*(16-len(values)) and values == sorted(set(values))
                and all(i > greater_than and extensions.setting_prefix(i, version) == 0xfe for i in values), 'Invalid settings capabilities')
        return values

    def _setting_route(self, qsid):
        version = self._settings_record_version()
        if version == 4:
            require((type(qsid) is int and qsid >= 0) or (type(qsid) is str and qsid in ('ak820_22', 'ak820_23', 'ak820_24', 'ak820_25')), 'Setting unsupported by exact image')
        else:
            require(type(qsid) is int and qsid in extensions.fields_for(version), 'Setting unsupported by exact image')
        return version, extensions.setting_prefix(qsid, version)

    @staticmethod
    def _setting_width(qsid, version):
        if version != 4:
            return extensions.fields_for(version)[qsid][1]
        key = str(qsid)
        if key in extensions.V4_BITS or key in extensions.V4_HEADER:
            return 1
        require(key in extensions.V4_FIELDS, 'Setting unsupported by exact image')
        return 4 if key == '21' else extensions.V4_FIELDS[key][1]

    @staticmethod
    def _wire_setting_id(qsid):
        return int(qsid.removeprefix('ak820_')) if type(qsid) is str else qsid

    def get_setting(self, qsid):
        version, command = self._setting_route(qsid)
        wire_id = self._wire_setting_id(qsid)
        packet = self.packet(command, 10, wire_id & 255, wire_id >> 8)
        reply = self.exchange(packet)
        require(reply[0] == 0, 'Settings getter failed')
        if version == 4 and qsid in extensions.V4_HEADER:
            require(reply[2:] == packet[2:], 'Header getter echo mismatch')
        width = self._setting_width(qsid, version)
        value = int.from_bytes(reply[1:1+width], 'little')
        extensions.field_value(qsid, value, version=version)
        return value

    def _settings_record_version(self):
        image = self.binding.get('compatible_images', {}).get(self.binding.get('ihx_sha256'))
        if image is not None:
            return image.get('settings_record_version', 1)
        return self.binding.get('settings_record_version', 2)

    def _leader_default(self):
        if self._settings_record_version() < 3:
            return None
        image = self.binding.get('compatible_images', {}).get(self.binding.get('ihx_sha256'), self.binding)
        marker = image.get('leader_default')
        require(type(marker) is dict and set(marker) == {'format', 'milliseconds'} and
                marker['format'] == 'ak820-leader-default-1', 'Missing exact-image Leader default')
        return extensions.leader_default(marker['milliseconds'])

    @owned_setter
    def set_setting(self, qsid, value):
        self._require_writes()
        version, command = self._setting_route(qsid)
        data = extensions.field_value(qsid, value, version=version)
        before = self.read_nvm(require_unlocked=True)
        record = extensions.settings_slice(version)
        values = extensions.decode_settings(before[record], version=version, default_leader=self._leader_default())
        if version == 4 and qsid in extensions.V4_HEADER:
            values.update(extensions.header_settings(before))
        unchanged = values[str(qsid)] == value
        if unchanged and not extensions.reapply_setting(qsid, version):
            require(self.get_setting(qsid) == value, 'Settings no-op getter differs')
            require(self.read_nvm() == before, 'Settings no-op durable readback differs')
            return True
        values[str(qsid)] = value
        wire_id = self._wire_setting_id(qsid)
        packet = self.packet(command, 11, wire_id & 255, wire_id >> 8, *data)
        require(self.exchange(packet) == b'\0' + packet[1:], 'Settings setter ACK mismatch')
        self.status()
        require(self.get_setting(qsid) == value, 'Settings getter readback differs')
        expected = bytearray(before)
        if not unchanged:
            if version == 4 and qsid in extensions.V4_HEADER:
                extensions.update_header(expected, qsid, value)
            else:
                expected[record] = extensions.settings_record(values, version=version)
        require(self.read_nvm() == bytes(expected), 'Settings durable readback or neighboring bytes differ')
        return True

    @owned_setter
    def reset_settings(self):
        self._require_writes()
        version = self._settings_record_version()
        before = self.read_nvm(require_unlocked=True)
        default = self._leader_default()
        record = extensions.settings_slice(version)
        values = extensions.decode_settings(before[record], version=version, default_leader=default)
        defaults = extensions.settings_record(version=version, default_leader=default)
        default_values = extensions.decode_settings(defaults, version=version)
        if version >= 3:
            for qsid in extensions.PRIVATE_SETTINGS:
                key = f'ak820_{qsid}' if version == 4 else str(qsid)
                default_values[key] = values[key]
            defaults = extensions.settings_record(default_values, version=version)
        unchanged = values == default_values
        # Reset also reapplies volatile controls. Firmware leaves durable bytes
        # untouched when the effective saved record already contains defaults.
        packet = self.packet(254, 12)
        require(self.exchange(packet) == b'\0' + packet[1:], 'Settings reset ACK mismatch')
        self.status()
        cursor = 0
        while True:
            page = self.settings_query(cursor)
            if not page:
                break
            for qsid in page:
                require(self.get_setting(qsid) == default_values[str(qsid)], 'Settings reset getter differs')
            cursor = page[-1]
        expected = bytearray(before)
        if not unchanged:
            expected[record] = defaults
        require(self.read_nvm() == bytes(expected), 'Settings reset durable readback differs')
        return True

    def _macro_size(self):
        return pack.MACRO_SIZE

    def macros(self):
        require(self.exchange(self.packet(12))[1] == 16, 'Macro count mismatch')
        require(int.from_bytes(self.exchange(self.packet(13))[1:3], 'big') == self._macro_size(), 'Macro size mismatch')
        data = bytearray()
        for offset in range(0, self._macro_size(), 28):
            count = min(28, self._macro_size()-offset)
            packet = self.packet(14, offset >> 8, offset & 255, count)
            reply = self.exchange(packet)
            require(reply[:4] == packet[:4], 'Macro getter header mismatch')
            data.extend(reply[4:4+count])
        return bytes(data)

    def get_macro_buffer(self, offset, count):
        """Read a published logical macro range through VIA 0x0E.

        The firmware intentionally hides in-progress upload data from this
        getter. During an upload, verify physical bytes with read_code() at
        pack.NVM_START + pack.MACRO_ADDR + offset instead.
        """
        require(0 <= offset <= self._macro_size() and 0 <= count <= 28 and offset <= self._macro_size()-count,
                'Invalid macro read range')
        if count == 0:
            return b''
        packet = self.packet(14, offset >> 8, offset & 255, count)
        reply = self.exchange(packet)
        require(reply[:4] == packet[:4], 'Macro getter header mismatch')
        return reply[4:4+count]

    def macro_view(self, nvm):
        """Protocol hides stale tail after the published logical upload length.

        dynamic_keymap_macro_get_buffer uses ak820_macro_length(), not the
        physical allocation size. Busy or invalid metadata is a hard failure.
        """
        metadata = self._validate_nvm(nvm)
        start = metadata['macro_addr']
        length = metadata['published_macro_length']
        return nvm[start:start+length] + bytes(metadata['macro_size']-length)

    def rgb_mode(self):
        reply = self.exchange(self.packet(8, 0x41))
        require(reply[:2] == b'\x08\x41', 'RGB mode response mismatch')
        return reply[2:8]

    @owned_setter
    def set_rgb_mode(self, mode):
        self._require_writes()
        require(isinstance(mode, (bytes, bytearray)) and len(mode) == 6, 'RGB mode requires six bytes')
        packet = self.packet(7, 0x41, *mode)
        return self.exchange(packet) == packet

    def get_layout_options(self):
        reply = self.exchange(self.packet(2, 2))
        require(reply[:2] == b'\x02\x02', 'Layout options response mismatch')
        require(reply[2:5] == bytes(3), 'Layout options exceed the persisted one-byte field')
        return int.from_bytes(reply[2:6], 'big')

    @owned_setter
    def set_layout_options(self, value):
        self._require_writes()
        require(0 <= value <= 0xFF, 'Layout options must fit the persisted one-byte field')
        packet = self.packet(3, 2, value >> 24, (value >> 16) & 255, (value >> 8) & 255, value & 255)
        return self.exchange(packet) == packet

    @owned_setter
    def upload_macro_chunk(self, offset, data):
        """Upload one existing VIA macro chunk; caller must satisfy Vial unlock."""
        self._require_writes()
        require(isinstance(data, (bytes, bytearray)) and 1 <= len(data) <= 28
                and 0 <= offset <= self._macro_size()-len(data), 'Invalid macro upload chunk')
        packet = self.packet(15, offset >> 8, offset & 255, len(data), *data)
        return self.exchange(packet) == packet

    @owned_setter
    def save_rgb(self):
        """Persist current VialRGB values through VIA lighting-save command."""
        self._require_writes()
        packet = self.packet(9)
        return self.exchange(packet) == packet

    def rgb(self):
        def query(command, *args):
            reply = self.exchange(self.packet(8, command, *args))
            require(reply[:2] == bytes((8, command)), 'RGB getter header mismatch')
            return reply[2:]
        info = query(0x40)
        require(int.from_bytes(info[:2], 'little') == 1, 'VialRGB version mismatch')
        require(int.from_bytes(query(0x43)[:2], 'little') == 82, 'RGB LED count mismatch')
        effects, previous = [], 0
        while True:
            result = query(0x42, previous & 255, previous >> 8)
            values = [int.from_bytes(result[i:i+2], 'little') for i in range(0, 30, 2)]
            values = [v for v in values if v != 65535]
            if not values: break
            require(all(v > previous for v in values) and values == sorted(set(values)), 'Invalid RGB effect page')
            effects.extend(values); previous = values[-1]
            require(len(effects) <= 256, 'RGB effect list too long')
        require(effects, 'RGB effect list empty')
        leds = [list(query(0x44, i, 0)[:5]) for i in range(82)]
        require(all(led[2] == 4 and 0 <= led[3] < 16 and 0 <= led[4] < 8 for led in leds), 'Invalid LED metadata')
        require(len({tuple(led[3:5]) for led in leds}) == 82, 'Duplicate LED matrix positions')
        mode = query(0x41)[:6]
        require(int.from_bytes(mode[:2], 'little') in [0]+effects, 'RGB mode unsupported')
        # Hue/saturation/value/speed have a stable persistent representation.
        nvm = self.read_nvm()
        require(mode[5] <= info[2], 'RGB brightness outside firmware limit')
        return {'effects': effects, 'leds': leds, 'mode_hex': mode.hex(), 'info_hex': info[:3].hex(),
                'saved_rgb_config_hex': nvm[24:32].hex(),
                'RAM_matches_saved_hsv_speed': mode[2:] == bytes((nvm[28], nvm[25], nvm[26], nvm[27]))}

    def direct_info(self):
        """Negotiate actual Direct support; untouched old-image replies are unavailable."""
        reply = self.exchange(self.packet(8, 0x45))
        require(reply[:2] == b'\x08\x45', 'Direct info header mismatch')
        if reply[2:4] != b'AD':
            return None
        require(reply[4:12] == bytes((1, 3, 82, 1, 1, 160, 7, 8))
                and int.from_bytes(reply[12:14], 'little') == 1000, 'Unsupported Direct capability contract')
        return {'version': 1, 'capabilities': 3, 'count': 82, 'encoding': 'HSV8',
                'mapping': 1, 'maximum_brightness': 160, 'read_chunk': 7,
                'upload_chunk': 8, 'timeout_ms': 1000}

    def direct_status(self):
        if self.direct_info() is None:
            return None
        return self._direct_status()

    def _direct_status(self):
        reply = self.exchange(self.packet(8, 0x47))
        require(reply[:2] == b'\x08\x47' and reply[2] <= 6 and reply[3] <= 82
                and not reply[10] & ~7, 'Malformed Direct status')
        return {'state': reply[2], 'coverage': reply[3],
                'frame_id': int.from_bytes(reply[4:6], 'little'),
                'generation': int.from_bytes(reply[6:10], 'little'), 'flags': reply[10]}

    def direct_snapshot(self, *, attempts=3):
        require(type(attempts) is int and 1 <= attempts <= 3, 'Invalid Direct snapshot attempt bound')
        info = self.direct_info()
        if info is None:
            return None
        for _ in range(attempts):
            generation = self._direct_status()['generation']
            hsv = bytearray()
            for first in range(0, 82, 7):
                count = min(7, 82-first)
                reply = self.exchange(self.packet(8, 0x46, *generation.to_bytes(4, 'little'), first, count))
                require(reply[:2] == b'\x08\x46' and reply[3:5] == bytes((first,count))
                        and not reply[5] & ~7, 'Malformed Direct read response')
                actual = int.from_bytes(reply[6:10], 'little')
                if reply[2] == 3:
                    break
                require(reply[2] == 0 and actual == generation, 'Direct read failed or generation mismatch')
                hsv.extend(reply[10:10+count*3])
            else:
                status = self._direct_status()
                if status['generation'] == generation:
                    require(all(v <= 160 for v in hsv[2::3]), 'Direct palette brightness outside limit')
                    return {'format': 'ak820-direct-ram-1', 'capability': info,
                            'generation': generation, 'flags': status['flags'], 'hsv_hex': hsv.hex()}
        raise ValueError('Direct palette changed during bounded snapshot')

    @owned_setter
    def _direct_set(self, command, payload):
        self._require_writes()
        packet = self.packet(7, command, *payload)
        reply = self.exchange(packet)
        require(reply[:2] == packet[:2] and reply[3:] == packet[3:], 'Direct setter ACK mismatch')
        require(reply[2] == 0, 'Direct setter failed: status ' + str(reply[2]))
        return True

    @owned_setter
    def direct_abort(self, frame_id):
        self._require_writes()
        require(type(frame_id) is int and 1 <= frame_id <= 65535, 'Invalid Direct frame ID')
        require(self.direct_info() is not None, 'Direct unavailable')
        return self._direct_set(0x46, frame_id.to_bytes(2, 'little'))

    @owned_setter
    def set_direct_frame(self, hsv, *, frame_id, expected_generation):
        """Commit a full RAM frame; clamp each V byte to negotiated maximum 160.

        Input bytes are never modified. Success means accepted; display may be pending.

        Failures stop immediately. No automatic abort, retry or legacy fastset.
        """
        self._require_writes()
        require(isinstance(hsv, bytes) and len(hsv) == 246, 'Direct frame requires 82 HSV triples')
        require(type(frame_id) is int and 1 <= frame_id <= 65535, 'Invalid Direct frame ID')
        require(type(expected_generation) is int and 0 <= expected_generation <= 0xffffffff, 'Invalid Direct generation')
        require(self.direct_info() is not None, 'Direct unavailable')
        # Firmware clamps V to 160 before ACKing each upload chunk. Normalize
        # locally so strict ACK equality compares against the transmitted data.
        hsv = bytes(value if index % 3 != 2 else min(value, 160)
                    for index, value in enumerate(hsv))
        ident = frame_id.to_bytes(2, 'little')
        self._direct_set(0x43, bytes((1,82)) + ident + expected_generation.to_bytes(4,'little'))
        for first in range(0,82,8):
            count = min(8,82-first)
            self._direct_set(0x44, ident + bytes((first,count)) + hsv[first*3:(first+count)*3])
        self._direct_set(0x45, ident)
        status = self._direct_status()
        require(status['frame_id'] == frame_id and status['coverage'] == 82
                and status['generation'] == (expected_generation+1) & 0xffffffff
                and status['state'] in (2,3,4,5), 'Direct commit status mismatch')
        return status
