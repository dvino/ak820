"""Independent in-memory wire model; never imports hid or uses private ROMs."""
import json
import lzma
import struct
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import settings_backup as settings
from ak820_device_protocol import DeviceAPI

p = settings.pack


def base_nvm():
    nvm = bytearray(p.empty_nvm())
    nvm[3] = 1
    nvm[37:40] = settings.extensions.SCHEMA.to_bytes(3, 'little')
    nvm[0x780:0x7b4] = settings.extensions.settings_record(version=4, default_leader=350)
    nvm[24:32] = bytes((5, 0, 255, 80, 96, 255, 0, 0))
    return nvm


def synthetic_profile():
    """Synthetic trusted image, deliberately not flashable on a real keyboard."""
    native = bytearray(b'S' * 65536)
    native[0x27C0:0x27C4] = bytes.fromhex('aa5533cc')
    payload = bytearray(p.APP_END-p.APP_START)
    payload[:p.CODE_END-p.APP_START] = b'\xA3' * (p.CODE_END-p.APP_START)
    payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = base_nvm()
    code_hash = p.digest(payload[:p.CODE_END-p.APP_START])
    payload[p.MANIFEST_START-p.APP_START:] = (p.MAGIC + b'\1\0\0\0' + p.EXTENSION_BUILD_ID.to_bytes(4, 'little') +
        bytes.fromhex(code_hash) + bytes.fromhex(p.digest(base_nvm()))[:16])
    definition = json.loads((settings.ROOT / 'releases/rc6/reference/vial.json').read_text())
    definition_sha = p.digest(settings.canonical(definition))
    ihx_sha = settings.SUPPORTED_IHX
    config = settings.ak820_profiles.configuration('main')
    identity = settings.catalog_settings_identity(config, ihx_sha, code_hash, definition_sha,
        leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 350})
    image = {**identity, 'build_id': p.EXTENSION_BUILD_ID, '_configuration': config}
    return {'payload': bytes(payload), 'backup': bytes(native), 'native_backup': bytes(native),
            'definition': definition, 'code': {}, 'ihx_sha256': ihx_sha,
            'definition_sha256': definition_sha, 'schema': p.EXTENSION_BUILD_ID,
            'code_sha256': code_hash, 'compatible_images': {ihx_sha: image}}


def transition_profiles():
    """Four modeled programs with the same settings contract and NVM schema."""
    old = synthetic_profile()
    middle, new, candidate = dict(old), dict(old), dict(old)
    profiles = [old, middle, new, candidate]
    for index, profile in enumerate(profiles, start=1):
        payload = bytearray(old['payload'])
        payload[:p.CODE_END-p.APP_START] = bytes((0xA3 + index,)) * (p.CODE_END-p.APP_START)
        code_hash = p.digest(payload[:p.CODE_END-p.APP_START])
        at = p.MANIFEST_START-p.APP_START
        payload[at:at+48] = (p.MAGIC + b'\1\0\0\0' + p.EXTENSION_BUILD_ID.to_bytes(4, 'little') +
                             bytes.fromhex(code_hash))
        profile['payload'] = bytes(payload)
        profile['ihx_sha256'] = ('f1c4', 'feac', 'd584', '45f2')[index-1] + '0'*60
        profile['code_sha256'] = code_hash
    old['ihx_sha256'] = 'f1c4' + '0'*60
    config = settings.ak820_profiles.configuration('main')
    marker = {'format': 'ak820-leader-default-1', 'milliseconds': 350}
    images = {}
    for profile in profiles:
        image = settings.catalog_settings_identity(config, profile['ihx_sha256'],
            profile['code_sha256'], profile['definition_sha256'], leader_default=marker)
        images[profile['ihx_sha256']] = {**image, 'build_id': p.EXTENSION_BUILD_ID,
                                         '_configuration': config}
    for profile in profiles:
        profile['compatible_images'] = images
    return old, middle, new, candidate


class WireDevice:
    """Models packet layout and firmware publication, independently of host code."""
    mode_ids = {1: 2, 2: 6, 3: 13, 4: 14, 5: 1, 6: 31}

    def __init__(self, profile, nvm=None):
        self.profile = profile
        self.nvm = bytearray(base_nvm() if nvm is None else nvm)
        self.ram_rgb = bytearray(self.nvm[24:32])
        self.compressed = lzma.compress(json.dumps(profile['definition']).encode())
        self.requests, self.writes = [], []
        self.unlocked = True
        self.unlock_active = False
        self.closed = False
        self.fault = None
        self.heartbeat = 0
        self.dev = self
        self.macro_end = 0
        self.rom_patch = {}

    def rom(self):
        rom = bytearray(self.profile['backup'])
        rom[p.APP_START:p.APP_END] = self.profile['payload']
        rom[p.NVM_START:p.NVM_END] = self.nvm
        for at, value in self.rom_patch.items():
            rom[at] = value
        return bytes(rom)

    def get_feature_report(self, report_id, count):
        self.heartbeat += 1
        return b'\0AKBT\1' + bytes((3, self.heartbeat % 256, 1))

    def _macro_chunk(self, offset, data):
        if not self.unlocked:
            raise AssertionError('firmware rejected locked macro upload')
        if offset == 0:
            self.nvm[2032] = 1
            self.macro_end = self.terms = self.operands = 0
            self.opcode_pending = False
        if offset != self.macro_end:
            raise AssertionError('firmware rejected noncontiguous chunk')
        self.nvm[2048+offset:2048+offset+len(data)] = data
        if not self.nvm[2032]:
            self.macro_end += len(data)
            return
        for value in data:
            if self.terms == 16:
                if value:
                    raise AssertionError('firmware rejected nonzero post-terminator data')
            elif self.opcode_pending:
                if not 1 <= value <= 7:
                    raise AssertionError('firmware rejected opcode')
                self.operands = 1 if value <= 3 else 2
                self.opcode_pending = False
            elif self.operands:
                if not value:
                    raise AssertionError('firmware rejected zero operand')
                self.operands -= 1
            elif value == 0:
                self.terms += 1
            elif value == 1:
                self.opcode_pending = True
            elif value >= 128:
                raise AssertionError('firmware rejected non-ASCII text')
        self.macro_end += len(data)
        if self.terms == 16:
            self.nvm[2032] = 0
            self.nvm[2033:2035] = self.macro_end.to_bytes(2, 'little')

    def raw(self, packet):
        self.requests.append(packet)
        cmd, sub = packet[:2]
        reply = bytearray(packet)
        write = cmd in (3, 5, 7, 9, 15) or (cmd, sub) == (254, 4)
        if write:
            self.writes.append(packet)
        if cmd == 254 and sub == 9:
            config = settings.ak820_profiles.configuration('main')
            cursor = int.from_bytes(packet[2:4], 'little')
            ids = [i for i in config['runtime_qmk_settings'] if i > cursor][:16]
            reply = bytearray(b''.join(i.to_bytes(2, 'little') for i in ids).ljust(32, b'\xff'))
        elif cmd in (253, 254) and sub in (10, 11):
            qsid = int.from_bytes(packet[2:4], 'little')
            key = 'ak820_' + str(qsid) if cmd == 253 else str(qsid)
            values = settings.extensions.decode_settings(bytes(self.nvm[0x780:0x7b4]), version=4)
            if key in settings.extensions.V4_HEADER:
                if sub == 10:
                    value = self.nvm[3] if key == 'ak820_24' else (self.nvm[5] >> 2) & 1
                    return bytes((0, value)) + packet[2:]
                value = packet[4]
                settings.extensions.field_value(key, value, version=4)
                if key == 'ak820_24':
                    self.nvm[3] = value
                else:
                    self.nvm[5] = (self.nvm[5] & ~4) | (value << 2)
                self.writes.append(packet)
                return b'\0' + packet[1:]
            if sub == 10:
                value = settings.extensions.field_value(key, values[key], version=4)
                reply = bytearray(b'\0' + value + bytes(31-len(value)))
            else:
                width = 4 if key == '21' else 1 if key in settings.extensions.V4_BITS else settings.extensions.V4_FIELDS[key][1]
                values[key] = int.from_bytes(packet[4:4+width], 'little')
                self.nvm[0x780:0x7b4] = settings.extensions.settings_record(values, version=4)
                self.writes.append(packet)
                reply[0] = 0
        elif cmd == 254 and sub == 13:
            op, index = packet[2:4]
            at = 0x658 + index*10
            if op == 0:
                reply = bytearray(bytes((8, 8, 8, 8)) + bytes(27) + b'\3')
            elif op in (1, 5, 7):
                kind = 'tap_dance' if op == 1 else 'key_overrides'
                offset = 0x7c0 + index*6 if op == 7 else settings.extensions.slot_offset(kind, index)
                size = 6 if op == 7 else 10
                reply[0] = 0
                reply[1:1+size] = self.nvm[offset:offset+size]
            elif op in (2, 6, 8):
                kind = 'tap_dance' if op == 2 else 'key_overrides'
                offset = 0x7c0 + index*6 if op == 8 else settings.extensions.slot_offset(kind, index)
                size = 6 if op == 8 else 10
                self.writes.append(packet)
                self.nvm[offset:offset+size] = packet[4:4+size]
                reply[0] = 0
            elif op == 3:
                raw = self.nvm[at:at+10]
                data = raw
                reply[0] = 0
                reply[1:11] = data
            elif op == 4:
                self.writes.append(packet)
                self.nvm[at:at+10] = packet[4:14]
                reply[0] = 0
        elif cmd == 253 and sub == 0:
            at, count = int.from_bytes(packet[2:4], 'big'), packet[4]
            reply[5:5+count] = self.rom()[at:at+count]
        elif cmd == 253 and sub == 1:
            reply = bytearray(b'\xfd\1\1\xa8' + bytes(28))
            reply[17] = self.unlocked
            reply[18] = self.unlock_active
        elif cmd == 1:
            reply[1:3] = b'\0\x09'
        elif cmd == 254 and sub == 0:
            reply = bytearray((6).to_bytes(4, 'little') + bytes.fromhex(settings.UID) + b'\1' + bytes(19))
        elif cmd == 254 and sub == 1:
            reply[:4] = len(self.compressed).to_bytes(4, 'little')
        elif cmd == 254 and sub == 2:
            at = int.from_bytes(packet[2:6], 'little') * 32
            reply = bytearray(self.compressed[at:at+32].ljust(32, b'\0'))
        elif cmd == 17:
            reply[1] = 6
        elif cmd in (4, 5):
            at = 64 + packet[1]*256 + packet[2]*16 + packet[3]*2
            if cmd == 4:
                reply[4:6] = self.nvm[at:at+2]
            else:
                self.nvm[at:at+2] = packet[4:6]
        elif cmd == 254 and sub in (3, 4):
            at = 1600 + packet[2]*4
            if sub == 3:
                reply[:4] = self.nvm[at+2:at+4] + self.nvm[at:at+2]
            else:
                at += (1-packet[4])*2
                data = packet[5:7]
                self.nvm[at:at+2] = b'\0\0' if data == b'\x7c\0' and not self.unlocked else data
        elif cmd in (2, 3) and sub == 2:
            if cmd == 2:
                reply[2:6] = self.nvm[40].to_bytes(4, 'big')
            else:
                self.nvm[40] = packet[5]
        elif cmd == 12:
            reply[1] = 16
        elif cmd == 13:
            reply[1:3] = p.MACRO_SIZE.to_bytes(2, 'big')
        elif cmd == 14:
            at, count = int.from_bytes(packet[1:3], 'big'), packet[3]
            length = int.from_bytes(self.nvm[2033:2035], 'little') if not self.nvm[2032] else 0
            reply[4:4+count] = bytes(self.nvm[2048+i] if i < length else 0 for i in range(at, at+count))
        elif cmd == 15:
            self._macro_chunk(int.from_bytes(packet[1:3], 'big'), packet[4:4+packet[3]])
        elif cmd == 7 and sub == 65:
            mode = int.from_bytes(packet[2:4], 'little')
            if mode:
                internal = {value: key for key, value in self.mode_ids.items()}[mode]
                self.ram_rgb[0] = internal*4+1
            else:
                self.ram_rgb[0] &= 252
            self.ram_rgb[1:5] = bytes((packet[5], packet[6], min(packet[7], 160), packet[4]))
        elif cmd == 9:
            self.ram_rgb[6:8] = b'\0\0'
            self.nvm[24:32] = self.ram_rgb
        elif cmd == 8:
            if sub == 64:
                reply[2:5] = b'\1\0\xa0'
            elif sub == 65:
                mode = self.mode_ids[self.ram_rgb[0] >> 2] if self.ram_rgb[0] & 3 else 0
                reply[2:8] = mode.to_bytes(2, 'little') + bytes((self.ram_rgb[4], *self.ram_rgb[1:4]))
            elif sub == 66:
                after = int.from_bytes(packet[2:4], 'little')
                values = [i for i in sorted(set(self.mode_ids.values())) if i > after]
                reply[2:] = b''.join(i.to_bytes(2, 'little') for i in values).ljust(30, b'\xff')
            elif sub == 67:
                reply[2:4] = b'R\0'
            elif sub == 68:
                row, col = settings.PHYSICAL[packet[2]]
                reply[2:7] = bytes((0, 0, 4, row, col))
            else:
                raise AssertionError(packet.hex())
        else:
            raise AssertionError('Unexpected wire request: ' + packet.hex())
        if self.fault:
            self.fault(self, packet, reply)
        return bytes(reply)

    def close(self):
        self.closed = True


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.profile = synthetic_profile()
        # This in-memory model has no HID device. Exercise the private offline
        # planning path; separate tests assert the production gate stays closed.
        for patcher in (patch.object(settings, '_require_live_settings_qualified'),
                        patch.object(settings, 'plan_restore', settings._plan_restore_offline)):
            patcher.start()
            self.addCleanup(patcher.stop)
        # Real boot status uses a deliberate200ms delay between heartbeat reads.
        self.sleep = patch('ak820_device_protocol.time.sleep')
        self.sleep.start()
        self.addCleanup(self.sleep.stop)
        self.next_api = 0

    def api(self, nvm=None, writes=False, profile=None):
        self.next_api += 1
        output = self.root / ('run' + str(self.next_api))
        output.mkdir()
        profile = self.profile if profile is None else profile
        raw = WireDevice(profile, nvm)
        api = DeviceAPI(profile, output, lambda: raw, allow_writes=writes, verification=())
        self.addCleanup(api.close)
        return api, raw

    def backup(self, nvm=None, name='source'):
        api, raw = self.api(nvm)
        saved = settings.export_settings(api, self.root / name, self.profile)
        self.assertEqual(raw.writes, [])
        return saved

    def changed_nvm(self, stream=None, off=False):
        nvm = base_nvm()
        for layer in range(6):
            for index, key in enumerate(settings.PHYSICAL):
                at = 64+layer*256+key[0]*16+key[1]*2
                nvm[at:at+2] = (4+(index+layer) % 26).to_bytes(2, 'big')
            nvm[1600+layer*4:1604+layer*4] = bytes((0, 0xA9, 0, 0xAA))
        nvm[40] = 173
        nvm[24:32] = bytes((2*4+int(not off), 123, 234, 111, 149, 255, 0, 0))
        if stream is not None:
            nvm[2048:2048+len(stream)] = stream
            nvm[2033:2035] = len(stream).to_bytes(2, 'little')
        return nvm

    def test_readonly_export_roundtrips_all_arrays_and_is_never_overwritten(self):
        saved = self.backup(self.changed_nvm(b'ab\0'*16))
        self.assertEqual(len(saved['settings']['keys']), 498)
        self.assertEqual(len(saved['settings']['encoders']), 12)
        self.assertEqual(len(saved['settings']['macros']['commands']), 16)
        api, raw = self.api()
        with self.assertRaisesRegex(ValueError, 'already exists'):
            settings.export_settings(api, saved['path'], self.profile)
        self.assertEqual(raw.requests, [])
        self.assertEqual((saved['path']/'.gitignore').read_bytes(), b'*\n')
        import settings_workflow as workflow
        pinned = workflow.fingerprint(saved['path'])
        self.assertEqual(set(pinned), {*settings.FILES, 'manifest.json'})

    def test_complete_restore_all_six_layers_encoders_binary_macros_and_off_RGB(self):
        macro = b'\1\1\xe0\1\4\xff\x80\1\5\1\xffx\0'
        source = self.changed_nvm(macro*16, off=True)
        saved = self.backup(source)
        api, raw = self.api(writes=True)
        result = settings.restore_settings(api, saved, self.profile)
        self.assertTrue(result['verified'])
        self.assertEqual(sum(packet[0] == 5 for packet in raw.writes), 498)
        self.assertEqual(sum(packet[:2] == b'\xfe\4' for packet in raw.writes), 12)
        self.assertEqual(raw.nvm[24:32], source[24:32])
        rgb_sets = [packet for packet in raw.writes if packet[0] == 7]
        self.assertEqual([int.from_bytes(packet[2:4], 'little') for packet in rgb_sets], [6, 0])
        self.assertEqual(sum(packet[0] == 9 for packet in raw.writes), 1)
        self.assertTrue(Path(result['target_backup']).is_dir())

    def test_4096_bytes_and_published_padding_keep_exact_lengths(self):
        for stream in (b'x'*(p.MACRO_SIZE-16)+bytes(16), b'y\0'*16+bytes(27)):
            with self.subTest(length=len(stream)):
                saved = self.backup(self.changed_nvm(stream), 'macro'+str(len(stream)))
                api, raw = self.api(writes=True)
                # Avoid redundant498 key writes in this macro-specific test.
                target = self.changed_nvm()
                raw.nvm[:] = target
                raw.ram_rgb[:] = target[24:32]
                settings.restore_settings(api, saved, self.profile)
                self.assertEqual(int.from_bytes(raw.nvm[2033:2035], 'little'), len(stream))
                self.assertEqual(raw.nvm[2048:2048+len(stream)], stream)
                packets = [packet for packet in raw.writes if packet[0] == 15]
                self.assertTrue(all(1 <= packet[3] <= 28 for packet in packets))

    def test_stale_macro_tail_is_evidence_only_and_never_uploaded(self):
        nvm = base_nvm()
        nvm[2048+16:] = b'\xff'*(p.MACRO_SIZE-16)
        saved = self.backup(nvm)
        self.assertEqual(saved['settings']['macros']['data_hex'], '00'*16)
        api, raw = self.api(writes=True)
        settings.restore_settings(api, saved, self.profile)
        self.assertFalse(any(packet[0] == 15 for packet in raw.writes))
        self.assertEqual(raw.nvm[2064:], bytes(p.MACRO_SIZE-16))

    def test_backup_hash_and_semantic_edits_are_rejected_before_writes(self):
        saved = self.backup()
        folder = saved['path']
        data = json.loads((folder/'settings.json').read_text())
        data['keys'][0]['keycode'] = 4
        encoded = settings.canonical(data)
        (folder/'settings.json').write_bytes(encoded)
        with self.assertRaisesRegex(ValueError, 'hash/size'):
            settings.validate_backup(folder, self.profile)
        manifest = json.loads((folder/'manifest.json').read_text())
        manifest['files']['settings.json'] = settings._record(encoded)
        (folder/'manifest.json').write_bytes(settings.canonical(manifest))
        with self.assertRaisesRegex(ValueError, 'JSON differs'):
            settings.validate_backup(folder, self.profile)
        with self.assertRaisesRegex(ValueError, 'manifest changed'):
            settings.validate_backup(folder, self.profile, saved['identity'])

    def test_unknown_schema_device_and_unsafe_json_paths_are_rejected(self):
        saved = self.backup()
        original = (saved['path']/'manifest.json').read_bytes()
        for change in ({'format': 'new'}, {'nvm_schema': 0x082001}, {'device': dict(settings.DEVICE, pid=1)},
                       {'source_ihx_sha256': '0'*64}, {'files': {'../outside': {}}}):
            with self.subTest(change=change):
                manifest = json.loads(original)
                manifest.update(change)
                (saved['path']/'manifest.json').write_bytes(settings.canonical(manifest))
                with self.assertRaises(ValueError):
                    settings.validate_backup(saved['path'], self.profile)
        (saved['path']/'manifest.json').write_bytes(b'{"format":"a","format":"b"}')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            settings.validate_backup(saved['path'], self.profile)

    def test_unrestorable_fields_block_preflight(self):
        cases = {'direct': (24, 21), 'direct-off': (24, 20), 'flags': (29, 4),
                 'padding': (30, 1), 'header-neighbor': (5, 1), 'unknown-keycode': (64, 0xFF)}
        for name, (offset, value) in cases.items():
            with self.subTest(case=name):
                nvm = base_nvm()
                nvm[offset] = value
                saved = self.backup(nvm, name)
                with self.assertRaisesRegex(ValueError, 'cannot be restored'):
                    settings.plan_restore(saved, self.profile)
        saved = self.backup(self.changed_nvm(b'z\0'*16+bytes(28)), 'padding28')
        with self.assertRaisesRegex(ValueError, 'padding'):
            settings.plan_restore(saved, self.profile)

    def test_v4_header_setters_preserve_record_and_neighbors_and_reapply(self):
        nvm = base_nvm()
        nvm[5] = 0x14
        api, raw = self.api(nvm, writes=True)
        before = bytes(raw.nvm)
        self.assertTrue(api.set_setting('ak820_24', 8))
        self.assertTrue(api.set_setting('ak820_25', 0))
        expected = bytearray(before)
        expected[3], expected[5] = 8, 0x10
        self.assertEqual(bytes(raw.nvm), bytes(expected))
        for qsid, value in (('ak820_24', 8), ('ak820_25', 0)):
            count = len(raw.writes)
            self.assertTrue(api.set_setting(qsid, value))
            self.assertEqual(len(raw.writes), count + 1)
            self.assertEqual(bytes(raw.nvm), bytes(expected))
        for qsid, value in (('ak820_24', 0), ('ak820_24', 3), ('ak820_25', 2)):
            count = len(raw.writes)
            with self.assertRaises(ValueError): api.set_setting(qsid, value)
            self.assertEqual(len(raw.writes), count)

    def test_v4_header_setter_stops_on_bad_ack_or_neighbor_readback(self):
        for fault in ('ack', 'echo', 'neighbor'):
            with self.subTest(fault=fault):
                api, raw = self.api(base_nvm(), writes=True)
                original = raw.raw
                def respond(packet):
                    reply = original(packet)
                    if fault == 'echo':
                        if packet[:4] == b'\xfd\x0a\x18\x00':
                            return reply[:2] + bytes(30)
                    elif packet[:4] == b'\xfd\x0b\x18\x00':
                        if fault == 'ack':
                            return b'\xff' + reply[1:]
                        raw.nvm[5] ^= 0x10
                    return reply
                raw.raw = respond
                with self.assertRaisesRegex(ValueError, 'ACK mismatch|echo mismatch|neighboring bytes differ'):
                    api.set_setting('ak820_24', 2)
                self.assertEqual(sum(p[:4] == b'\xfd\x0b\x18\x00' for p in raw.requests), 1)

    def test_v4_restore_all_alt_repeat_rows_with_header_and_neighbor_guards(self):
        source = base_nvm()
        source[3], source[5] = 16, source[5] | 4
        for i in range(8):
            source[0x7c0+i*6:0x7c6+i*6] = bytes((4+i, 0, 25-i, 0, i, 10))
        saved = self.backup(source)
        target = base_nvm()
        target[0x7c6:0x7cc] = source[0x7c6:0x7cc]
        api, raw = self.api(target, writes=True)
        self.assertTrue(settings.restore_settings(api, saved, self.profile)['verified'])
        self.assertEqual(raw.nvm, source)
        packets = [p for p in raw.writes if p[:3] == bytes((254, 13, 8))]
        self.assertEqual([p[3] for p in packets], [0, 2, 3, 4, 5, 6, 7])
        for packet in packets:
            at = 0x7c0 + 6 * packet[3]
            self.assertEqual(packet[4:], source[at:at+6] + bytes(22))

    def test_v4_alt_repeat_restore_stops_after_first_failed_row(self):
        source = base_nvm()
        source[0x7c0:0x7cc] = bytes.fromhex('04000500000a060007000008')
        saved = self.backup(source)
        for fault in ('ack', 'neighbor'):
            with self.subTest(fault=fault):
                api, raw = self.api(writes=True)
                original = raw.raw

                def respond(packet):
                    reply = original(packet)
                    if packet[:4] == bytes((254, 13, 8, 0)):
                        if fault == 'ack':
                            return bytes((255,)) + reply[1:]
                        raw.nvm[0x7ef] ^= 8
                    return reply

                raw.raw = respond
                with self.assertRaisesRegex(ValueError, 'Alt Repeat .*mismatch|Alt Repeat .*differ'):
                    settings.restore_settings(api, saved, self.profile)
                packets = [p for p in raw.writes if p[:3] == bytes((254, 13, 8))]
                self.assertEqual([p[3] for p in packets], [0])
                self.assertEqual(raw.writes[-1], packets[0])

    def test_v4_header_preferences_restore_preflight_and_neighbor_guard(self):
        nvm = base_nvm()
        nvm[3], nvm[5] = 8, 4
        saved = self.backup(nvm, 'header-preferences')
        plan = settings.plan_restore(saved, self.profile)
        values = plan['extension_data']['qmk_settings']
        self.assertEqual((values['ak820_24'], values['ak820_25']), (8, 1))
        nvm[5] |= 0x10
        saved = self.backup(nvm, 'header-neighbor')
        with self.assertRaisesRegex(ValueError, 'Core NVM'):
            settings.plan_restore(saved, self.profile)

    def test_malformed_macro_streams_fail_before_export_publish(self):
        for number, stream in enumerate((b'\1\4\xff\0'+bytes(16), b'\1\xff'+bytes(16),
                                         b'x\0'*15, b'\x80'+bytes(16), bytes(16)+b'x')):
            nvm = base_nvm()
            nvm[2048:2048+len(stream)] = stream
            nvm[2033:2035] = len(stream).to_bytes(2, 'little')
            api, raw = self.api(nvm)
            output = self.root/('bad'+str(number))
            with self.assertRaises(ValueError):
                settings.export_settings(api, output, self.profile)
            self.assertFalse(output.exists())
            self.assertEqual(raw.writes, [])

    def test_unsaved_RGB_and_changing_NVM_stop_readonly_export(self):
        api, raw = self.api()
        raw.ram_rgb[1] = 1
        with self.assertRaisesRegex(ValueError, 'RGB RAM'):
            settings.export_settings(api, self.root/'unsaved', self.profile)
        self.assertEqual(raw.writes, [])
        api, raw = self.api()
        def change(device, packet, reply):
            if packet[0] == 4:
                device.nvm[40] = 1
        raw.fault = change
        with self.assertRaises(ValueError):
            settings.export_settings(api, self.root/'changing', self.profile)
        self.assertEqual(raw.writes, [])

    def test_code_marker_journal_and_storage_faults_stop_before_publication(self):
        for name, at in (('code', p.APP_START), ('helper', p.ERASE_START), ('marker', 0x27C0),
                         ('protected', 0), ('journal', p.NVM_END+64)):
            api, raw = self.api()
            raw.rom_patch[at] = raw.rom()[at] ^ 1
            with self.subTest(name=name), self.assertRaises(ValueError):
                settings.export_settings(api, self.root/name, self.profile)
            self.assertFalse((self.root/name).exists())
        api, raw = self.api()
        raw.fault = lambda _, packet, reply: reply.__setitem__(10, 1) if packet[:2] == b'\xfd\1' else None
        with self.assertRaises(ValueError):
            settings.export_settings(api, self.root/'storage', self.profile)

    def test_failure_on_each_write_class_stops_without_retry_or_followup(self):
        stream = b'macro text\0'*16
        saved = self.backup(self.changed_nvm(stream))
        for command in (5, 254, 3, 15, 7, 9):
            with self.subTest(command=command):
                api, raw = self.api(writes=True)
                def failure(device, packet, reply):
                    if packet[0] == command and packet in device.writes:
                        raise TimeoutError('ACK lost after commit')
                raw.fault = failure
                with self.assertRaises(TimeoutError):
                    settings.restore_settings(api, saved, self.profile)
                self.assertEqual(raw.writes[-1][0], command)
                self.assertEqual(sum(packet[0] == command for packet in raw.writes), 1)
                if command == 15:
                    self.assertEqual(raw.nvm[2032], 1)

    def test_file_change_and_cancel_between_plan_and_first_write(self):
        saved = self.backup(self.changed_nvm())
        api, raw = self.api(writes=True)
        def cancel(stage):
            raise RuntimeError('cancelled')
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):
            settings.restore_settings(api, saved, self.profile, before_write=cancel)
        self.assertEqual(raw.writes, [])
        api, raw = self.api(writes=True)
        # Coherent file change after the initial plan must be caught on next write.
        def change_after_first(device, packet, reply):
            if packet[0] == 5:
                with (saved['path']/'read-log.jsonl').open('ab') as trace:
                    trace.write(b'changed')
        raw.fault = change_after_first
        with self.assertRaisesRegex(ValueError, 'hash/size'):
            settings.restore_settings(api, saved, self.profile)
        self.assertEqual(len(raw.writes), 1)

    def test_locked_or_readonly_target_never_receives_a_setter(self):
        saved = self.backup(self.changed_nvm())
        for writable, unlocked in ((False, True), (True, False)):
            api, raw = self.api(writes=writable)
            raw.unlocked = unlocked
            with self.assertRaises(ValueError):
                settings.restore_settings(api, saved, self.profile)
            self.assertEqual(raw.writes, [])

    def test_successful_ACK_with_corrupt_durable_key_stops_after_one_setter(self):
        saved = self.backup(self.changed_nvm())
        api, raw = self.api(writes=True)
        def corrupt(device, packet, reply):
            if packet[0] == 5:
                at = 64 + packet[1]*256 + packet[2]*16 + packet[3]*2
                device.nvm[at+1] ^= 1
        raw.fault = corrupt
        with self.assertRaisesRegex(ValueError, 'Key readback differs'):
            settings.restore_settings(api, saved, self.profile)
        self.assertEqual(len(raw.writes), 1)

    def test_backup_changed_inside_write_guard_is_rejected_before_setter(self):
        saved = self.backup(self.changed_nvm())
        api, raw = self.api(writes=True)
        def change(stage):
            with (saved['path']/'read-log.jsonl').open('ab') as trace:
                trace.write(b'changed')
        with self.assertRaisesRegex(ValueError, 'hash/size'):
            settings.restore_settings(api, saved, self.profile, before_write=change)
        self.assertEqual(raw.writes, [])

    def test_keycodes_include_protected_boot_but_reject_unknown_features(self):
        for value in (0, 1, 4, 0xA9, 0xE7, 0x0100, 0x0129, 0x5225, 0x770F, 0x7C00, 0x7C7A):
            self.assertTrue(settings.keycode_supported(value), hex(value))
        for value in (True, -1, 65536, 0xFFFF, 0x5226, 0x7710, 0x5700, 0x7E40):
            self.assertFalse(settings.keycode_supported(value), str(value))

    def test_approved_old_backup_restores_to_new_program_and_preserves_provenance(self):
        old, middle, new, candidate = transition_profiles()
        source_nvm = self.changed_nvm()
        api, raw = self.api(source_nvm, profile=old)
        saved = settings.export_settings(api, self.root/'old-source', old)
        self.assertEqual(saved['source_identity'], (old['ihx_sha256'], old['code_sha256']))
        self.assertEqual(saved['manifest']['source_ihx_sha256'], old['ihx_sha256'])
        self.assertEqual(saved['manifest']['code_sha256'], old['code_sha256'])

        api, raw = self.api(writes=True, profile=candidate)
        with self.assertRaisesRegex(ValueError, 'migration between images'):
            settings.restore_settings(api, saved, candidate)
        self.assertEqual(raw.writes, [])

    def test_four_profile_transition_matrix_all_sixteen_pairs(self):
        profiles = transition_profiles()
        for source_rank, source in enumerate(profiles):
            source_api, _ = self.api(self.changed_nvm(), profile=source)
            saved = settings.export_settings(source_api, self.root/f'matrix-source-{source_rank}', source)
            for target_rank, target in enumerate(profiles):
                with self.subTest(source=source_rank, target=target_rank):
                    if source_rank == target_rank:
                        self.assertIsInstance(settings.plan_restore(saved, target), dict)
                    else:
                        with self.assertRaisesRegex(ValueError, 'migration between images'):
                            settings.plan_restore(saved, target)

    def test_candidate_backup_cannot_be_restored_to_legacy_profile(self):
        old, middle, new, candidate = transition_profiles()
        api, _ = self.api(self.changed_nvm(), profile=candidate)
        saved = settings.export_settings(api, self.root/'candidate-source', candidate)
        self.assertEqual(saved['source_identity'], (candidate['ihx_sha256'], candidate['code_sha256']))
        with self.assertRaisesRegex(ValueError, 'migration between images'):
            settings.plan_restore(saved, old)

    def test_candidate_restore_rejects_legacy_target_snapshot_before_setters(self):
        old, middle, new, candidate = transition_profiles()
        source_api, _ = self.api(self.changed_nvm(), profile=old)
        saved = settings.export_settings(source_api, self.root/'legacy-source', old)
        target_api, raw = self.api(self.changed_nvm(), writes=True, profile=old)
        with self.assertRaisesRegex(ValueError, 'Target firmware differs'):
            settings.restore_settings(target_api, saved, candidate)
        self.assertEqual(raw.writes, [])

    def test_compatible_code_with_forged_manifest_identity_is_rejected(self):
        old, middle, new, candidate = transition_profiles()
        api, _ = self.api(profile=old)
        saved = settings.export_settings(api, self.root/'forged', old)
        manifest_path = saved['path']/'manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['source_ihx_sha256'] = new['ihx_sha256']
        manifest['files']['before-full-rom.bin'] = settings._record(saved['rom'])
        manifest_path.write_bytes(settings.canonical(manifest))
        with self.assertRaisesRegex(ValueError, 'Unsupported backup firmware'):
            settings.validate_backup(saved['path'], candidate)

    def test_image_with_wrong_embedded_manifest_header_is_rejected(self):
        old, middle, new, candidate = transition_profiles()
        api, _ = self.api(profile=old)
        saved = settings.export_settings(api, self.root/'bad-header', old)
        rom = bytearray(saved['rom'])
        rom[p.MANIFEST_START] ^= 1
        rom_path = saved['path']/'before-full-rom.bin'
        rom_path.write_bytes(rom)
        manifest_path = saved['path']/'manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['files']['before-full-rom.bin'] = settings._record(bytes(rom))
        manifest_path.write_bytes(settings.canonical(manifest))
        with self.assertRaisesRegex(ValueError, 'Application manifest'):
            settings.validate_backup(saved['path'], candidate)

    def test_running_old_compatible_image_is_not_accepted_as_final_candidate(self):
        old, middle, new, candidate = transition_profiles()
        api, _ = self.api(profile=old)
        saved = settings.export_settings(api, self.root/'old-final', old)
        with self.assertRaisesRegex(ValueError, 'Final running firmware'):
            settings.verify_restore(api, saved, candidate)


class FullFeatureTests(unittest.TestCase):
    setUp = SettingsTests.setUp
    api = SettingsTests.api

    def full(self):
        old, _, _, full = transition_profiles()
        return old, full

    def test_exact_optional_keycode_domain(self):
        for code in (0x7011, 0x7012, 0x7013, 0x7C1A, 0x7C1B, 0x7C1E):
            self.assertFalse(settings.keycode_supported(code))
            self.assertTrue(settings.keycode_supported(code, features=settings.FULL_FEATURES))
        for code in (0x7010, 0x7014, 0x7C18, 0x7C19, 0x7C1C, 0x7C1D, 0x5280, 0x7C5A):
            self.assertFalse(settings.keycode_supported(code, features=settings.FULL_FEATURES, compact_controls_version=1))
        with self.assertRaisesRegex(ValueError, 'Unknown settings feature'):
            settings.keycode_supported(4, features=['future'])

    def test_full_matrix_encoder_assignments_roundtrip(self):
        _, full = self.full()
        nvm = base_nvm()
        codes = (0x52A2, 0x7011, 0x7012, 0x7013, 0x7C1A, 0x7C1B, 0x7C1E)
        for index, code in enumerate(codes):
            at = DeviceAPI.key_offset(0, settings.PHYSICAL[index])
            nvm[at:at+2] = code.to_bytes(2, 'big')
        for direction, code in enumerate((0x7013, 0x7C1E)):
            at = DeviceAPI.encoder_offset(0, direction)
            nvm[at:at+2] = code.to_bytes(2, 'big')
        api, _ = self.api(nvm, profile=full)
        saved = settings.export_settings(api, self.root/'full', full)
        target, raw = self.api(writes=True, profile=full)
        settings.restore_settings(target, saved, full)
        for index, code in enumerate(codes):
            self.assertEqual(target.get_key(0, settings.PHYSICAL[index]), code)
        self.assertEqual(target.get_encoder(0, 0), 0x7013)
        self.assertEqual(target.get_encoder(0, 1), 0x7C1E)

    def test_earlier_image_cannot_move_to_current(self):
        old, full = self.full()
        api, _ = self.api(profile=old)
        saved = settings.export_settings(api, self.root/'old-full', old)
        with self.assertRaisesRegex(ValueError, 'migration between images'):
            settings.plan_restore(saved, full)


class WorkFeatureTests(FullFeatureTests):
    def test_distinct_image_rejects_both_encoder_directions_before_writes(self):
        full, _, _, work = transition_profiles()
        nvm = base_nvm()
        for direction, code in enumerate((0x7013, 0x7C1E)):
            at = DeviceAPI.encoder_offset(0, direction)
            nvm[at:at+2] = code.to_bytes(2, 'big')
        api, _ = self.api(nvm, profile=full)
        saved = settings.export_settings(api, self.root/'full-to-work', full)
        with self.assertRaisesRegex(ValueError, 'migration between images'):
            settings.plan_restore(saved, work)

    def test_distinct_image_rejects_reverse_transition(self):
        full, _, _, work = transition_profiles()
        api, _ = self.api(profile=work)
        saved = settings.export_settings(api, self.root/'work-source', work)
        with self.assertRaisesRegex(ValueError, 'migration between images'):
            settings.plan_restore(saved, full)


class ComboTests(unittest.TestCase):
    setUp = SettingsTests.setUp
    api = SettingsTests.api
    def candidate(self):
        old, middle, new, candidate = transition_profiles()
        candidate['compatible_images'][candidate['ihx_sha256']]['combos_version'] = 2
        return old, candidate

    def test_combo_nonempty_roundtrip_and_explicit_clear(self):
        _, candidate = self.candidate()
        data = bytes.fromhex('04000500000000000600')
        source = base_nvm()
        source[0x658:0x662] = DeviceAPI.stored_combo(data, version=2)
        api, _ = self.api(source, profile=candidate)
        backup = settings.export_settings(api, self.root/'combo', candidate)
        target, raw = self.api(writes=True, profile=candidate)
        stages = []
        with patch.object(target, 'set_combo', wraps=target.set_combo) as setter:
            settings.restore_settings(target, backup, candidate, before_write=stages.append)
        self.assertTrue(setter.called)
        self.assertGreaterEqual(stages.count('combo:0'), 3)
        self.assertFalse(hasattr(target, '_before_setter'))
        self.assertEqual(target.get_combo(0), data)
        empty, _ = self.api(profile=candidate)
        clear = settings.export_settings(empty, self.root/'clear', candidate)
        settings.restore_settings(target, clear, candidate)
        self.assertEqual(raw.nvm[0x658:0x662], DeviceAPI.stored_combo(bytes(10), version=2))

    def test_restore_wires_target_guard_through_combo_internal_read(self):
        import ak820 as host
        import settings_workflow as workflow
        _, candidate = self.candidate()
        nvm = base_nvm()
        nvm[0x658:0x662] = DeviceAPI.stored_combo(bytes.fromhex('04000500000000000600'), version=2)
        source, _ = self.api(nvm, profile=candidate)
        saved = settings.export_settings(source, self.root/'race-source', candidate)
        target, raw = self.api(writes=True, profile=candidate)
        fresh = settings.export_settings(target, self.root/'race-target', candidate)
        pinned = workflow.fingerprint(fresh['path'])
        original_setter = target.set_combo
        count_before = []
        def invoke(*args):
            count_before.append(len(raw.writes))
            def corrupt(_device, packet, _reply):
                if packet[:2] == b'\xfd\x01':
                    path = fresh['path'] / 'settings.json'
                    path.write_bytes(path.read_bytes() + b' ')
            raw.fault = corrupt
            return original_setter(*args)
        def guard(_stage):
            workflow.check_backup(host, fresh['path'], pinned, candidate, fresh['identity'])
        with patch.object(target, 'set_combo', side_effect=invoke):
            with self.assertRaisesRegex(ValueError, 'Backup hash/size mismatch'):
                settings.restore_settings(target, saved, candidate, before_write=guard, target_backup=fresh)
        self.assertEqual(len(count_before), 1)
        self.assertEqual(len(raw.writes), count_before[0])
        self.assertFalse(any(packet.startswith(b'\xfe\x0d\x04') for packet in raw.requests))
        self.assertFalse(hasattr(target, '_before_setter'))

    def test_restore_checks_both_backups_without_callback_during_internal_read(self):
        _, candidate = self.candidate()
        for which in ('source', 'target'):
            with self.subTest(which=which):
                nvm = base_nvm()
                nvm[0x658:0x662] = DeviceAPI.stored_combo(bytes.fromhex('04000500000000000600'), version=2)
                source, _ = self.api(nvm, profile=candidate)
                saved = settings.export_settings(source, self.root/('src-'+which), candidate)
                target, raw = self.api(writes=True, profile=candidate)
                fresh = settings.export_settings(target, self.root/('tgt-'+which), candidate)
                original_setter = target.set_combo; prior = []
                def invoke(*args):
                    prior.append(len(raw.writes))
                    def corrupt(_device, packet, _reply):
                        if packet[:2] == b'\xfd\x01':
                            path = (saved if which == 'source' else fresh)['path'] / 'settings.json'
                            path.write_bytes(path.read_bytes() + b' ')
                    raw.fault = corrupt
                    return original_setter(*args)
                with patch.object(target, 'set_combo', side_effect=invoke):
                    with self.assertRaisesRegex(ValueError, 'Backup hash/size mismatch'):
                        settings.restore_settings(target, saved, candidate, target_backup=fresh)
                self.assertEqual(len(prior), 1)
                self.assertEqual(len(raw.writes), prior[0])
                self.assertFalse(any(packet.startswith(b'\xfe\x0d\x04') for packet in raw.requests))
                self.assertFalse(hasattr(target, '_before_setter'))

    def test_prior_guard_chaining_reentrancy_and_ownership(self):
        import threading
        _, candidate = self.candidate()
        for case in ('success', 'error', 'nested', 'concurrent'):
            with self.subTest(case=case):
                nvm = base_nvm()
                nvm[0x658:0x662] = DeviceAPI.stored_combo(bytes.fromhex('04000500000000000600'), version=2)
                source, _ = self.api(nvm, profile=candidate)
                saved = settings.export_settings(source, self.root/('guard-src-'+case), candidate)
                target, raw = self.api(writes=True, profile=candidate)
                fresh = settings.export_settings(target, self.root/('guard-tgt-'+case), candidate)
                calls = []; failures = []
                def prior():
                    calls.append(1)
                    if case == 'error': raise ValueError('prior guard failure')
                    if case == 'nested': target.set_key(0, (0, 0), 4)
                    if case == 'concurrent':
                        def other():
                            try: target.set_key(0, (0, 0), 4)
                            except ValueError as error: failures.append(str(error))
                        thread = threading.Thread(target=other); thread.start(); thread.join(timeout=2)
                        self.assertFalse(thread.is_alive())
                target._before_setter = prior
                if case in ('error', 'nested'):
                    with self.assertRaisesRegex(ValueError, 'prior guard failure' if case == 'error' else 'Reentrant setter'):
                        settings.restore_settings(target, saved, candidate, target_backup=fresh)
                    self.assertEqual(raw.writes, [])
                else:
                    settings.restore_settings(target, saved, candidate, target_backup=fresh)
                self.assertTrue(calls)
                self.assertIs(target._before_setter, prior)
                if case == 'concurrent':
                    self.assertTrue(failures)
                    self.assertTrue(all('owned by another operation' in error for error in failures))

    def test_preliminary_callback_cannot_nest_setter_and_preserves_guard(self):
        _, candidate = self.candidate()
        for prior in ('absent', 'none', 'callable'):
            for callback_index in (1, 2, 3):
                with self.subTest(prior=prior, callback=callback_index):
                    nvm = base_nvm()
                    nvm[0x658:0x662] = DeviceAPI.stored_combo(bytes.fromhex('04000500000000000600'), version=2)
                    source, _ = self.api(nvm, profile=candidate)
                    saved = settings.export_settings(source, self.root/f'pre-src-{prior}-{callback_index}', candidate)
                    target, raw = self.api(writes=True, profile=candidate)
                    fresh = settings.export_settings(target, self.root/f'pre-tgt-{prior}-{callback_index}', candidate)
                    original = lambda: None
                    if prior != 'absent': target._before_setter = None if prior == 'none' else original
                    calls = []
                    def callback(_stage):
                        calls.append(1)
                        if len(calls) == callback_index: target.set_key(0, (0, 0), 4)
                    with self.assertRaisesRegex(ValueError, 'Reentrant setter'):
                        settings.restore_settings(target, saved, candidate, before_write=callback, target_backup=fresh)
                    self.assertEqual(raw.writes, [])
                    self.assertEqual(hasattr(target, '_before_setter'), prior != 'absent')
                    if prior != 'absent': self.assertIs(target._before_setter, None if prior == 'none' else original)

    def test_prior_setter_guard_cannot_start_nested_restore(self):
        _, candidate = self.candidate()
        source, _ = self.api(profile=candidate)
        saved = settings.export_settings(source, self.root/'nested-src', candidate)
        target, raw = self.api(writes=True, profile=candidate)
        fresh = settings.export_settings(target, self.root/'nested-tgt', candidate)
        def prior():
            settings.restore_settings(target, saved, candidate, before_write=lambda _stage: None, target_backup=fresh)
        target._before_setter = prior
        with self.assertRaisesRegex(ValueError, 'Reentrant settings restore'):
            target.set_key(0, (0, 0), 4)
        self.assertEqual(raw.writes, [])
        self.assertIs(target._before_setter, prior)
        self.assertFalse(target._guard_active)
        self.assertFalse(target._restore_active)

    def test_setter_ownership_covers_internal_read_before_restore(self):
        import threading
        _, candidate = self.candidate()
        source, _ = self.api(profile=candidate)
        saved = settings.export_settings(source, self.root/'owner-src', candidate)
        target, raw = self.api(writes=True, profile=candidate)
        fresh = settings.export_settings(target, self.root/'owner-tgt', candidate)
        entered = threading.Event(); release = threading.Event(); errors = []
        read = target.read_nvm
        def paused(*args, **kwargs):
            value = read(*args, **kwargs)
            entered.set()
            if not release.wait(5): raise RuntimeError('test timeout')
            return value
        def setter():
            try: target.set_combo(0, bytes.fromhex('04000500000000000600'))
            except Exception as error: errors.append(error)
        with patch.object(target, 'read_nvm', side_effect=paused):
            thread = threading.Thread(target=setter); thread.start()
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(ValueError, 'owned by another operation'):
                    settings.restore_settings(target, saved, candidate, target_backup=fresh)
                self.assertEqual(raw.writes, [])
            finally:
                release.set(); thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(raw.writes), 1)  # The original setter continued after the failed restore.

    def test_operation_guard_blocks_internal_read_races(self):
        import ak820 as host
        import settings_workflow as workflow
        import test_catalog_settings as fixtures
        # The public v4 workflow remains closed. Exercise its lower-level
        # pre-write guard on a simulated current image and offline backup.
        candidate, row = fixtures.profile_for('main', 191)
        fixtures.bind(fixtures.catalog_for(row), candidate)
        folder = self.root / 'guard-target'
        folder.mkdir()
        backup = fixtures.backup_at(folder, candidate)
        nvm = backup['nvm']
        self.assertEqual(candidate['schema'], p.EXTENSION_BUILD_ID)
        p.verify_payload(candidate['payload'], target_build_id=candidate['schema'])
        self.assertEqual(nvm[settings.extensions.SETTINGS_ADDR + 2], 4)
        pinned = workflow.fingerprint(folder)
        # Use a changed value: a v4 Save of the same Auto Shift flags now
        # only checks readback and must not exercise a write guard.
        values = settings.extensions.decode_settings(nvm[0x780:0x7b4], version=4)
        for kind, mode in ((kind, mode) for kind in ('combo', 'extension', 'setting', 'private') for mode in ('backup', 'locked')):
            with self.subTest(kind=kind, mode=mode):
                api, raw = self.api(nvm, writes=True, profile=candidate)
                path = backup['path'] / 'settings.json'
                original = path.read_bytes()
                def corrupt(_device, packet, reply):
                    if packet[:2] == b'\xfd\x01':
                        if mode == 'backup': path.write_bytes(original + b' ')
                        else: reply[17] = 0
                raw.fault = corrupt
                api._before_setter = lambda: workflow.check_backup(host, backup['path'], pinned, candidate, backup['identity'])
                with self.assertRaisesRegex(ValueError, 'Backup hash/size mismatch' if mode == 'backup' else 'Vial locked during pre-write NVM read'):
                    if kind == 'combo': api.set_combo(0, bytes.fromhex('04000500000000000600'))
                    elif kind == 'extension': api.set_extension('tap_dance', 0, bytes(10))
                    elif kind == 'setting': api.set_setting(3, values['3'] ^ 1)
                    else: api.set_setting('ak820_22', values['ak820_22'] ^ 1)
                self.assertTrue(any(packet[:2] == b'\xfd\x01' for packet in raw.requests))
                setter_prefix = {'combo': b'\xfe\x0d\x04', 'extension': b'\xfe\x0d\x02',
                                 'setting': b'\xfe\x0b', 'private': b'\xfd\x0b'}[kind]
                self.assertFalse(any(packet.startswith(setter_prefix) for packet in raw.requests))
                self.assertEqual(raw.writes, [])
                path.write_bytes(original)

    def test_different_image_does_not_clear_candidate_combos(self):
        old, candidate = self.candidate()
        api, _ = self.api(profile=old)
        backup = settings.export_settings(api, self.root/'other-combo', old)
        nvm = base_nvm()
        nvm[0x658:0x662] = DeviceAPI.stored_combo(bytes.fromhex('04000500000000000600'), version=2)
        with self.assertRaisesRegex(ValueError, 'migration between images'):
            settings.plan_restore(backup, candidate, nvm)

    def test_v4_direct_records_and_historical_marker_diagnosis(self):
        import struct
        nvm = base_nvm()
        record = struct.pack('<5H', 0, 4, 0, 5, 0)
        nvm[0x658:0x662] = record
        result = settings.combo_settings(nvm, version=2)
        self.assertEqual(result['version'], 2)
        self.assertEqual(result['entries_hex'][0], record.hex())
        with self.assertRaisesRegex(ValueError, 'marker'):
            settings.combo_settings(nvm, version=1)
        historical = DeviceAPI.stored_combo(struct.pack('<5H', 4, 5, 0, 0, 6))
        nvm[0x658:0x662] = historical
        self.assertEqual(settings.combo_settings(nvm, version=1)['entries_hex'][0],
                         struct.pack('<5H', 4, 5, 0, 0, 6).hex())
        with self.assertRaises(ValueError):
            settings.combo_settings(nvm, version=2)
        nvm[0x658:0x662] = struct.pack('<5H', 4, 0, 4, 0, 6)
        with self.assertRaises(ValueError):
            settings.combo_settings(nvm, version=2)

    def test_restore_combo_failures_stop_at_first_entry(self):
        _, candidate = self.candidate()
        source = base_nvm()
        data = bytes.fromhex('04000500000000000600')
        source[0x658:0x66C] = DeviceAPI.stored_combo(data, version=2)*2
        source_api, _ = self.api(source, profile=candidate)
        backup = settings.export_settings(source_api, self.root/'two-combos', candidate)
        for failure in ('timeout', 'ack', 'getter', 'storage', 'neighbor'):
            api, raw = self.api(writes=True, profile=candidate)
            terminal = []
            def fault(device, packet, reply):
                if packet[:3] == bytes((254, 13, 4)):
                    if failure == 'timeout':
                        terminal.append(packet)
                        raise TimeoutError('model timeout')
                    if failure == 'ack':
                        reply[0] = 255
                        terminal.append(packet)
                    if failure == 'getter':
                        device.nvm[0x658] = 7
                    if failure == 'neighbor':
                        device.nvm[0x6b0] ^= 1
                if device.writes:
                    if failure == 'storage' and packet[:2] == bytes((253, 1)):
                        reply[4] = 1
                        terminal.append(packet)
                    elif failure == 'getter' and packet[:3] == bytes((254, 13, 3)):
                        terminal.append(packet)
                    elif failure == 'neighbor':
                        # Full durable NVM read ends with a clean status packet.
                        if packet[:2] == bytes((253, 1)):
                            terminal.append(packet)
            raw.fault = fault
            with self.subTest(failure=failure):
                with self.assertRaises((ValueError, TimeoutError)):
                    settings.restore_settings(api, backup, candidate)
                self.assertEqual(len(raw.writes), 1)
                self.assertEqual(raw.writes[0][3], 0)
                self.assertTrue(terminal)
                self.assertEqual(raw.requests[-1], terminal[-1])

    def test_combo_fault_stops_without_retry(self):
        _, candidate = self.candidate()
        api, raw = self.api(writes=True, profile=candidate)
        def fault(device, packet, reply):
            if packet[:3] == bytes((254, 13, 4)):
                device.nvm[0x6b0] ^= 1
        raw.fault = fault
        with self.assertRaisesRegex(ValueError, 'neighboring bytes'):
            api.set_combo(0, bytes.fromhex('04000500000000000600'))
        self.assertEqual(len(raw.writes), 1)


class DirectBackupTests(unittest.TestCase):
    setUp = SettingsTests.setUp
    api = SettingsTests.api
    def palette(self):
        return {'format':'ak820-direct-ram-1','generation':8,'flags':3,'hsv_hex':bytes((1,2,3)).hex()*82,
                'capability':{'version':1,'capabilities':3,'count':82,'encoding':'HSV8',
                'mapping':1,'maximum_brightness':160,'read_chunk':7,'upload_chunk':8,'timeout_ms':1000}}

    def capable(self):
        image = self.profile['compatible_images'][self.profile['ihx_sha256']]
        config = image['_configuration']
        identity = settings.catalog_settings_identity(config, self.profile['ihx_sha256'],
            self.profile['code_sha256'], self.profile['definition_sha256'], direct_protocol=1,
            leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 350})
        self.profile['compatible_images'][self.profile['ihx_sha256']] = {
            **identity, 'build_id': p.EXTENSION_BUILD_ID, '_configuration': config}

    def test_separate_palette_sidecar_preserves_settings_contract(self):
        self.capable()
        api,raw = self.api()
        with patch.object(api,'direct_snapshot',return_value=self.palette()):
            saved=settings.export_settings(api,self.root/'direct',self.profile)
        self.assertEqual(saved['direct_ram'],self.palette())
        self.assertNotIn('direct_ram',saved['settings'])
        self.assertEqual(raw.writes,[])
        self.assertIn('direct-ram.json',saved['manifest']['files'])
        import settings_workflow as workflow
        self.assertIn('direct-ram.json', workflow.fingerprint(saved['path']))

    def test_exact_capability_requires_runtime_support(self):
        self.capable()
        api,_ = self.api()
        with patch.object(api,'direct_snapshot',return_value=None):
            with self.assertRaisesRegex(ValueError,'unavailable at runtime'):
                settings.export_settings(api,self.root/'no-direct',self.profile)
        self.assertFalse((self.root/'no-direct').exists())

    def test_typed_palette_rejects_invalid_values(self):
        for field,value in (('generation',True),('hsv_hex','00'),('capability',{})):
            palette=self.palette();palette[field]=value
            with self.assertRaises(ValueError):settings.validate_direct_palette(palette)
        palette=self.palette();palette['hsv_hex']=bytes((1,2,161)).hex()*82
        with self.assertRaises(ValueError):settings.validate_direct_palette(palette)

    def test_ram_restore_requires_writes_before_any_io(self):
        api,raw=self.api()
        with self.assertRaisesRegex(ValueError,'Writes are disabled'):
            settings.restore_direct_palette(api,{},self.profile,frame_id=3)
        self.assertEqual(raw.writes,[])

    def test_ram_restore_matches_exact_capabilities_and_uses_fresh_generation(self):
        self.capable()
        api,raw=self.api(writes=True)
        palette=self.palette()
        with patch.object(api,'direct_snapshot',return_value=palette):
            saved=settings.export_settings(api,self.root/'restore-direct',self.profile)
        fresh={**palette,'generation':41}
        with patch.object(api,'direct_info',return_value=palette['capability']), \
                patch.object(api,'direct_snapshot',side_effect=[fresh,palette]), \
                patch.object(api,'set_direct_frame',return_value={'state':2}) as setter:
            self.assertEqual(settings.restore_direct_palette(api,saved,self.profile,frame_id=9),{'state':2})
        setter.assert_called_once_with(bytes.fromhex(palette['hsv_hex']),frame_id=9,expected_generation=41)
        with patch.object(api,'direct_info',return_value={}), \
                patch.object(api,'set_direct_frame') as setter:
            with self.assertRaisesRegex(ValueError,'runtime capability mismatch'):
                settings.restore_direct_palette(api,saved,self.profile,frame_id=10)
            setter.assert_not_called()

    def test_direct_exact_image_metadata_rejects_non_direct_profile(self):
        direct = settings.catalog_settings_identity(settings.ak820_profiles.configuration('main'),
            '1'*64,'2'*64,'3'*64,direct_protocol=1, leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 350})
        self.assertEqual(direct['direct_protocol'],1)
        old = settings.catalog_settings_identity(settings.ak820_profiles.configuration('main'),
            '1'*64,'2'*64,'3'*64, leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 350})
        self.assertNotIn('direct_protocol',old)
        with self.assertRaisesRegex(ValueError,'Invalid Direct'):
            settings.catalog_settings_identity(settings.ak820_profiles.configuration('typing'),
                '1'*64,'2'*64,'3'*64,direct_protocol=1, leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 350})


class V4ProductionGateTests(unittest.TestCase):
    def test_candidate_session_controls_and_rgb_sources(self):
        new = {'ihx_sha256': settings.EXPANDED_ACTIONS_IHX, 'features': ['dynamic-macros'],
               'compact_controls_version': 4, 'supported_keycodes': []}
        old = {**new, 'ihx_sha256': 'a' * 64}
        for code in (0x7c13, 0x7c14, 0x7c15):
            active = {**new, 'features': ['auto-shift'], 'supported_keycodes': [code]}
            for context in ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'):
                self.assertEqual(settings.image_keycode_supported(code, active, context=context),
                                 context in ('matrix','encoder'))
            self.assertFalse(settings.image_keycode_supported(code, {**active, 'ihx_sha256': old['ihx_sha256']}, context='encoder'))
            self.assertFalse(settings.image_keycode_supported(code, new, context='encoder'))
        controls = (*range(0x7c10, 0x7c13), *range(0x7c53, 0x7c58), *range(0x7c70, 0x7c73))
        for code in controls:
            for context in ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'):
                self.assertEqual(settings.image_keycode_supported(code, new, context=context),
                                 context in ('matrix', 'encoder'), (hex(code), context))
                self.assertFalse(settings.image_keycode_supported(code, old, context=context))
            self.assertFalse(settings.image_keycode_supported(code, {**new, 'features': []}))
        for code in range(0x782b, 0x782e):
            for context in ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'):
                self.assertTrue(settings.image_keycode_supported(code, new, context=context))
                self.assertFalse(settings.image_keycode_supported(code, old, context=context))

    def test_expanded_actions_are_scoped_to_exact_image(self):
        old = {'ihx_sha256': 'a' * 64, 'combo_media': True,
               'combo_actions': ['caps-word-toggle', 'mouse-keys']}
        new = {**old, 'ihx_sha256': settings.EXPANDED_ACTIONS_IHX}
        blank = {'tap_dance': [bytes(10).hex()] * 8,
                 'key_overrides': [bytes(10).hex()] * 8,
                 'alt_repeat_keys': [bytes(6).hex()] * 8}
        for kind, raw in (
            ('tap_dance', struct.pack('<5H', 0x1a5, 0, 0, 0, 0)),
            ('tap_dance', struct.pack('<5H', 0x7000, 0, 0, 0, 0)),
            ('key_overrides', struct.pack('<HHHBBBB', 4, 0x1e0, 1, 0, 0, 0, 0)),
            ('alt_repeat_keys', struct.pack('<HHBB', 0x1cd, 0, 0, 0)),
            ('alt_repeat_keys', struct.pack('<HHBB', 0, 0xa5, 0, 0)),
        ):
            data = {**blank, kind: [raw.hex()] + blank[kind][1:]}
            if kind == 'alt_repeat_keys':
                settings.extensions.validate_alt_repeat(raw)
            else:
                settings.extensions.validate_entry(kind, raw)
            settings._validate_extension_actions(data, new)
            with self.subTest(kind=kind, raw=raw.hex()), self.assertRaises(ValueError):
                settings._validate_extension_actions(data, old)
        combo = {'entries_hex': [struct.pack('<5H', 4, 5, 0, 0, 0x1a5).hex()]}
        DeviceAPI.validate_combo(bytes.fromhex(combo['entries_hex'][0]), version=2)
        settings._validate_combo_actions(combo, new)
        with self.assertRaises(ValueError):
            settings._validate_combo_actions(combo, old)
        combo['entries_hex'] = [struct.pack('<5H', 4, 5, 0, 0, 0xa8).hex()]
        settings._validate_combo_actions(combo, old)
        with self.assertRaises(ValueError):
            settings._validate_combo_actions(combo, {**old, 'combo_media': False})

    def test_live_paths_stop_before_device_or_backup_access(self):
        image = {'settings_record_version': 4, 'build_id': 0x082004}
        profile = {'ihx_sha256': 'v4'}
        api = unittest.mock.Mock()
        with unittest.mock.patch.object(settings, '_profile_images', return_value={'v4': image}):
            for call in (lambda: settings.capture_settings(api, profile),
                         lambda: settings.export_settings(api, '/unused', profile),
                         lambda: settings.plan_restore({}, profile),
                         lambda: settings.restore_settings(api, {}, profile),
                         lambda: settings.restore_direct_palette(api, {}, profile, frame_id=1)):
                with self.assertRaisesRegex(ValueError, r'v3\+ exact-image qualification'):
                    call()
        self.assertEqual(api.mock_calls, [])
        # A schema04 build without the optional QMK form still needs qualification.
        image['settings_record_version'] = 2
        with unittest.mock.patch.object(settings, '_profile_images', return_value={'v4': image}):
            with self.assertRaisesRegex(ValueError, 'qualification'):
                settings.capture_settings(api, profile)
        self.assertEqual(api.mock_calls, [])

    def test_v4_settings_selectors_do_not_collide(self):
        api = unittest.mock.Mock()
        api.settings_query.side_effect = lambda cursor=0: [22, 23] if cursor == 0 else []
        config = {'runtime_qmk_settings': [22, 23], 'runtime_ak820_settings': [22, 23, 24, 25],
                  'compact_controls_version': 4}
        self.assertEqual(settings._settings_ids(api, config), [22, 23, 'ak820_22', 'ak820_23', 'ak820_24', 'ak820_25'])
        expected = bytearray(0x1800)
        expected[3] = 1
        addr = settings.extensions.SETTINGS_ADDR
        expected[addr:addr+52] = settings.extensions.settings_record(version=4, default_leader=350)
        values = settings.extensions.decode_settings(bytes(expected[addr:addr+52]), version=4, default_leader=350)
        values.update({'ak820_24': 1, 'ak820_25': 0})
        values['22'], values['ak820_22'] = 1, 0
        api.get_setting.side_effect = lambda qsid: 0 if qsid == 22 else 1
        writes = []
        settings._restore_settings_fields(api, [22, 'ak820_22'], values, expected,
            {'settings_record_version': 4, 'leader_default': 350},
            lambda stage, operation: writes.append(stage), lambda stage: None)
        actual = settings.extensions.decode_settings(bytes(expected[addr:addr+52]), version=4, default_leader=350)
        self.assertEqual(actual, {k: v for k, v in values.items() if k not in settings.extensions.V4_HEADER})
        self.assertEqual(writes, ['setting:22', 'setting:ak820_22'])

    def test_v4_extension_setter_checks_neighboring_bytes_on_both_pages(self):
        import threading
        for kind in ('tap_dance', 'key_overrides'):
            for index in range(8):
                with self.subTest(kind=kind, index=index):
                    api = object.__new__(DeviceAPI)
                    api._operation_lock = threading.RLock()
                    api._guard_active = False
                    api._restore_active = False
                    api._setter_depth = 0
                    api._require_writes = unittest.mock.Mock()
                    before = bytearray(0x1800)
                    before[37:40] = settings.extensions.SCHEMA.to_bytes(3, 'little')
                    offset = settings.extensions.slot_offset(kind, index)
                    value = bytes.fromhex('04000000000000000000')
                    after = bytearray(before)
                    after[offset:offset+10] = value
                    after[(offset // 64) * 64] ^= 0x80
                    api.read_nvm = unittest.mock.Mock(side_effect=[bytes(before), bytes(after)])
                    api.exchange = unittest.mock.Mock(side_effect=lambda packet: b'\0' + packet[1:])
                    api.status = unittest.mock.Mock()
                    api.get_extension = unittest.mock.Mock(return_value=value)
                    with self.assertRaisesRegex(ValueError, 'neighboring bytes'):
                        api.set_extension(kind, index, value)
                    api.exchange.assert_called_once()

class Beta2AdmissionTests(unittest.TestCase):
    def test_exact_identity_physical_domains(self):
        catalog = json.loads((settings.ROOT / 'tools/installer/settings-catalog.json').read_text())
        image = catalog['profiles'][0]['settings_identity']
        image['supported_keycodes'] = frozenset(image['supported_keycodes'])
        beta1 = {**image, 'ihx_sha256': settings.EXPANDED_ACTIONS_IHX}
        beta2 = {**image, 'ihx_sha256': settings.BETA2_ACTIONS_IHX}
        added_encoder = set(range(0x7c50, 0x7c53)) | {0x7c58} | set(range(0x7e00, 0x7e03))
        paired = (added_encoder | set(range(0x5280, 0x5286)) | set(range(0x52c0, 0x52c6)) |
                  set(range(0x52e0, 0x52e6)) | set(range(0x7c10, 0x7c16)) | set(range(0x7c18, 0x7c1f)) |
                  set(range(0x7c53, 0x7c58)) | set(range(0x7c5a, 0x7c5d)) | set(range(0x7c70, 0x7c73)) |
                  {0x7c7b})
        self.assertEqual(len(paired), 50)
        backlight = set(range(0x7800, 0x7807))
        for context in ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'):
            for code in range(65536):
                expected = (settings.image_keycode_supported(code, beta1, context=context) or
                            code in backlight or 0x7020 <= code <= 0x7022 or (context == 'encoder' and code in added_encoder) or
                            (context == 'macro-tap' and code in paired))
                self.assertEqual(settings.image_keycode_supported(code, beta2, context=context), expected, (context, hex(code)))
            for code in (0x701e, 0x701f, 0x7023):
                self.assertFalse(settings.image_keycode_supported(code, beta2, context=context))
            for code in range(0x7020, 0x7023):
                self.assertFalse(settings.image_keycode_supported(code, beta1, context=context))
        self.assertFalse(settings.image_keycode_supported(0x7c58, {**beta2, 'features': []}, context='encoder'))
        self.assertFalse(settings.image_keycode_supported(0x7800, {**beta2, 'ihx_sha256': 'b' * 64}))

    def test_generated_and_override_domains_are_identity_scoped(self):
        b1 = {'ihx_sha256': settings.EXPANDED_ACTIONS_IHX}
        b2 = {'ihx_sha256': settings.BETA2_ACTIONS_IHX}
        old = {'ihx_sha256': 'b' * 64}
        for code in range(65536):
            if settings.extensions.generated_output_valid(code) and not settings.extensions.beta1_generated_output_valid(code):
                combo = {'entries_hex': [struct.pack('<5H', 4, 5, 0, 0, code).hex()]}
                data = {'tap_dance': [struct.pack('<5H', code, 0, 0, 0, 0).hex()], 'key_overrides': [], 'alt_repeat_keys': []}
                settings._validate_combo_actions(combo, b2)
                settings._validate_extension_actions(data, b2)
                with self.assertRaises(ValueError): settings._validate_combo_actions(combo, b1)
                with self.assertRaises(ValueError): settings._validate_extension_actions(data, b1)
        for trigger, replacement in ((0xa5, 4), (0xcd, 4), (4, 0x1a5), (4, 0x1cd)):
            raw = struct.pack('<HHHBBBB', trigger, replacement, 1, 0, 0, 0, 0)
            settings.extensions.validate_entry('key_overrides', raw)
            data = {'tap_dance': [], 'key_overrides': [raw.hex()], 'alt_repeat_keys': []}
            settings._validate_extension_actions(data, b2)
            for image in (b1, old):
                with self.assertRaises(ValueError): settings._validate_extension_actions(data, image)

    def test_profile_identity_and_live_guard(self):
        profile = synthetic_profile()
        image = next(iter(profile['compatible_images'].values()))
        image['ihx_sha256'] = settings.BETA2_ACTIONS_IHX
        profile['ihx_sha256'] = settings.BETA2_ACTIONS_IHX
        profile['compatible_images'] = {settings.BETA2_ACTIONS_IHX: image}
        settings._profile_images(profile)
        with patch.object(settings, '_profile_images', return_value=profile['compatible_images']):
            with self.assertRaisesRegex(ValueError, 'qualification'):
                settings._require_live_settings_qualified(profile)


if __name__ == '__main__':
    unittest.main()
