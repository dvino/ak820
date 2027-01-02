"""Offline ZIP binding with a synthetic IHX at the release-snapshot boundary."""
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import firmware


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.ihx = b'fixture IHX'
        self.definition = (firmware.host.ROOT / 'qmk-8051-ak820/keyboards/ajazz/ak820/keymaps/vial/vial.json').read_bytes()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'firmware.zip'
        self.catalog = (firmware.host.ROOT / 'tools/installer/profile-catalog.json').read_bytes()
        self.settings = (firmware.host.ROOT / 'tools/installer/settings-catalog.json').read_bytes()
        digest = firmware.sha(self.ihx)
        self.settings = self.settings.replace(firmware.settings.BETA2_ACTIONS_IHX.encode(), digest.encode())
        binding = patch.object(firmware.settings, 'BETA2_ACTIONS_IHX', digest)
        binding.start()
        self.addCleanup(binding.stop)
        names = firmware.host.REQUIRED_FILES | firmware.host.CI_EXTRA_FILES | {
            firmware.host.REPRODUCTION_BUILDER, 'approved-release.json', 'installer-release.json'}
        self.files = {name: b'fixture' for name in names}
        policy = firmware.host.ROOT / 'ci/profiles/main'
        for name, local in (('reviews/program-policy.json', 'release-policy.json'),
                            ('reviews/program-review.md', 'program-review.md'),
                            ('reports/packing-validation.json', 'packing-validation.json')):
            self.files[name] = (policy / local).read_bytes()
        self.files.update({'firmware/application.ihx': self.ihx,
                           'firmware/application.map': b'fixture map',
                           'reference/vial.json': self.definition,
                           'reports/build-report.json': json.dumps({'configuration':
                               firmware.host.ak820_profiles.configuration('main')}).encode()})
        self.manifest = {'install_modes': ['permanent', 'trial'], 'hardware': firmware.host.HARDWARE,
                         'catalog_sha256': firmware.sha(self.catalog)}
        self.write_archive()

    def write_archive(self, *, extra=(), missing=()):
        with zipfile.ZipFile(self.path, 'w') as archive:
            for name, data in self.files.items():
                if name not in missing:
                    archive.writestr(firmware.PREFIX + name, data)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                for name, data in extra:
                    archive.writestr(firmware.PREFIX + name, data)

    def snapshot(self, folder, approval, *, approved, catalog_bytes):
        # The real release qualifier is tested separately; this boundary checks
        # its inputs and returns bytes read through the real zipfile.Path.
        self.assertIsInstance(folder, zipfile.Path)
        self.assertEqual(approval.at, (folder / 'approved-release.json').at)
        self.assertTrue(approved)
        self.assertEqual(catalog_bytes, self.catalog)
        files = {name: (folder / name).read_bytes() for name in self.files}
        return SimpleNamespace(files=files, manifest=self.manifest,
                               host_files={'tools/installer/settings-catalog.json': self.settings})

    def verify(self):
        with patch.object(firmware.host, '_release_snapshot', side_effect=self.snapshot):
            return firmware.verify_bundle(self.path)

    def test_valid_and_changed_archive(self):
        result = self.verify()
        self.assertEqual(result.ihx, self.ihx)
        result.unchanged()
        self.path.write_bytes(self.path.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            result.unchanged()

    def test_unexpected_duplicate_and_missing_members(self):
        for extra, missing in (([('extra', b'x')], ()),
                               ([('firmware/application.ihx', b'x')], ()),
                               ([], ('firmware/application.ihx',))):
            with self.subTest(extra=extra, missing=missing):
                self.write_archive(extra=extra, missing=missing)
                with self.assertRaisesRegex(ValueError, 'Unexpected firmware archive contents'):
                    self.verify()

    def test_wrong_policy_and_install_mode(self):
        self.files['reviews/program-policy.json'] = b'wrong'
        self.write_archive()
        with self.assertRaisesRegex(ValueError, 'firmware and source releases differ'):
            self.verify()
        self.setUp_policy_restore()
        self.manifest['install_modes'] = ['trial']
        with self.assertRaisesRegex(ValueError, 'no permanent installation approval'):
            self.verify()

    def setUp_policy_restore(self):
        self.files['reviews/program-policy.json'] = (firmware.host.ROOT / 'ci/profiles/main/release-policy.json').read_bytes()
        self.write_archive()

    def test_wrong_configuration_and_definition(self):
        config = firmware.host.ak820_profiles.configuration('main').copy()
        config['nvm_schema'] = 'wrong'
        self.files['reports/build-report.json'] = json.dumps({'configuration': config}).encode()
        self.write_archive()
        with self.assertRaisesRegex(ValueError, 'reviewed Main configuration'):
            self.verify()
        self.files['reports/build-report.json'] = json.dumps({'configuration': firmware.host.ak820_profiles.configuration('main')}).encode()
        self.files['reference/vial.json'] = b'{}'
        self.write_archive()
        with self.assertRaisesRegex(ValueError, 'keyboard definition'):
            self.verify()

    def test_wrong_settings_catalog(self):
        self.settings = b'{}'
        with self.assertRaisesRegex(ValueError, 'Invalid trusted settings catalog'):
            self.verify()

    def test_wrong_ihx(self):
        self.files['firmware/application.ihx'] = b'changed'
        self.write_archive()
        with self.assertRaisesRegex(ValueError, 'image identities differ'):
            self.verify()

    def test_unrecognized_approval_fails_before_hid(self):
        # Exercise the actual snapshot gate on a corrupt archive as well.
        self.files['installer-release.json'] = b'{}'
        self.write_archive()
        with patch.object(firmware.host, 'hid_module') as hid:
            with self.assertRaisesRegex(ValueError, 'Unknown release format'):
                firmware.verify_bundle(self.path)
            hid.assert_not_called()


if __name__ == '__main__':
    unittest.main()
