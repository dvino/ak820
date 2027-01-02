"""Offline selected-image admission and propagation; no HID or device access."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import ak820 as app


class ProfileSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        names = ('main', 'game', 'typing', 'code', 'pointer', 'creative', 'mmo')
        rows = []
        for name in names:
            bundle = 'releases/beta0702/' + name
            rows.append({'id': name, 'bundle': bundle, 'approval': bundle + '/approved-release.json',
                         'name': {'en': name, 'ru': name}, 'description': {'en': name, 'ru': name},
                         'added_to_main': [], 'removed_from_main': []})
        self.catalog = {'format': 'ak820-installer-profile-catalog-1', 'default_profile': 'main',
                        'release_dir': 'beta0702', 'profiles': rows}
        patch.object(app, 'PROFILE_IDS', names).start()
        path = self.root / 'tools/installer/profile-catalog.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(self.catalog))
        self.addCleanup(patch.stopall)
        patch.object(app, 'ROOT', self.root).start()
        self.loader = patch.object(app, '_release_snapshot', side_effect=self.load).start()
        for row in self.catalog['profiles']:
            path = self.root / row['bundle'] / 'reports/build-report.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'configuration': app.ak820_profiles.configuration(row['id'])}))
            (path.parents[1] / 'installer-release.json').write_text(json.dumps({'profile': row['id']}))
            (path.parents[1] / 'approved-release.json').write_text('test approval')

    def load(self, bundle, approval, *, approved, catalog_bytes=None, manifest=None):
        manifest = manifest or {'files': {'firmware/application.ihx': {'sha256': bundle.name},
                                           'firmware/application.map': {'sha256': bundle.name + '-map'}},
                                'host_files': {'tools/installer/profile-catalog.json': {}},
                                'install_modes': ['permanent','trial']}
        return app.ReleaseSnapshot(json.dumps(manifest).encode(),
                                   {'reports/build-report.json': (bundle / 'reports/build-report.json').read_bytes()},
                                   {}, None)

    def test_all_contexts_and_default(self):
        contexts = app.release_contexts(approved=True)
        self.assertEqual([c.profile for c in contexts], [r['id'] for r in self.catalog['profiles']])
        self.assertEqual(app.release_context(approved=True).profile, 'main')
        for context in contexts:
            self.assertEqual(context.bundle, self.root / ('releases/beta0702/' + context.profile))
            self.assertEqual(context.approval, context.bundle / 'approved-release.json')
        self.assertTrue(all(c.kwargs['approved'] for c in self.loader.call_args_list))

    def test_unknown_missing_invalid_catalog_never_falls_back(self):
        with self.assertRaisesRegex(ValueError, 'Unknown installer profile'):
            app.release_context('work', approved=True)
        path = self.root / 'tools/installer/profile-catalog.json'
        bad = copy.deepcopy(self.catalog)
        bad['profiles'][0]['bundle'] = '../another'
        path.write_text(json.dumps(bad))
        with self.assertRaisesRegex(ValueError, 'asset path'):
            app.release_context('main', approved=True)
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'catalog is missing'):
            app.profile_catalog()
        with self.assertRaisesRegex(ValueError, 'catalog is missing'):
            app.release_contexts(approved=True)
        for profile in (None, 'main'):
            with self.assertRaisesRegex(ValueError, 'catalog is missing'):
                app.release_context(profile, approved=True)

    def test_release_directory_must_be_reviewed_and_paths_cannot_escape(self):
        path = self.root / 'tools/installer/profile-catalog.json'
        for version in ('../beta0702', 'beta0702/../../elsewhere', 'beta4', 'beta5', 'beta6', 'beta7', 'beta0701', '', None):
            bad = copy.deepcopy(self.catalog)
            bad['release_dir'] = version
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, 'release directory'):
                app.profile_catalog()
        bad = copy.deepcopy(self.catalog)
        bad['profiles'][0]['bundle'] = 'releases/beta4/main'
        path.write_text(json.dumps(bad))
        with self.assertRaisesRegex(ValueError, 'asset path'):
            app.profile_catalog()
        path.write_text(json.dumps(self.catalog))
        # An absent or mixed release is rejected before opening the keyboard.
        missing = self.root / self.catalog['profiles'][0]['bundle'] / 'approved-release.json'
        missing.unlink(missing_ok=True)
        with self.assertRaisesRegex(ValueError, 'Exact approved profile assets'):
            app.release_context('main', approved=True)

    def test_exact_variable_catalog_and_single_profile(self):
        catalog = copy.deepcopy(self.catalog)
        catalog['profiles'] = [row for row in catalog['profiles'] if row['id'] == 'main']
        with patch.object(app, 'PROFILE_IDS', ('main',)):
            self.assertEqual(app._profile_catalog_bytes(json.dumps(catalog).encode()), catalog)
            for rows in ([], catalog['profiles'] * 2, self.catalog['profiles']):
                bad = dict(catalog, profiles=rows)
                with self.assertRaises(ValueError):
                    app._profile_catalog_bytes(json.dumps(bad).encode())

    def test_wrong_image_profile_and_unbound_catalog(self):
        report = self.root / 'releases/beta0702/game/reports/build-report.json'
        report.write_text(json.dumps({'configuration': app.ak820_profiles.configuration('main')}))
        with self.assertRaisesRegex(ValueError, 'build configuration'):
            app.release_context('game', approved=True)
        self.loader.side_effect = lambda *a, **kw: self.load(*a, **kw, manifest={'host_files': {}})
        with self.assertRaisesRegex(ValueError, 'bound to approved'):
            app.release_context('main', approved=True)

    def test_selected_release_rejects_schema03(self):
        config = app.ak820_profiles.configuration('main')
        config['nvm_schema'] = 0x082003
        with patch.object(app.ak820_profiles, 'validate_configuration', return_value=config):
            with self.assertRaisesRegex(ValueError, 'requires the exact schema 04'):
                app.release_context('main', approved=True)

    def test_revalidation_detects_changed_approval_or_manifest(self):
        context = app.release_context('typing', approved=True)
        self.loader.side_effect = ValueError('Approval does not match exact release bytes')
        with self.assertRaisesRegex(ValueError, 'Approval'):
            app.load_release(approved=True, context=context)
        self.loader.side_effect = lambda *a, **kw: self.load(*a, **kw, manifest={
            'host_files': {'tools/installer/profile-catalog.json': {}}, 'changed': True})
        with self.assertRaisesRegex(ValueError, 'inputs changed'):
            app.load_release(approved=True, context=context)

    def test_cross_profile_session_rejected_even_with_same_firmware(self):
        main = app.release_context('main', approved=True)
        game = app.release_context('game', approved=True)
        session = {'installer_release': app.session_release_identity(main)}
        app.require_session_release(session, main)
        with self.assertRaisesRegex(ValueError, 'another profile'):
            app.require_session_release(session, game)
        with self.assertRaisesRegex(ValueError, 'another profile'):
            app.require_session_release({}, main)

    def test_verify_rejects_session_before_opening_device(self):
        context = app.release_context('code', approved=True)
        with patch.object(app.transport, 'session_image', return_value=({},b'',b'')), \
             patch.object(app, 'require_state') as state:
            with self.assertRaisesRegex(ValueError, 'another profile'):
                app.verify_trial(Mock(), Mock(), self.root, {'path': b'no-device'}, context=context)
            state.assert_not_called()

    def test_trial_preparation_uses_selected_assets_and_records_identity(self):
        selected = app.release_context('mmo', approved=True)
        files = {'firmware/application.ihx': b'approved ihx', 'firmware/application.map': b'approved map'}
        manifest = selected.manifest
        manifest['files'] = {name: {'sha256': app.sha(data)} for name, data in files.items()}
        snapshot = app.ReleaseSnapshot(json.dumps(manifest).encode(), files, {}, None)
        context = app.ReleaseContext('mmo', selected.bundle, selected.approval, manifest,
                                     nvm_schema=selected.nvm_schema, snapshot=snapshot)
        folder = self.root / 'session-log'
        folder.mkdir()
        backup = bytes(65536)
        def write_trial(ihx, mapfile, stock, native, before, dest, *, target_build_id):
            self.assertEqual(target_build_id, app.packer.EXTENSION_BUILD_ID)
            dest.mkdir()
            return {'images': {'ak820-vial-trial.bin': {}, 'restore-native.bin': {}}, 'migration': {},
                    'ihx_sha256': app.sha(ihx), 'map_sha256': app.sha(mapfile)}
        plan = {'sha256': app.sha(backup[app.packer.APP_START:app.packer.APP_END])}
        with patch.object(app, 'capture_references'), patch.object(app, 'RECOVERY_REFERENCE', self.root), \
             patch.object(app.packer, 'validate_native'), \
             patch.object(app, 'write_trial_retained', side_effect=write_trial) as writer, \
             patch.object(app, 'require_operation_recovery'), \
             patch.object(app.transport, 'plan', return_value=plan):
            session, _ = app.prepare_trial(Mock(folder=folder), backup, image='trial', context=context,
                                           reference_bytes=(backup, backup[app.packer.APP_START:app.packer.APP_END]))
        self.assertEqual(writer.call_args.args[:2],
                         (files['firmware/application.ihx'], files['firmware/application.map']))
        metadata = json.loads((session/'images.json').read_text())
        self.assertEqual(metadata['installer_release'], app.session_release_identity(context))

    def test_install_keeps_one_selected_context_through_consent_and_verification(self):
        context = app.release_context('creative', approved=True)
        backup = bytes(65536)
        payload = bytes(app.packer.APP_END-app.packer.APP_START)
        metadata = {'installer_release': app.session_release_identity(context)}
        plan = {'sha256': app.sha(payload)}
        (self.root / 'stock-full.bin').write_bytes(backup)
        (self.root / 'native-installed.bin').write_bytes(b'native')
        with patch.object(app, 'RECOVERY_REFERENCE', self.root), \
             patch.object(app, 'capture_references'), patch.object(app.packer, 'validate_native'), \
             patch.object(app, 'confirm_preparation'), \
             patch.object(app, 'inventory', return_value=('OEM_APP', {'path': b'fake'})), \
             patch.object(app, 'capture_native', return_value=backup), \
             patch.object(app, 'prepare_trial', return_value=(self.root, plan)) as prepare, \
             patch.object(app, 'expected_install_payload', return_value=payload), \
             patch.object(app, 'require_session_build'), \
             patch.object(app, 'consent', return_value={}) as consent, \
             patch.object(app.transport, 'flash') as flash, \
             patch.object(app, 'wait_state', return_value={'path': b'fake'}), \
             patch.object(app, 'verify_trial', return_value=backup) as verify, \
             patch.object(app.transport, 'session_image', return_value=(metadata,payload,backup)):
            app.install(Mock(), Mock(), context=context)
        self.assertIs(prepare.call_args.kwargs['context'], context)
        self.assertIs(consent.call_args.kwargs['context'], context)
        self.assertIs(verify.call_args.kwargs['context'], context)
        self.assertEqual(flash.call_args.args[0], self.root)

    def test_manifest_snapshot_cannot_be_mutated_by_a_caller(self):
        context = app.release_context('main', approved=True)
        changed = context.manifest
        changed['files']['firmware/application.ihx']['sha256'] = 'modified'
        self.assertEqual(context.manifest['files']['firmware/application.ihx']['sha256'], 'main')
        app.load_release(approved=True, context=context)

    def test_cli_verify_propagates_selected_context_without_hid(self):
        with patch.object(app, 'Log'), patch.object(app, 'hid_module', side_effect=AssertionError('HID forbidden')):
            self.assertEqual(app.main(['verify','--profile','pointer']), 0)
        self.assertEqual(self.loader.call_args.args[0].name, 'pointer')


if __name__ == '__main__':
    unittest.main()
