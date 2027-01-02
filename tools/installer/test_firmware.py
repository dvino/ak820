"""Offline application, loader and readback model for the source-only firmware commands."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import signal
import unittest
from unittest.mock import patch

import firmware as fw
import test_installer as fixtures

pack, transport, host = fw.pack, fw.transport, fw.host


class Clock:
    def __init__(self):
        self.now = 0

    def monotonic(self):
        return self.now

    def sleep(self, duration):
        self.now += duration


class Board:
    """HID model. All real packet encoders, verifiers and state guards remain in the path."""

    def __init__(self, source, native, fault=None):
        self.rom = source
        self.mode = 'OEM_APP' if native else 'VIAL_APP'
        self.fault = fault
        self.clock = Clock()
        self.transitions = []
        self.commands = []
        self.unlocked = False
        self.unlock_start = None
        self.blocks = bytearray()
        self.heartbeat = 0
        self.oem_queries = 0
        self.calls = []
        self.booted = False
        self.usb_lost = False
        self.after_loss = 0
        self.boot_requests = 0
        self.signals = []

    def enumerate(self, vid=0, pid=0):
        descriptor = fixtures.descriptor(self.mode, path=self.mode.encode())
        if vid and (vid, pid) != (descriptor['vendor_id'], descriptor['product_id']):
            return []
        rows = [descriptor]
        if self.fault == 'ambiguous':
            rows.append(fixtures.descriptor(self.mode, b'other'))
        return rows

    def device(self):
        return Endpoint(self)


class Endpoint:
    def __init__(self, board):
        self.board = board
        self.reply = None
        self.command = None

    def open_path(self, path):
        assert path == self.board.mode.encode()
        self.path = path

    def close(self):
        pass

    def write(self, packet):
        b = self.board
        if b.usb_lost:
            b.after_loss += 1
            raise AssertionError('USB request after communication error')
        if b.mode == 'OEM_APP':
            assert len(packet) == 64 and packet[0] == 4
            if packet == b'\x04\xee\xee\x00' + bytes(60):
                b.transitions.append('native')
                b.mode = 'LOADER'
                return 64
            b.oem_queries += 1
            assert packet[3] == 7 and int.from_bytes(packet[1:3], 'little') == sum(packet[3:])
            addr = (int.from_bytes(packet[5:7], 'little') + 0x7077) & 0xFFFF
            size = packet[4]
            assert 0 < size <= 24
            if b.fault != 'native-timeout':
                data = b.rom[addr:addr+size]
                if b.fault == 'unstable' and addr == 0xA000 and b.oem_queries > 2731:
                    data = bytes([data[0] ^ 1]) + data[1:]
                self.reply = (bytes(packet[:7]) + b'\0' + data).ljust(64, b'\0')
            return 64
        assert b.mode == 'VIAL_APP' and packet[0] == 0 and len(packet) == 33
        raw = packet[1:]
        head = raw[:2]
        if head == b'\xfd\x00':
            address = int.from_bytes(raw[2:4], 'big')
            size = raw[4]
            assert 1 <= size <= 27
            reply = raw[:5] + b.rom[address:address+size]
        elif head == b'\xfd\x01':
            reply = b'\xfd\x01\x01\xa8' + bytes((int(b.fault == 'fault'),)) + bytes(12)
            reply += bytes((b.unlocked, b.unlock_start is not None, 1, 0, 0))
        elif head == b'\x01\x00':
            reply = b'\x01\x00\x09'
        elif head == b'\xfe\x00':
            reply = b'\x06\x00\x00\x00' + bytes.fromhex(fw.settings.UID) + b'\x01'
            if b.fault == 'uid':
                reply = bytes(13)
        elif head == b'\xfe\x08':
            b.calls.append('lock')
            b.unlocked = False
            b.unlock_start = None
            reply = raw
        elif head == b'\xfe\x06':
            b.calls.append('start')
            b.unlock_start = b.clock.now
            reply = raw
        elif head == b'\xfe\x05':
            reply = bytes((b.unlocked, b.unlock_start is not None, 0, 0, 0, 5)) + b'\xff' * 26
        elif head == b'\xfe\x07':
            if b.fault == 'usb-timeout':
                b.usb_lost = True
                return 33
            elapsed = b.clock.now - b.unlock_start
            held = elapsed if b.fault == 'preheld' else max(0, elapsed - 0.4)
            count = 30 if b.fault == 'timeout' else max(0, 30-int(held*10))
            if b.fault == 'too-early' and elapsed > 0.4:
                count = 0
            if count == 0:
                b.unlocked = True
                b.unlock_start = None
            reply = bytes((b.unlocked, b.unlock_start is not None, count))
        elif head == b'\x0b\x00':
            assert b.unlocked
            b.boot_requests += 1
            if b.fault == 'boot-timeout':
                b.usb_lost = True
                return 33
            if b.fault not in ('rejected', 'echo-only'):
                b.transitions.append('vial')
                b.mode = 'LOADER'
            reply = bytes(32) if b.fault == 'rejected' else raw
        else:
            raise AssertionError(head)
        self.reply = reply.ljust(32, b'\0')
        return 33

    def read(self, length, timeout_ms):
        if self.reply is None:
            self.board.clock.sleep(timeout_ms / 1000)
            return b''
        reply, self.reply = self.reply, None
        assert len(reply) == length
        return reply

    def send_feature_report(self, packet):
        b = self.board
        assert len(packet) == 65 and packet[0] == 0 and b.mode == 'LOADER'
        if self.command == 3 and len(b.blocks) < pack.APP_END - pack.APP_START:
            if b.fault == 'short-transfer' and len(b.blocks) == 64:
                return 64
            b.blocks += packet[1:]
            return 65
        self.command = packet[1]
        b.signals.append(signal.getsignal(signal.SIGINT))
        assert packet[2:5] == b'\xaa\x55\0'
        b.commands.append(self.command)
        if self.command == 3:
            assert packet[1:] == transport.loader_packet(3, 0x2800, 799)
        if self.command == 4:
            assert len(b.blocks) == 51136
            assert packet[1:] == transport.loader_packet(4, 0, sum(b.blocks) & 0xffffffff)
        if self.command == 5:
            b.mode = 'VIAL_APP'
            b.unlocked = False
            b.rom = b.rom[:pack.APP_START] + bytes(b.blocks) + b.rom[pack.APP_END:]
            b.booted = True
            if b.fault in ('bad-readback', 'marker-change', 'protected-change'):
                rom = bytearray(b.rom)
                rom[{'bad-readback': pack.NVM_START + 0x40, 'marker-change': 0x27ff,
                     'protected-change': 0xf0ff}[b.fault]] ^= 1
                b.rom = bytes(rom)
        return 65

    def get_feature_report(self, report_id, length):
        b = self.board
        assert report_id == 0
        if b.mode == 'VIAL_APP':
            assert length == 9
            b.heartbeat += 1
            return b'\0AKBT\x01\x03' + bytes((b.heartbeat, 1))
        assert b.mode == 'LOADER' and length == 65
        ok = not (b.fault == 'checksum' and self.command == 4)
        reply = bytes((0, self.command, 0xaa, 0x55, 0)) + (b'\xfa' * 4 if ok else bytes(4))
        return (reply + bytes.fromhex('00112233')).ljust(65, b'\0')


class SourceFirmwareTests(fixtures.BaseCase):
    def setUp(self):
        super().setUp()
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(redirect_stdout(io.StringIO()))
        self.bundle = self.root / 'firmware-bundle.zip'
        self.bundle.write_bytes(b'checked archive')
        files = self.context.snapshot.files
        self.firmware = fw.Firmware(self.bundle, fw.sha(self.bundle.read_bytes()),
                                    files['firmware/application.ihx'], files['firmware/application.map'])
        self.oem = (self.context.bundle / 'reference/stock-full.bin').read_bytes()
        code = pack.parse_ihex_bytes(self.firmware.ihx)
        mp = self.firmware.map_bytes
        self.data = pack.factory_nvm(code, mp)
        self.payload = pack.pack(code, pack.parse_symbols_bytes(mp), self.oem, self.data, False)
        self.live = self.oem[:pack.APP_START] + self.payload + self.oem[pack.APP_END:]
        identity = fw.sha(self.live[pack.APP_START:pack.CODE_END])
        self.stack.enter_context(patch.object(fw, 'RESET_PAYLOAD', fw.sha(self.payload)))
        self.stack.enter_context(patch.object(fw, 'CURRENT_CODE', identity))
        self.stack.enter_context(patch.object(fw, 'SOURCES', {identity: 'model'}))

    def model(self, native=True, fault=None, source=None):
        board = Board(source if source is not None else (self.oem if native else self.live), native, fault)
        for module in (host, transport, fw):
            self.stack.enter_context(patch.object(module, 'time', board.clock))
        for module in (host, transport):
            self.stack.enter_context(patch.object(module, 'hid_module', return_value=board))
        self.stack.enter_context(patch.object(host, 'read_input', side_effect=['yes' if native else 'Update', 'ak820']))
        return board

    def test_oem_diagnosis_explains_optional_backup_without_opening_device(self):
        hid = fixtures.FakeHid([fixtures.descriptor('OEM_APP')])
        output = io.StringIO()
        with patch.object(host, 'Log'), patch.object(host, 'hid_module', return_value=hid), redirect_stdout(output):
            self.assertEqual(fw.main(['diagnose']), 0)
        message = output.getvalue()
        self.assertIn('backup-oem --output <directory> is optional', message)
        self.assertIn('flash command does not save a backup', message)
        self.assertIn('no device opened and no commands sent', message)
        self.assertEqual((hid.opens, hid.writes), ([], []))

    def test_native_and_vial_flash_without_creating_or_loading_a_backup(self):
        interrupt = signal.getsignal(signal.SIGINT)
        for native in (True, False):
            with self.subTest(native=native):
                board = self.model(native)
                before = set(self.root.rglob('*'))
                with patch.object(host, 'operation_references', side_effect=AssertionError), \
                     patch.object(transport, 'session_image', side_effect=AssertionError), \
                     patch.object(Path, 'write_bytes', side_effect=PermissionError):
                    fw.flash(self.firmware, board)
                self.assertEqual(set(self.root.rglob('*')), before)
                self.assertEqual(board.transitions, ['native' if native else 'vial'])
                self.assertEqual(board.calls, [] if native else ['lock', 'start'])
                self.assertEqual(board.commands, [1, 2, 3, 4, 5])
                self.assertEqual(board.signals, [interrupt] + [signal.SIG_IGN] * 4)
                self.assertEqual(signal.getsignal(signal.SIGINT), interrupt)
                self.assertEqual(board.blocks, self.payload)
                self.assertTrue(board.booted)

    def test_older_permanent_identity_resets_settings_without_a_saved_copy(self):
        source = bytearray(self.live)
        source[0x410a] ^= 1
        previous = fw.sha(source[pack.APP_START:pack.CODE_END])
        source[pack.MANIFEST_START + 16:pack.MANIFEST_START + 48] = bytes.fromhex(previous)
        source[pack.NVM_START + 0x40] ^= 1
        board = self.model(False, source=bytes(source))
        with patch.dict(fw.SOURCES, {previous: 'previous'}):
            fw.flash(self.firmware, board)
        self.assertEqual(board.blocks, self.payload)
        self.assertEqual(board.rom, self.live)
        self.assertEqual(board.calls, ['lock', 'start'])

    def test_oem_backup_distinct_recoverable_read_only_action(self):
        board = self.model()
        dest = self.root / 'my OEM'
        fw.save_oem(board, dest)
        _, recovery, full = transport.session_image(dest, 'restore')
        self.assertEqual(recovery, self.oem[pack.APP_START:pack.APP_END])
        self.assertEqual(full, self.oem)
        self.assertEqual(host.operation_references(full), (full, recovery))
        with self.assertRaisesRegex(ValueError, 'new backup directory'):
            fw.save_oem(board, dest)
        self.assertEqual(board.commands + board.transitions + board.calls, [])

    def test_failed_optional_backup_does_not_block_independent_flash(self):
        board = self.model()
        with patch.object(Path, 'write_bytes', side_effect=PermissionError('read only')):
            with self.assertRaises(PermissionError):
                fw.save_oem(board, self.root / 'fault')
            self.assertFalse(board.commands + board.transitions)
            fw.flash(self.firmware, board)
        self.assertTrue(board.booted)

    def test_settings_report_is_read_only_and_includes_both_encoder_directions(self):
        board = self.model(False)
        path = self.root / 'my settings.json'
        fw.save_settings(board, path)
        data = json.loads(path.read_bytes())
        self.assertEqual(data['nvm_sha256'], fw.sha(self.data))
        saved = data['settings']
        self.assertEqual(len(saved['keys']), 6 * len(pack.PHYSICAL))
        self.assertEqual([(i['layer'], i['direction']) for i in saved['encoders']],
                         [(layer, side) for layer in range(6) for side in range(2)])
        self.assertIn('extensions', saved)
        self.assertEqual(len(saved['combos']), 8)
        self.assertIn('inputs', saved['combos'][0])
        self.assertIn('tap_hold', saved['extensions']['tap_dance'][0])
        self.assertIn('negative_mods', saved['extensions']['key_overrides'][0])
        self.assertIn('alternate', saved['extensions']['alt_repeat_keys'][0])
        self.assertEqual([x['rotation'] for x in saved['encoders']], ['counterclockwise', 'clockwise'] * 6)
        if os.name == 'posix':
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual(saved['macros']['count'], 16)
        with self.assertRaises(ValueError):
            fw.save_settings(board, path)
        self.assertEqual(board.commands + board.transitions + board.calls, [])

    def test_oem_profile_and_macros_do_not_affect_factory_reset(self):
        rom = bytearray(self.oem)
        rom[0xA040] = 2
        rom[0xAD00:0xAD80] = b'\xff' * 128
        rom[0xA100:0xA180] = b'\x5a' * 128
        with self.assertRaisesRegex(ValueError, 'profile 0'):
            pack.migrate(rom, {}, {})
        self.assertEqual(self.firmware.payload(bytes(rom), True), self.payload)
        patched = bytearray(self.oem)
        patched[pack.APP_START:pack.APP_END] = (self.context.bundle / 'reference/native-installed.bin').read_bytes()
        self.assertEqual(pack.validate_native(patched), 'patched')
        self.assertEqual(self.firmware.payload(bytes(patched), True), self.payload)

    def test_reflash_after_settings_edits_uses_only_factory_layout(self):
        rom = bytearray(self.live)
        rom[pack.NVM_START + 0x40] ^= 1
        self.assertEqual(self.firmware.payload(bytes(rom), False), self.payload)
        with self.assertRaisesRegex(ValueError, 'configuration checksum'):
            pack.verify_payload(rom[pack.APP_START:pack.APP_END])

    def test_no_loader_entry_on_source_confirmation_or_storage_failure(self):
        for native, fault in ((True, 'ambiguous'), (True, 'native-timeout'), (True, 'unstable'),
                              (False, 'fault'), (False, 'uid'), (False, 'preheld'),
                              (False, 'too-early'), (False, 'timeout')):
            with self.subTest(fault=fault):
                board = self.model(native, fault)
                with self.assertRaises((ValueError, TimeoutError)):
                    fw.flash(self.firmware, board)
                if fault == 'native-timeout':
                    self.assertEqual(board.oem_queries, 1)
                self.assertEqual(board.transitions + board.commands, [])
                if fault in ('fault', 'uid'):
                    self.assertFalse(board.calls)
                if fault in ('timeout', 'preheld', 'too-early'):
                    self.assertEqual(board.calls, ['lock', 'start', 'lock'])
                    self.assertFalse(board.unlocked)
                    self.assertIsNone(board.unlock_start)

    def test_unlock_communication_loss_sends_no_cleanup_to_uncertain_channel(self):
        board = self.model(False, 'usb-timeout')
        with redirect_stderr(io.StringIO()) as stderr, self.assertRaises(TimeoutError):
            fw.flash(self.firmware, board)
        self.assertIn('Could not confirm Vial lock', stderr.getvalue())
        self.assertEqual(board.calls, ['lock', 'start'])
        self.assertEqual(board.after_loss, 0)
        self.assertEqual(board.commands + board.transitions, [])

    def test_interruption_immediately_before_loader_command_closes_unlock(self):
        board = self.model(False)
        with patch.object(fw.UpdateSession, 'enter_vial_loader', side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            fw.flash(self.firmware, board)
        self.assertEqual(board.boot_requests, 0)
        self.assertEqual(board.calls, ['lock', 'start', 'lock'])
        self.assertFalse(board.commands + board.transitions)
        self.assertFalse(board.unlocked)

    def test_rejected_transition_relocks_only_when_channel_is_synchronized(self):
        for fault in ('rejected', 'echo-only', 'boot-timeout'):
            with self.subTest(fault=fault):
                board = self.model(False, fault)
                with redirect_stderr(io.StringIO()) as errors, \
                        self.assertRaises(ValueError if fault == 'rejected' else TimeoutError):
                    fw.flash(self.firmware, board)
                self.assertEqual(board.boot_requests, 1)
                self.assertFalse(board.commands + board.transitions)
                if fault == 'boot-timeout':
                    self.assertIn('Could not confirm Vial lock', errors.getvalue())
                    self.assertEqual(board.calls, ['lock', 'start'])
                    self.assertEqual(board.after_loss, 0)
                else:
                    self.assertEqual(board.calls, ['lock', 'start', 'lock'])
                    self.assertFalse(board.unlocked)

    def test_operator_cancellation_and_changed_inputs_relock_current_session(self):
        for cancel_early in (True, False):
            with self.subTest(cancel_early=cancel_early):
                board = self.model(False)
                sleep = board.clock.sleep

                def stop(duration):
                    if cancel_early and duration == 0.25:
                        raise KeyboardInterrupt
                    sleep(duration)

                def verify():
                    if board.unlocked:
                        raise ValueError('Inputs changed')

                with patch.object(board.clock, 'sleep', side_effect=stop), \
                        patch.object(fw.Firmware, 'unchanged', side_effect=verify), \
                        self.assertRaises(KeyboardInterrupt if cancel_early else ValueError):
                    fw.flash(self.firmware, board)
                self.assertEqual(board.calls, ['lock', 'start', 'lock'])
                self.assertFalse(board.unlocked)
                self.assertIsNone(board.unlock_start)
                self.assertFalse(board.commands + board.transitions)

    def test_source_regions_and_pending_journal_checked_without_oem_reference(self):
        for address in (0x220, 0x27C1, 0x2830, 0x407F, 0xEF40, 0xEF81, 0xEF89,
                        0xEF8A, 0xEF8C, 0xEF90, 0xFB12):
            with self.subTest(address=hex(address)):
                rom = bytearray(self.live)
                rom[address] ^= 1
                with self.assertRaises(ValueError):
                    self.firmware.payload(bytes(rom), False)

    def test_decline_stops_before_lock_or_reset(self):
        for native in (False, True):
            with self.subTest(native=native):
                board = self.model(native)
                with patch.object(host, 'read_input', return_value='no'), self.assertRaises(host.Cancelled):
                    fw.flash(self.firmware, board)
                self.assertFalse(board.calls + board.commands + board.transitions)

    def test_changed_archive_after_confirmation_blocks_erase(self):
        board = self.model()
        wait = host.wait_state

        def switch(*args, **kwargs):
            loader = wait(*args, **kwargs)
            self.bundle.write_bytes(b'other archive')
            return loader

        with patch.object(host, 'wait_state', side_effect=switch), self.assertRaisesRegex(ValueError, 'archive changed'):
            fw.flash(self.firmware, board)
        self.assertNotIn(2, board.commands)

    def test_no_retry_after_transfer_checksum_or_readback_failure(self):
        interrupt = signal.getsignal(signal.SIGINT)
        for fault, attempted in (('short-transfer', [1, 2, 3]), ('checksum', [1, 2, 3, 4]),
                                 ('marker-change', [1, 2, 3, 4, 5]), ('protected-change', [1, 2, 3, 4, 5]),
                                 ('bad-readback', [1, 2, 3, 4, 5])):
            with self.subTest(fault=fault):
                board = self.model(fault=fault)
                with self.assertRaises((ValueError, OSError)):
                    fw.flash(self.firmware, board)
                self.assertEqual(board.transitions, ['native'])
                self.assertEqual(board.commands, attempted)
                self.assertEqual(signal.getsignal(signal.SIGINT), interrupt)


if __name__ == '__main__':
    unittest.main()
