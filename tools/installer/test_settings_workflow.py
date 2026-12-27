"""Offline workflow stop conditions, without a USB device."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings_workflow as workflow


class WorkflowTests(unittest.TestCase):
    def host(self):
        class Cancelled(Exception):
            pass
        def require(condition, message):
            if not condition:
                raise ValueError(message)
        return SimpleNamespace(CANCEL_EVENT=None, Cancelled=Cancelled, require=require,
                               PROGRESS=None, transport=Mock(), require_state=Mock(),
                               release_context=Mock(return_value=SimpleNamespace(profile='legacy')))

    def test_update_and_restore_require_distinct_fresh_unlock_sequences(self):
        host = self.host()
        host.PROGRESS = Mock()
        app = host.transport.Application.return_value
        app.vial_unlock_status.side_effect = [(0, 0), (0, 1), (1, 0, 0)] * 2
        log = Mock()
        with contextlib.redirect_stdout(io.StringIO()):
            workflow.physical_unlock(host, log, Mock(), {'path': b'app'}, 'a'*64, purpose='update')
            workflow.physical_unlock(host, log, Mock(), {'path': b'app'}, 'a'*64, purpose='restore')
        self.assertEqual([call.args[0] for call in app.vial_unlock_command.call_args_list], [8, 6, 8, 6])
        self.assertEqual([call.args[0] for call in host.PROGRESS.call_args_list],
                         ['unlock_wait', 'restore_unlock_wait'])
        self.assertEqual([call.args[1]['purpose'] for call in host.PROGRESS.call_args_list],
                         ['update', 'restore'])
        app.enter_vial_loader.assert_not_called()

    def test_cancel_before_unlock_sends_no_unlock_packet(self):
        host = self.host()
        host.CANCEL_EVENT = Mock()
        host.CANCEL_EVENT.is_set.return_value = True
        with self.assertRaises(host.Cancelled):
            workflow.physical_unlock(host, Mock(), Mock(), {'path': b'app'}, 'a'*64)
        app = host.transport.Application.return_value
        app.vial_unlock_command.assert_not_called()
        app.enter_vial_loader.assert_not_called()
        app.close.assert_called_once()

    def test_unlock_failure_stops_without_retry_reset_or_cleanup_write(self):
        host = self.host()
        app = host.transport.Application.return_value
        app.vial_unlock_status.return_value = (1, 0)
        with self.assertRaisesRegex(ValueError, 'Fresh Vial lock'):
            workflow.physical_unlock(host, Mock(), Mock(), {'path': b'app'}, 'a'*64)
        self.assertEqual(app.vial_unlock_command.call_args_list[0].args, (8,))
        self.assertEqual(app.vial_unlock_command.call_count, 1)
        app.enter_vial_loader.assert_not_called()
        app.close.assert_called_once()

    def test_coherently_replaced_backup_stops_even_when_validation_passes(self):
        host = self.host()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            for name in (*workflow.settings.FILES, 'manifest.json'):
                (path/name).write_bytes(b'')
            (path/'manifest.json').write_text('old')
            pinned = workflow.fingerprint(path)
            (path/'manifest.json').write_text('new')
            with patch.object(workflow.settings, 'validate_backup', return_value={}):
                with self.assertRaisesRegex(ValueError, 'changed'):
                    workflow.check_backup(host, path, pinned, {}, {})

    def test_fingerprint_rejects_extra_oversized_file_and_symlink_without_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            for name in (*workflow.settings.FILES, 'manifest.json'):
                (path/name).write_bytes(b'')
            self.assertEqual(set(workflow.fingerprint(path)), {*workflow.settings.FILES, 'manifest.json'})
            extra = path/'extra'
            with extra.open('wb') as file:
                file.truncate(1024 * 1024 * 1024)
            with self.assertRaisesRegex(ValueError, 'Unexpected backup directory entries'):
                workflow.fingerprint(path)
            extra.unlink()
            extra.symlink_to(path/'manifest.json')
            with self.assertRaisesRegex(ValueError, 'Unexpected backup directory entries'):
                workflow.fingerprint(path)
            extra.unlink()
            (path/'settings.json').unlink()
            (path/'settings.json').symlink_to(path/'manifest.json')
            with self.assertRaisesRegex(ValueError, 'linked backup file'):
                workflow.fingerprint(path)
            (path/'settings.json').unlink()
            (path/'settings.json').mkdir()
            with self.assertRaisesRegex(ValueError, 'linked backup file'):
                workflow.fingerprint(path)
            (path/'settings.json').rmdir()
            (path/'settings.json').touch()
            (path/'unexpected-directory').mkdir()
            with self.assertRaisesRegex(ValueError, 'Unexpected backup directory entries'):
                workflow.fingerprint(path)
            (path/'unexpected-directory').rmdir()
            with (path/'settings.json').open('wb') as file:
                file.truncate(workflow.settings.FILES['settings.json'] + 1)
            with self.assertRaisesRegex(ValueError, 'Oversized backup file'):
                workflow.fingerprint(path)
            (path/'settings.json').write_bytes(b'')
            import io
            original_open = Path.open
            def grew_during_read(file, *args, **kwargs):
                if file == path/'settings.json':
                    return io.BytesIO(b'x' * (workflow.settings.FILES['settings.json'] + 1))
                return original_open(file, *args, **kwargs)
            with patch.object(Path, 'open', new=grew_during_read):
                with self.assertRaisesRegex(ValueError, 'Backup file grew during read'):
                    workflow.fingerprint(path)

    def test_failed_backup_always_closes_api(self):
        host = self.host()
        api = Mock()
        with patch.object(workflow, 'open_api', return_value=api), \
             patch.object(workflow.settings, 'export_settings', side_effect=TimeoutError('read failed')):
            with self.assertRaises(TimeoutError):
                workflow.backup(host, Mock(), Mock(), {'profile': {}}, Path('unused'))
        api.close.assert_called_once()
        host.transport.flash.assert_not_called()

    def test_update_restore_blocker_precedes_unlock_and_flash(self):
        host = self.host()
        host.packer = SimpleNamespace(NVM_START=2, NVM_END=4, APP_START=0)
        context = {'profile': {'payload': b'1234'}}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            with patch.object(workflow, 'backup', return_value={'path': output}), \
                 patch.object(workflow, 'select_backup', return_value=(workflow.freeze_backup({'path': output}), (), ())), \
                 patch.object(workflow.settings, 'plan_restore', side_effect=ValueError('unsupported')), \
                 patch.object(workflow, 'physical_unlock') as unlock:
                with self.assertRaisesRegex(ValueError, 'unsupported'):
                    workflow.update(host, Mock(), Mock(), context, output)
                unlock.assert_not_called()
                host.transport.flash.assert_not_called()

    def test_offline_reconstruction_failure_precedes_any_usb_open(self):
        host = self.host()
        host.load_release = Mock(side_effect=ValueError('approval'))
        with self.assertRaises(ValueError):
            workflow.prepare(host, Mock(), Path('unused'))
        host.transport.Application.assert_not_called()


import contextlib
import io
import multiprocessing
import test_installer as fixtures


def _run_gui_scenario_child(test_method_name, operation, failure, result_queue):
    """Run the complete mocked backend scenario in a killable child process."""
    try:
        test_case = EndToEndWorkflowTests(test_method_name)
        result_queue.put((True, test_case.run_scenario(
            gui=True, operation=operation, failure=failure, _isolated_child=True)))
    except BaseException as error:
        result_queue.put((False, (type(error).__name__, str(error))))


def _hang_child():
    import time
    while True:
        time.sleep(1)


def _stop_child(process, timeout):
    process.join(timeout)
    timed_out = process.is_alive()
    if timed_out:
        process.terminate()
        process.join(5)
    if process.is_alive():
        process.kill()
        process.join()
    return timed_out, not process.is_alive()


def _test_case_id_child(test_method_name, result_queue):
    result_queue.put(EndToEndWorkflowTests(test_method_name).id())


def _process_context():
    methods = multiprocessing.get_all_start_methods()
    return multiprocessing.get_context('fork' if 'fork' in methods else 'spawn')


class HostUpdateTransportTests(fixtures.BaseCase):
    def prepare_host_update(self):
        import ak820 as app
        with contextlib.redirect_stdout(io.StringIO()):
            session, plan = app.prepare_trial(self.log, app.check_original(), context=self.context)
        return session, {'payload_sha256': plan['sha256'],
                         'backup_sha256': app.sha(app.check_original())}

    def test_host_update_gate_requires_exact_hashes_guard_and_selected_loader(self):
        import ak820 as app
        session, snapshot = self.prepare_host_update()
        for changed in ({'phase_guard': None}, {'loader_descriptor': None},
                        {'enter_loader': True}, {'native_install': True},
                        {'host_update_snapshot': {**snapshot, 'payload_sha256': 'bad'}}):
            options = dict(enter_loader=False, phase_guard=Mock(),
                           loader_descriptor=fixtures.descriptor('LOADER'),
                           host_update_snapshot=snapshot)
            options.update(changed)
            with patch.object(app.transport, 'hid_module') as hid:
                with self.assertRaises(ValueError):
                    app.transport.flash(session, 'permanent', accept_hardware_check=False,
                                        reference_dir=app.RECOVERY_REFERENCE, **options)
                hid.assert_not_called()

    def test_host_update_erase_guard_failure_sends_only_loader_identity(self):
        import ak820 as app
        session, snapshot = self.prepare_host_update()
        hid = fixtures.TransportTests.loader(self)
        def guard(phase, **_fields):
            self.assertEqual(phase, 'erase_and_flash')
            raise RuntimeError('cancelled before erase')
        with patch.object(app.transport, 'hid_module', return_value=hid), \
             patch.object(app.transport.time, 'sleep'), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'before erase'):
                app.transport.flash(session, 'permanent', False, False,
                                    reference_dir=app.RECOVERY_REFERENCE,
                                    loader_descriptor=fixtures.descriptor('LOADER'),
                                    host_update_snapshot=snapshot, phase_guard=guard)
        self.assertEqual(hid.commands, [1])
        self.assertTrue(hid.closed)

    def test_host_update_reuses_loader_once(self):
        import ak820 as app
        session, snapshot = self.prepare_host_update()
        hid = fixtures.TransportTests.loader(self)
        phases = []
        with patch.object(app.transport, 'hid_module', return_value=hid), \
             patch.object(app.transport.time, 'sleep'), contextlib.redirect_stdout(io.StringIO()):
            app.transport.flash(session, 'permanent', False, False,
                                reference_dir=app.RECOVERY_REFERENCE,
                                loader_descriptor=fixtures.descriptor('LOADER'),
                                host_update_snapshot=snapshot,
                                phase_guard=lambda phase, **_fields: phases.append(phase))
        self.assertEqual(hid.commands, [1, 2, 3, 4, 5])
        self.assertEqual(phases, ['erase_and_flash', 'restart'])


class EndToEndWorkflowTests(unittest.TestCase):
    def test_gui_timeout_stops_and_joins_child(self):
        process = multiprocessing.get_context('spawn').Process(target=_hang_child)
        process.start()
        timed_out, stopped = _stop_child(process, 0.05)
        self.assertTrue(timed_out)
        self.assertTrue(stopped)
        self.assertFalse(process.is_alive())
        process.close()

    def test_spawn_can_transfer_test_case_to_scenario_worker(self):
        context = multiprocessing.get_context('spawn')
        result_queue = context.Queue()
        process = context.Process(target=_test_case_id_child,
                                  args=(self._testMethodName, result_queue))
        try:
            process.start()
            timed_out, stopped = _stop_child(process, 10)
            self.assertFalse(timed_out)
            self.assertTrue(stopped)
            self.assertEqual(result_queue.get(timeout=2), self.id())
            self.assertEqual(process.exitcode, 0)
        finally:
            if process.pid is not None and process.is_alive():
                _stop_child(process, 0)
            result_queue.close()
            result_queue.join_thread()
            if not process.is_alive():
                process.close()

    def run_scenario(self, gui=False, operation='restore', failure=None,
                     _isolated_child=False):
        if gui and not _isolated_child:
            # A stuck GUI worker can outlive unittest fixture teardown. Run the
            # whole scenario in a forked process so timeout cleanup can kill
            # every thread and discard its inherited mocks safely.
            context = _process_context()
            result_queue = context.Queue()
            process = context.Process(target=_run_gui_scenario_child,
                                      args=(self._testMethodName, operation, failure, result_queue))
            try:
                process.start()
                timed_out, stopped = _stop_child(process, 90)
                if timed_out:
                    self.fail('GUI end-to-end scenario exceeded 90 seconds; child process was stopped and joined')
                if not stopped:
                    self.fail('GUI end-to-end child could not be stopped and joined')
                try:
                    succeeded, result = result_queue.get(timeout=2)
                except Exception as error:
                    self.fail(f'GUI end-to-end child exited without a result (exit={process.exitcode}): {error}')
            finally:
                if process.pid is not None and process.is_alive():
                    _stop_child(process, 0)
                exitcode = process.exitcode if process.pid is not None else None
                result_queue.close()
                result_queue.join_thread()
                if not process.is_alive():
                    process.close()
            if not succeeded:
                self.fail(f'GUI end-to-end child failed: {result[0]}: {result[1]}')
            self.assertEqual(exitcode, 0)
            return result
        import ak820 as app
        import gui as installer_gui
        import test_settings_backup as wire
        import threading
        with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as stack:
            root = Path(folder)
            profile = wire.synthetic_profile()
            source_nvm = wire.SettingsTests.changed_nvm(None, b'ab\0'*16, off=True)
            raw = wire.WireDevice(profile, source_nvm)
            events = []
            cancel_event = threading.Event()
            def unlock_command(command):
                events.append(('unlock', command))
                raw.unlocked = False
                raw.unlock_active = command == 6
            def unlock_status(poll=False):
                if poll:
                    raw.unlocked, raw.unlock_active = True, False
                    return (1, 0, 0)
                return (int(raw.unlocked), int(raw.unlock_active))
            raw.vial_unlock_command = unlock_command
            raw.vial_unlock_status = unlock_status
            raw.enter_vial_loader = lambda: events.append(('loader', 1))
            release_context = app.ReleaseContext('main', root, root/'approval', {},
                                                 nvm_schema=wire.p.EXTENSION_BUILD_ID)
            # Exercise the restore model only with the in-memory wire device.
            # Production v4 settings operations remain blocked before opening USB.
            stack.enter_context(patch.object(workflow.settings, '_require_live_settings_qualified'))
            context = {'release_context': release_context, 'profile': profile, 'native': profile['backup'], 'target': root/'target',
                       'references': (profile['backup'], profile['backup'][wire.p.APP_START:wire.p.APP_END]),
                       'plan': {'sha256': app.sha(profile['payload'])}, 'pins': {},
                       'verification': ()}
            selected = {'path': b'wire-app'}
            progress = []
            stack.enter_context(patch.object(app, 'RUNS', root/'runs'))
            stack.enter_context(patch.object(app, 'release_context', return_value=release_context))
            stack.enter_context(patch.object(app, 'RECOVERY_REFERENCE', root))
            stack.enter_context(patch.object(app, 'hid_module', return_value=Mock()))
            stack.enter_context(patch.object(app, 'require_state', return_value=selected))
            stack.enter_context(patch.object(app, 'wait_state', return_value=selected))
            stack.enter_context(patch.object(app, 'phase_guard', return_value=Mock()))
            stack.enter_context(patch.object(app, 'boot_status'))
            stack.enter_context(patch.object(app.transport, 'Application', return_value=raw))
            stack.enter_context(patch.object(workflow, 'prepare', return_value=context))
            stack.enter_context(patch.object(workflow, 'revalidate'))
            stack.enter_context(patch.object(workflow, 'recheck_pins'))
            stack.enter_context(patch('ak820_device_protocol.time.sleep'))
            def flash(*_args, **kwargs):
                kwargs['payload_guard'](profile['payload'], profile['backup'])
                kwargs['phase_guard']('erase_and_flash', image='permanent',
                                      sha256=context['plan']['sha256'], loader_path=b'wire-app')
                events.append(('flash', 1))
                raw.nvm = wire.base_nvm()
                raw.ram_rgb = bytearray(raw.nvm[24:32])
                raw.unlocked = False
                if failure == 'manifest':
                    at = wire.p.APP_END-1
                    raw.rom_patch[at] = profile['payload'][-1] ^ 1
                kwargs['phase_guard']('restart', image='permanent',
                                      sha256=context['plan']['sha256'], loader_path=b'wire-app')
            actual_flash = app.transport.flash
            stack.enter_context(patch.object(app.transport, 'flash', side_effect=flash))
            def run(args):
                if gui:
                    controller = installer_gui.Controller(runner=app.main, language='en')
                    controller.start(args)
                    controller.worker.join()
                    status = None
                    while not controller.events.empty():
                        kind, value = controller.events.get_nowait()
                        if kind == 'finished':
                            status = value
                        elif kind == 'progress':
                            progress.append(value)
                    return status
                with patch.object(sys, 'stdin', Mock(isatty=Mock(return_value=True))), \
                     contextlib.redirect_stdout(io.StringIO()):
                    return app.main(args, progress=lambda stage, payload: progress.append((stage, payload)),
                                    cancel_event=cancel_event)
            saved = root/'source-settings'
            if failure in ('cancel_before_erase', 'cancel_after_erase'):
                loader = fixtures.TransportTests.loader(self)
                loader_descriptor = fixtures.descriptor('LOADER')
                context['target'].mkdir()
                original_device = loader.device
                def device_with_cancel():
                    device = original_device()
                    read = device.get_feature_report
                    def get_report(*args):
                        reply = read(*args)
                        if device.command == (1 if failure == 'cancel_before_erase' else 2):
                            cancel_event.set()
                        if device.command == 2:
                            raw.nvm = wire.base_nvm()
                            raw.ram_rgb = bytearray(raw.nvm[24:32])
                            raw.unlocked = False
                        return reply
                    device.get_feature_report = get_report
                    return device
                loader.device = device_with_cancel
                manifest = {'nvm_provenance': {'mode': 'native_backup', 'source_sha256': app.sha(profile['backup'])}}
                stack.enter_context(patch.object(app.transport, 'session_image', return_value=(manifest, profile['payload'], profile['backup'])))
                stack.enter_context(patch.object(app.transport, 'validate_native'))
                stack.enter_context(patch.object(app.transport, 'hid_module', return_value=loader))
                stack.enter_context(patch.object(app.transport.time, 'sleep'))
                stack.enter_context(patch.object(app, 'wait_state', side_effect=lambda _hid, state, **kw: loader_descriptor if state == 'LOADER' else selected))
                stack.enter_context(patch.object(app.transport, 'flash', side_effect=actual_flash))
            if failure in ('valid_restore_swap', 'valid_update_swap', 'valid_setter_swap', 'valid_swap_back', 'valid_flash_swap', 'valid_flash_swap_back'):
                import shutil
                alternate = root/'alternate-settings'
                original_nvm = bytes(raw.nvm)
                raw.nvm = wire.base_nvm(); raw.ram_rgb = bytearray(raw.nvm[24:32])
                self.assertEqual(run(['backup', '--session', str(root), '--output', str(alternate)]), 0)
                raw.nvm = original_nvm; raw.ram_rgb = bytearray(raw.nvm[24:32])
                def substitute(path, source=alternate):
                    for item in path.iterdir():
                        if item.is_dir(): shutil.rmtree(item)
                        else: item.unlink()
                    for item in source.iterdir():
                        if item.is_dir(): shutil.copytree(item, path/item.name)
                        else: shutil.copy2(item, path/item.name)
                if failure in ('valid_restore_swap', 'valid_swap_back'):
                    select = workflow.select_backup
                    def select_and_swap(*args, **kwargs):
                        result = select(*args, **kwargs)
                        path = Path(args[1])
                        if failure == 'valid_swap_back':
                            original = root/'original-copy'
                            shutil.copytree(path, original)
                        substitute(path)
                        if failure == 'valid_swap_back':
                            substitute(path, original)
                        return result
                    stack.enter_context(patch.object(workflow, 'select_backup', side_effect=select_and_swap))
                elif failure in ('valid_flash_swap', 'valid_flash_swap_back'):
                    loader = fixtures.TransportTests.loader(self)
                    loader_descriptor = fixtures.descriptor('LOADER')
                    expected_setters = []
                    context['target'].mkdir()
                    original_device = loader.device
                    def device_with_swap():
                        device = original_device()
                        read = device.get_feature_report
                        def get_report(*args):
                            reply = read(*args)
                            if device.command == 2:
                                source = wire.settings.validate_backup(saved, profile)
                                source_snapshot = workflow.freeze_backup(source)
                                other = wire.settings.validate_backup(alternate, profile)
                                self.assertNotEqual(source['identity'], other['identity'])
                                self.assertNotEqual(source['settings'], other['settings'])
                                source = workflow.thaw_backup(source_snapshot)
                                plan = wire.settings.plan_restore(source, profile, other['nvm'])
                                original = root/'original-copy'
                                shutil.copytree(saved, original)
                                substitute(saved)
                                substituted = wire.settings.validate_backup(saved, profile)
                                self.assertEqual(substituted['identity'], other['identity'])
                                self.assertEqual(substituted['settings'], other['settings'])
                                # Both snapshots have the same logical v4 rows.
                                # Compare the planned Combo records.
                                self.assertEqual(plan['combo_entries'], other['settings']['combos']['entries_hex'])
                                self.assertEqual(plan['extension_data'], other['settings']['extensions'])
                                def packet(*values):
                                    return bytes(values).ljust(32, b'\0')
                                for item in source['settings']['keys']:
                                    at = workflow.DeviceAPI.key_offset(item['layer'], (item['row'], item['column']))
                                    value = item['keycode']
                                    if other['nvm'][at:at+2] != value.to_bytes(2, 'big'):
                                        expected_setters.append(packet(5, item['layer'], item['row'], item['column'], value >> 8, value & 255))
                                for item in source['settings']['encoders']:
                                    at = workflow.DeviceAPI.encoder_offset(item['layer'], item['direction'])
                                    value = item['keycode']
                                    if other['nvm'][at:at+2] != value.to_bytes(2, 'big'):
                                        expected_setters.append(packet(254, 4, item['layer'], 0, item['direction'], value >> 8, value & 255))
                                layout = source['settings']['layout_options']
                                if other['nvm'][40] != layout:
                                    expected_setters.append(packet(3, 2, 0, 0, 0, layout))
                                stream = bytes.fromhex(source['settings']['macros']['data_hex'])
                                if (other['nvm'][wire.p.MACRO_ADDR:wire.p.MACRO_ADDR+len(stream)] != stream or
                                    int.from_bytes(other['nvm'][wire.p.MACRO_BUSY_ADDR+1:wire.p.MACRO_BUSY_ADDR+3], 'little') != len(stream)):
                                    for offset, data in plan['macro_chunks']:
                                        expected_setters.append(packet(15, offset >> 8, offset & 255, len(data), *data))
                                if other['nvm'][24:32] != plan['rgb_saved_config']:
                                    expected_setters.append(packet(7, 0x41, *plan['rgb_saved_mode']))
                                    if not plan['rgb_saved_config'][0] & 3:
                                        expected_setters.append(packet(7, 0x41, *plan['rgb_effective_mode']))
                                    expected_setters.append(packet(9))
                                for index, value in enumerate(plan['combo_entries']):
                                    data = bytes.fromhex(value)
                                    at = workflow.DeviceAPI.COMBO_OFFSET + 10 * index
                                    if other['nvm'][at:at+10] != workflow.DeviceAPI.stored_combo(data, version=2):
                                        expected_setters.append(packet(254, 13, 4, index, *data))
                                # Reapply session state even when the saved
                                # Caps Word language and header bytes match.
                                values = plan['extension_data']['qmk_settings']
                                for ident in (22, 24, 25):
                                    expected_setters.append(packet(253, 11, ident, 0, values[f'ak820_{ident}']))
                                self.assertTrue(expected_setters)
                                events.append(('flash', 1))
                                raw.nvm = wire.base_nvm()
                                raw.ram_rgb = bytearray(raw.nvm[24:32])
                                raw.unlocked = False
                            if device.command == 4 and failure == 'valid_flash_swap_back':
                                substitute(saved, root/'original-copy')
                            return reply
                        device.get_feature_report = get_report
                        return device
                    loader.device = device_with_swap
                    manifest = {'nvm_provenance': {'mode': 'native_backup', 'source_sha256': app.sha(profile['backup'])}}
                    stack.enter_context(patch.object(app.transport, 'session_image', return_value=(manifest, profile['payload'], profile['backup'])))
                    stack.enter_context(patch.object(app.transport, 'validate_native'))
                    stack.enter_context(patch.object(app.transport, 'hid_module', return_value=loader))
                    stack.enter_context(patch.object(app.transport.time, 'sleep'))
                    stack.enter_context(patch.object(app, 'wait_state', side_effect=lambda _hid, state, **kw: loader_descriptor if state == 'LOADER' else selected))
                    stack.enter_context(patch.object(app.transport, 'flash', side_effect=actual_flash))
                elif failure == 'valid_setter_swap':
                    armed = [False]
                    original_restore = workflow.settings.restore_settings
                    def restore_with_arm(*args, **kwargs):
                        guard = kwargs['before_write']
                        def before_write(*a, **k):
                            result = guard(*a, **k)
                            armed[0] = True
                            return result
                        kwargs['before_write'] = before_write
                        return original_restore(*args, **kwargs)
                    original_status = workflow.DeviceAPI.status
                    def status_with_swap(api):
                        result = original_status(api)
                        if armed[0]:
                            armed[0] = False
                            substitute(saved)
                        return result
                    stack.enter_context(patch.object(workflow.settings, 'restore_settings', side_effect=restore_with_arm))
                    stack.enter_context(patch.object(workflow.DeviceAPI, 'status', status_with_swap))
                else:
                    existing_backup = workflow.backup
                    def backup_and_swap(*args, **kwargs):
                        result = existing_backup(*args, **kwargs)
                        if kwargs.get('purpose') == 'update' and Path(args[4]).name == 'after-update-settings':
                            substitute(saved)
                        return result
                    stack.enter_context(patch.object(workflow, 'backup', side_effect=backup_and_swap))
            target = []
            if failure in ('target_source_swap', 'target_setter_swap', 'target_status_swap'):
                real_backup = workflow.backup
                def capture_target(*args, **kwargs):
                    result = real_backup(*args, **kwargs)
                    if kwargs.get('purpose') == 'restore': target.append(result['path'])
                    return result
                stack.enter_context(patch.object(workflow, 'backup', side_effect=capture_target))
                def corrupt_target():
                    path = next(p for p in target[0].rglob('*') if p.is_file())
                    path.write_bytes(path.read_bytes() + b'changed')
                if failure == 'target_source_swap':
                    real_recheck = workflow.settings.recheck_source
                    def recheck(*args, **kwargs):
                        result = real_recheck(*args, **kwargs)
                        corrupt_target()
                        return result
                    stack.enter_context(patch.object(workflow.settings, 'recheck_source', side_effect=recheck))
                elif failure == 'target_status_swap':
                    armed = [False]
                    original_restore = workflow.settings.restore_settings
                    def restore_with_arm(*args, **kwargs):
                        guard = kwargs['before_write']
                        def before_write(*a, **k):
                            result = guard(*a, **k)
                            armed[0] = True
                            return result
                        kwargs['before_write'] = before_write
                        return original_restore(*args, **kwargs)
                    original_status = workflow.DeviceAPI.status
                    def status_with_swap(api):
                        result = original_status(api)
                        if armed[0]:
                            armed[0] = False
                            corrupt_target()
                        return result
                    stack.enter_context(patch.object(workflow.settings, 'restore_settings', side_effect=restore_with_arm))
                    stack.enter_context(patch.object(workflow.DeviceAPI, 'status', status_with_swap))
                else:
                    original_raw = raw.raw
                    def raw_with_swap(packet):
                        before = len(raw.writes)
                        result = original_raw(packet)
                        if len(raw.writes) == before + 1 and before == 0:
                            corrupt_target()
                        return result
                    raw.raw = raw_with_swap
            if failure == 'update_target_swap':
                original_restore = workflow.restore
                def nested_with_swap(*args, **kwargs):
                    result = original_restore(*args, **kwargs)
                    path = next(p for p in kwargs['target_backup']['path'].rglob('*') if p.is_file())
                    path.write_bytes(path.read_bytes() + b'changed')
                    return result
                stack.enter_context(patch.object(workflow, 'restore', side_effect=nested_with_swap))
            if operation == 'restore':
                self.assertEqual(run(['backup', '--session', str(root), '--output', str(saved)]), 0)
                self.assertEqual(raw.writes, [])
                raw.nvm = wire.base_nvm()
                raw.ram_rgb = bytearray(raw.nvm[24:32])
                status = run(['restore', '--session', str(root), '--backup', str(saved)])
                if failure in ('target_source_swap', 'target_setter_swap', 'target_status_swap', 'valid_restore_swap', 'valid_setter_swap'):
                    self.assertEqual(status, 1)
                    self.assertEqual(len(raw.writes), 1 if failure == 'target_setter_swap' else 0)
                    self.assertNotIn(('flash', 1), events)
                    return [kind for kind, _ in progress]
                self.assertEqual(status, 0)
                self.assertNotIn(('flash', 1), events)
            else:
                status = run(['update', '--session', str(root), '--backup-dir', str(saved)])
                if failure in ('cancel_before_erase', 'cancel_after_erase'):
                    self.assertEqual(status, 2)
                    self.assertEqual(loader.commands, [1] if failure == 'cancel_before_erase' else [1, 2, 3, 4, 5])
                    self.assertEqual(raw.writes, [])
                    self.assertEqual([value for kind, value in events if kind == 'unlock'], [8, 6])
                    if failure == 'cancel_after_erase':
                        self.assertIn('verifying', [kind for kind, _ in progress])
                        self.assertTrue(list((root/'runs').rglob('after-update-settings/manifest.json')))
                    return [kind for kind, _ in progress]
                if failure in ('valid_update_swap', 'valid_flash_swap'):
                    self.assertEqual(status, 1)
                    self.assertEqual(events.count(('flash', 1)), 1)
                    self.assertEqual(raw.writes, [])
                    if failure == 'valid_flash_swap': self.assertEqual(loader.commands, [1, 2, 3, 4])
                    return [kind for kind, _ in progress]
                if failure == 'valid_flash_swap_back':
                    self.assertEqual(loader.commands, [1, 2, 3, 4, 5])
                    self.assertEqual(len(raw.writes), len(expected_setters))
                    for index, (actual, expected) in enumerate(zip(raw.writes, expected_setters)):
                        with self.subTest(setter=index, command=expected[:2].hex()):
                            self.assertEqual(actual, expected)
                if failure == 'update_target_swap':
                    self.assertEqual(status, 1)
                    self.assertTrue(raw.writes)
                    self.assertNotIn('complete', [kind for kind, _ in progress])
                    return [kind for kind, _ in progress]
                if failure == 'manifest':
                    self.assertEqual(status, 1)
                    self.assertEqual([value for kind, value in events if kind == 'unlock'], [8, 6])
                    self.assertEqual(events.count(('flash', 1)), 1)
                    self.assertEqual(raw.writes, [])
                    self.assertTrue(saved.is_dir())
                    return [kind for kind, _ in progress]
                self.assertEqual(status, 0)
                self.assertEqual(events.count(('flash', 1)), 1)
                self.assertEqual(events.count(('loader', 1)), 1)
                self.assertEqual([value for kind, value in events if kind == 'unlock'], [8, 6, 8, 6])
            backup = wire.settings.validate_backup(saved, profile)
            actual = wire.settings.settings_from_nvm(
                bytes(raw.nvm), wire.settings.rgb_wire(raw.ram_rgb), combos=True,
                settings_version=4, default_leader=350)
            self.assertEqual(actual, backup['settings'])
            self.assertTrue(raw.writes)
            return [kind for kind, _ in progress]

    def test_target_backup_swaps_stop_before_any_further_setter(self):
        for failure in ('target_source_swap', 'target_setter_swap', 'target_status_swap'):
            with self.subTest(failure=failure):
                stages = self.run_scenario(failure=failure)
                self.assertEqual(stages.count('complete'), 1)  # The earlier source backup only.

    def test_cli_and_gui_use_same_actual_backup_restore_backend(self):
        cli = self.run_scenario(gui=False)
        gui = self.run_scenario(gui=True)
        self.assertEqual(cli, gui)
        self.assertIn('restore_unlock_wait', cli)
        self.assertIn('restoring', cli)
        self.assertIn('complete', cli)

    def test_changed_manifest_config_hash_stops_before_restore_unlock(self):
        stages = self.run_scenario(operation='update', failure='manifest')
        self.assertNotIn('restore_unlock_wait', stages)

    def test_distinct_valid_backup_replacement_is_rejected(self):
        for operation, failure in (('restore', 'valid_restore_swap'), ('update', 'valid_update_swap'),
                                   ('restore', 'valid_setter_swap')):
            with self.subTest(operation=operation):
                stages = self.run_scenario(operation=operation, failure=failure)
                if failure != 'valid_setter_swap':
                    self.assertNotIn('restoring', stages)

    def test_valid_backup_swap_back_keeps_selected_a(self):
        for operation, failure in (('restore', 'valid_swap_back'), ('update', 'valid_flash_swap_back')):
            with self.subTest(operation=operation):
                stages = self.run_scenario(operation=operation, failure=failure)
                self.assertIn('complete', stages)

    def test_cancel_before_and_after_fake_loader_erase(self):
        for failure in ('cancel_before_erase', 'cancel_after_erase'):
            with self.subTest(failure=failure):
                self.run_scenario(operation='update', failure=failure)

    def test_valid_backup_swap_after_fake_loader_erase_stops_before_restart(self):
        self.run_scenario(operation='update', failure='valid_flash_swap')

    def test_update_rejects_target_swap_after_nested_restore(self):
        stages = self.run_scenario(operation='update', failure='update_target_swap')
        self.assertIn('verifying', stages)
        self.assertNotIn('complete', stages)

    def test_update_one_flash_then_second_unlock_and_real_typed_restore(self):
        stages = self.run_scenario(operation='update')
        self.assertLess(stages.index('unlock_wait'), stages.index('flashing'))
        self.assertLess(stages.index('flashing'), stages.index('restore_unlock_wait'))
        self.assertEqual(stages[-1], 'complete')


if __name__ == '__main__':
    unittest.main()


class FrozenPreparationTests(unittest.TestCase):
    def test_prepare_pins_collected_sources_with_virtual_module_paths(self):
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle, source, session, target, refs = [root / name for name in ('bundle','source','session','target','refs')]
            names = ['tools/installer/settings_workflow.py', 'tools/installer/settings_backup.py']
            files = [root/'approval.json', bundle/'installer-release.json', bundle/'firmware/application.ihx']
            files += [root/name for name in names]
            for directory in (source, session, target):
                files += [directory/name for name in ('images.json','before-full-rom.bin','restore-native.bin')]
            files += [target/'permanent.bin', refs/'stock-full.bin', refs/'native-installed.bin']
            for path in files:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'fixture')
            host = SimpleNamespace(ROOT=root, BUNDLE=bundle, APPROVAL=root/'approval.json', RECOVERY_REFERENCE=refs,
                load_release=Mock(return_value={'files':['firmware/application.ihx'], 'host_files':names}),
                copy_recovery=Mock(return_value=(session, b'native')), prepare_trial=Mock(return_value=(target, {})),
                operation_references=Mock(return_value=(b'native', b'expected')),
                require_operation_recovery=Mock(), require_operation_references=Mock(),
                transport=SimpleNamespace(session_image=Mock(return_value=(None,b'payload',b'native')),IMAGES={'permanent':'permanent.bin'}),
                require=lambda ok, message: None if ok else (_ for _ in ()).throw(ValueError(message)),
                sha=lambda data: hashlib.sha256(data).hexdigest())
            with patch.object(workflow, '__file__', str(root/'settings_workflow.py')), \
                    patch.object(workflow.settings, '__file__', str(root/'settings_backup.py')), \
                    patch.object(workflow.settings, 'load_profile', return_value={'payload':b'payload'}), \
                    patch.object(workflow, 'revalidate'):
                context = workflow.prepare(host, Mock(), source, release_context=SimpleNamespace(profile='legacy', bundle=bundle, approval=root/'approval.json', nvm_schema=0x082002, snapshot=SimpleNamespace(files={})))
            self.assertTrue(all(root/name in context['pins'] for name in names))
            self.assertNotIn(root/'settings_workflow.py', context['pins'])
