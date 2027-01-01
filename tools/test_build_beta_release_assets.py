import json
import posixpath
import re
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest.mock import patch
import zipfile
from types import SimpleNamespace

import build_beta_release_assets as assets


class BundleValidationTests(unittest.TestCase):
    def test_rejects_unsafe_paths(self):
        for value in ('../escape', '/absolute', 'a\\..\\b', 'a//b', 'a/./b'):
            with self.subTest(value=value), self.assertRaises(ValueError): assets._safe_name(value)

    def test_rejects_symlink_ancestor_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); bundle = root / 'bundle'; outside = root / 'outside'
            (bundle / 'firmware').mkdir(parents=True); outside.mkdir()
            (bundle / 'firmware/application.ihx').write_bytes(b'i')
            (outside / 'build-report.json').write_bytes(b'private')
            (bundle / 'reports').symlink_to(outside, target_is_directory=True)
            files = {
                'firmware/application.ihx': {'sha256': assets.sha(b'i'), 'size': 1},
                'reports/build-report.json': {'sha256': assets.sha(b'private'), 'size': 7},
            }
            (bundle / 'installer-release.json').write_text(json.dumps({'files': files}))
            with patch.object(assets, 'ROOT', root), self.assertRaisesRegex(ValueError, 'Symlink in protected path'):
                assets._checked_file(bundle, 'reports/build-report.json')

    def test_rejects_symlinked_bundle_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); outside = root / 'outside'; outside.mkdir()
            (root / 'linked-bundle').symlink_to(outside, target_is_directory=True)
            with patch.object(assets, 'ROOT', root), self.assertRaisesRegex(ValueError, 'Symlink in bundle path'):
                assets._checked_bundle(root / 'linked-bundle')


class PromotionTests(unittest.TestCase):
    def assert_packaged_markdown_links_resolve(self, members, prefix):
        files = {name[len(prefix):] for name in members if name.startswith(prefix)}
        for name in sorted(files):
            if not name.lower().endswith('.md'):
                continue
            content = members[prefix + name].decode('utf-8')
            for target in re.findall(r'\[[^\]\n]*\]\(([^)\s]+)\)', content):
                if re.match(r'\w+:', target) or target.startswith('#'):
                    continue
                local = target.split('#', 1)[0]
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), local))
                if not resolved.startswith('../'):
                    self.assertIn(resolved, files, f'{name} links to absent {target}')

    profiles = assets.RELEASE_PROFILES

    @staticmethod
    def ihex_record(address, kind, data):
        body = bytes([len(data), address >> 8, address & 0xff, kind]) + data
        checksum = (-sum(body)) & 0xff
        return ':' + (body + bytes([checksum])).hex().upper() + '\n'

    @classmethod
    def sparse_ihex(cls, value):
        return (cls.ihex_record(0x3027, 0, bytes([value])) +
                cls.ihex_record(0x3100, 0, b'AKL\x01' + (300).to_bytes(2, 'little')) +
                cls.ihex_record(0, 1, b'')).encode()

    def make_inputs(self, root):
        import ak820_profiles
        import firmware_matrix
        bundles_root = root / 'bundles'; bundles_root.mkdir()
        contexts, rows, settings_rows, images = [], [], [], []
        for index, profile in enumerate(self.profiles):
            bundle = bundles_root / profile; bundle.mkdir()
            configuration = ak820_profiles.configuration(profile)
            contents = {}
            for name in sorted(set(assets.CI_PUBLIC_FILES) - {'installer-release.json'}):
                path = bundle / name; path.parent.mkdir(parents=True, exist_ok=True)
                if name == 'reports/build-report.json':
                    config_path = 'keyboards/ajazz/ak820/config.h'
                    sources = [{'origin': 'source', 'path': config_path,
                                'sha256': assets.configure_firmware.sha(assets.configure_firmware.QMK / config_path)}]
                    value = {'keyboard': 'ajazz/ak820', 'keymap': 'vial',
                             'configuration': configuration, 'sources': sources,
                             'compiler_sha256': f'{index + 1:064x}',
                             'build_id': configuration['nvm_schema'],
                             'hardware_validated': False}
                    data = json.dumps(value).encode()
                elif name == 'firmware/application.ihx':
                    data = self.sparse_ihex(index + 1)
                elif name == 'firmware/application.map':
                    data = b'C: 00003100 _ak820_leader_default_marker settings\n'
                else:
                    data = (f'{profile}:{name}').encode()
                path.write_bytes(data); contents[name] = data
            files = {name: {'sha256': assets.sha(data), 'size': len(data)}
                     for name, data in contents.items()}
            manifest = {'files': files}
            manifest_path = bundle / 'installer-release.json'
            manifest_path.write_text(json.dumps(manifest))
            approval_path = bundle / 'approved-release.json'; approval_path.write_text('{}')
            ihx, map_hash, mem = (files[f'firmware/application.{ext}']['sha256']
                                  for ext in ('ihx', 'map', 'mem'))
            report_bytes = contents['reports/build-report.json']
            identity = {'profile': profile,
                'configuration_sha256': assets.sha(assets.configure_firmware.canonical(configuration)),
                'ihx_sha256': ihx, 'map_sha256': map_hash, 'mem_sha256': mem,
                'build_report_sha256': assets.sha(report_bytes),
                'source_manifest_sha256': assets.sha(assets.configure_firmware.canonical(sources)),
                'compiler_sha256': f'{index + 1:064x}', 'nvm_schema': configuration['nvm_schema']}
            code_sha = f'{index + 101:064x}'; definition_sha = f'{index + 201:064x}'
            settings_identity = assets.settings.catalog_settings_identity(
                configuration, ihx, code_sha, definition_sha,
                leader_default=({'format': 'ak820-leader-default-1', 'milliseconds': 300}
                                if 'qmk-settings' in configuration['optional_features'] else None))
            contexts.append(SimpleNamespace(profile=profile, bundle=bundle,
                manifest=manifest, approval=approval_path,
                snapshot=assets.ak820.ReleaseSnapshot(manifest_path.read_bytes(), contents, {}, approval_path.read_bytes())))
            row = firmware_matrix.default_row(profile)
            row.update(identity=identity, settings_identity=settings_identity,
                       release_approved=False, installable=False)
            rows.append(row)
            settings_row = firmware_matrix.default_row(profile)
            settings_row.update(identity=identity, settings_identity=settings_identity)
            settings_rows.append(settings_row)
            import build_capability_catalog as capability_builder
            linked_identity = capability_builder.code_identity(
                assets.pack_ak820.read_ihex(bundle / 'firmware/application.ihx'))
            limits = capability_builder.fixed_limits(bundle / 'reports')
            images.append({'profile': profile, 'build_identity': dict(identity),
                'fixed_limits': limits, 'runtime_qmk_settings': configuration['runtime_qmk_settings'],
                'runtime_ak820_settings': configuration.get('runtime_ak820_settings', []),
                'module_storage': capability_builder.module_contract(configuration, limits, leader_default=settings_identity.get('leader_default')),
                'timing_ms': configuration['timing_ms'], 'compatible_transitions': [],
                'settings_schema': configuration['nvm_schema'],
                'code_identity': linked_identity,
                'features': sorted(configuration['base_features'] + configuration['optional_features'])})
        (root / 'docs/ru').mkdir(parents=True)
        (root / 'docs/INSTALL.md').write_text('AK820-Beta0701-Catalog.zip')
        (root / 'docs/ru/INSTALL.md').write_text('AK820-Beta0701-Catalog.zip')
        for name in assets.guide_files():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            # Real guide text makes the archive link-closure check catch a
            # missing guide newly referenced by another public document.
            path.write_bytes((Path(__file__).resolve().parents[1] / name).read_bytes())
        (root / 'tools/installer').mkdir(parents=True)
        (root / 'tools/installer/profile-catalog.json').write_text('{}')
        settings_catalog = assets.transition_policy.compose_catalog(
            {'format': firmware_matrix.FORMAT, 'profiles': settings_rows})
        capability_catalog = {'images': images}
        matrix = {'format': firmware_matrix.FORMAT, 'profiles': rows}
        (root / 'tools/installer/settings-catalog.json').write_text(json.dumps(settings_catalog))
        (root / 'web').mkdir(exist_ok=True)
        (root / 'web/firmware-matrix.json').write_bytes(assets.canonical(matrix))
        module_profiles = []
        feature_ids = set()
        for profile in self.profiles:
            configuration = ak820_profiles.configuration(profile)
            features = sorted(configuration['base_features'] + configuration['optional_features'])
            feature_ids.update(features)
            module_profiles.append({'id': profile, 'profile': profile, 'default': profile == 'main',
                'title': {'en': profile, 'ru': profile}, 'summary': {'en': 'x', 'ru': 'x'},
                'purpose': {'en': 'x', 'ru': 'x'},
                'optional_features': configuration['optional_features'],
                'configuration': configuration, 'features': features})
        module_descriptions = {'schema': 'ak820-module-descriptions-1',
            'features': [{'id': feature, 'title': {'en': feature, 'ru': feature}}
                         for feature in sorted(feature_ids)], 'profiles': module_profiles}
        (root / 'web/module-descriptions.json').write_bytes(assets.canonical(module_descriptions))
        (root / 'web/capability-catalog.json').write_bytes(assets.canonical(capability_catalog))
        for name in assets.PYTHON_PACKAGE_FILES:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists(): path.write_bytes(('fixture:' + name).encode())
        for context in contexts:
            context.snapshot.host_files.update({name: (root / name).read_bytes() for name in assets.HOST_FILES})
        return bundles_root, tuple(contexts), matrix, settings_catalog, capability_catalog

    def test_rejects_wrong_qmk_target(self):
        for field, value in (('keyboard', 'other/keyboard'), ('keymap', 'default')):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                _, contexts, *_ = self.make_inputs(Path(temp))
                context = contexts[0]
                name = 'reports/build-report.json'
                report = json.loads(context.snapshot.files[name])
                report[field] = value
                context.snapshot.files[name] = json.dumps(report).encode()
                with self.assertRaisesRegex(ValueError, 'not the AK820 Vial target'):
                    assets._identity_from_bundle(context)

    def test_reject_changed_files_after_approval(self):
        for name in ('installer-release.json', 'approved-release.json', 'firmware/application.ihx',
                     'reports/build-report.json', 'tools/installer/ak820.py'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                bundles, contexts, *_ = self.make_inputs(root)
                path = (root if name.startswith('tools/') else contexts[0].bundle) / name
                path.write_bytes(b'changed')
                with patch.object(assets, 'ROOT', root), patch.object(
                        assets.ak820, 'release_contexts', return_value=contexts), self.assertRaisesRegex(ValueError, 'changed'):
                    assets.build(bundles, root / 'out', assets.RELEASE_TAG)
                self.assertFalse((root / 'out').exists())

    def test_reject_changed_file_hash_in_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundles, contexts, *_ = self.make_inputs(root)
            context = contexts[0]
            filename = 'firmware/application.ihx'
            context.snapshot.files[filename] = b'changed'
            (context.bundle / filename).write_bytes(b'changed')
            with patch.object(assets, 'ROOT', root), self.assertRaisesRegex(ValueError, 'hash/size mismatch'):
                assets.approved_files(context)

    def test_archive_version_must_match_the_selected_release(self):
        for tag in ('v0.6.0-beta.7', '0.7.0-beta.1', 'v0.7.0-beta.2', 'v0.7.1-beta.1', 'v0.7.0'):
            with self.subTest(tag=tag), patch.object(assets.ak820, 'release_contexts') as select:
                with self.assertRaisesRegex(ValueError, 'exact package tag'):
                    assets.build(Path('missing'), Path('missing'), tag)
                select.assert_not_called()

    def test_installer_catalog_binds_current_package_paths(self):
        catalog = assets.ak820.profile_catalog()
        self.assertEqual([row['id'] for row in catalog['profiles']], list(assets.RELEASE_PROFILES))
        self.assertEqual(catalog['release_dir'], 'beta0701')
        self.assertEqual(assets.RELEASE_TAG, 'v0.7.0-beta.1')

    def test_build_emits_all_bundles_and_full_public_dependency_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundles, contexts, *_ = self.make_inputs(root)
            output = root / 'output'
            with patch.object(assets, 'ROOT', root), patch.object(
                    assets.ak820, 'release_contexts', return_value=contexts):
                result = assets.build(bundles, output, 'v0.7.0-beta.1')
            self.assertEqual(result['profiles'], len(self.profiles))
            archive = output / 'AK820-Beta0701-Catalog.zip'
            self.assertEqual((output / 'AK820-Beta0701-Catalog.zip.sha256').read_text().split()[0],
                             assets.sha(archive.read_bytes()))
            for package_name in ('AK820-Windows.zip', 'AK820-Linux-x86_64.tar.gz'):
                package = output / package_name
                checksum = output / (package_name + '.sha256')
                self.assertEqual(checksum.read_text().split()[0], assets.sha(package.read_bytes()))
            with zipfile.ZipFile(output / 'AK820-Windows.zip') as zf:
                package_members = zf.namelist()
                self.assertIn('AK820-Python/AK820.cmd', package_members)
                self.assertIn('AK820-Python/INSTALL-en.md', package_members)
                self.assertIn('AK820-Python/INSTALL-ru.md', package_members)
                self.assertIn('AK820-Python/releases/beta0701/main/firmware/application.ihx', package_members)
                self.assertFalse(any(name.endswith('.exe') for name in package_members))
                self.assertFalse(any(name.endswith(('/gui.py', '/build_windows_installer.py',
                    '/build_linux_installer.py', '/requirements-build-windows.txt',
                    '/requirements-build-linux.txt')) for name in package_members))
                package_payload = {name: zf.read(name) for name in package_members}
            self.assert_packaged_markdown_links_resolve(package_payload, 'AK820-Python/')
            with tarfile.open(output / 'AK820-Linux-x86_64.tar.gz', 'r:gz') as tf:
                package_members = tf.getnames()
                self.assertIn('AK820-Python/AK820.sh', package_members)
                self.assertIn('AK820-Python/INSTALL-en.md', package_members)
                self.assertIn('AK820-Python/INSTALL-ru.md', package_members)
                self.assertIn('AK820-Python/releases/beta0701/main/firmware/application.ihx', package_members)
                self.assertFalse(any(name.endswith('.exe') for name in package_members))
                self.assertFalse(any(name.endswith(('/gui.py', '/build_windows_installer.py',
                    '/build_linux_installer.py', '/requirements-build-windows.txt',
                    '/requirements-build-linux.txt')) for name in package_members))
                package_payload = {name: tf.extractfile(name).read()
                                   for name in package_members if tf.getmember(name).isfile()}
            self.assert_packaged_markdown_links_resolve(package_payload, 'AK820-Python/')
            with zipfile.ZipFile(archive) as zf:
                members = {name: zf.read(name) for name in zf.namelist()}
            descriptor = json.loads(members['release-catalog.json'])
            self.assertEqual(descriptor['update_policy'], {'update_protocol': 'ak820-wired-1', 'settings_backward_compatible': False})
            self.assertEqual(descriptor['default_profile'], 'main')
            self.assertEqual(descriptor['installable_profiles'], list(self.profiles))
            for profile in self.profiles:
                prefix = f'profiles/{profile}/'
                self.assertIn(prefix + 'reference/vial.json', members)
                self.assertIn(prefix + 'reports/qualification.json', members)
                self.assertIn(prefix + 'reviews/program-review.md', members)
                self.assertIn(prefix + 'approved-release.json', members)
            for name in assets.guide_files():
                self.assertIn(name, members)
            manifest = json.loads(members['release-manifest.json'])
            for name, item in manifest['files'].items():
                self.assertEqual({'sha256': assets.sha(members[name]), 'size': len(members[name])}, item)

    def test_reduced_catalog_packages_every_manifest_and_approval(self):
        for selected in (('main',), ('main', 'game')):
            count = len(selected)
            with self.subTest(count=count), tempfile.TemporaryDirectory() as temp, \
                 patch.object(self, 'profiles', selected), \
                 patch.object(assets, 'RELEASE_PROFILES', selected), \
                 patch.object(assets.transition_policy, 'RELEASE_PROFILES', selected):
                root = Path(temp)
                bundles, contexts, *_ = self.make_inputs(root)
                with patch.object(assets, 'ROOT', root), patch.object(
                        assets.ak820, 'release_contexts', return_value=contexts):
                    result = assets.build(bundles, root / 'out', 'v0.7.0-beta.1')
                self.assertEqual(result['installable_profiles'], list(selected))
                with zipfile.ZipFile(root / 'out/AK820-Beta0701-Catalog.zip') as archive:
                    for profile in selected:
                        self.assertIn(f'profiles/{profile}/installer-release.json', archive.namelist())
                        self.assertIn(f'profiles/{profile}/approved-release.json', archive.namelist())
                with zipfile.ZipFile(root / 'out/AK820-Windows.zip') as archive:
                    for profile in selected:
                        self.assertIn(f'AK820-Python/releases/beta0701/{profile}/installer-release.json', archive.namelist())
                        self.assertIn(f'AK820-Python/releases/beta0701/{profile}/approved-release.json', archive.namelist())

    def test_rejects_wrong_configuration_identity_settings_or_capability_rows(self):
        for mutation, expected in (
            ('configuration', 'Web matrix identity differs'),
            ('identity', 'Web matrix identity differs'),
            ('settings', 'Source configuration differs from a known package'),
            ('capability', 'Capability image differs'),
            ('version', 'Capability image differs'),
            ('source', 'Capability image differs'),
            ('limits', 'Capability image differs'),
            ('qsids', 'Capability image differs'),
            ('private_ids', 'Capability image differs'),
            ('private_wire', 'Capability image differs'),
            ('leader_default', 'Capability image differs'),
            ('timing', 'Capability image differs'),
            ('transition', 'Capability image differs'),
        ):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temp:
                root = Path(temp); bundles, contexts, matrix, setting, capability = self.make_inputs(root)
                profile = self.profiles[0]
                if mutation == 'configuration': matrix['profiles'][0]['configuration']['profile'] = 'game'
                elif mutation == 'identity': matrix['profiles'][0]['identity']['ihx_sha256'] = 'f' * 64
                elif mutation == 'settings': setting['profiles'][0]['configuration']['profile'] = 'game'
                elif mutation == 'version':
                    storage = capability['images'][0]['module_storage']
                    storage['modules']['qmk_settings']['accepted_record_versions'] = [1, 2, 3]
                elif mutation == 'source':
                    capability['images'][0]['module_storage']['migration']['accepted_source_schemas'].append(0x082002)
                elif mutation == 'limits': capability['images'][0]['fixed_limits']['tap_dance'] = 7
                elif mutation == 'qsids': capability['images'][0]['runtime_qmk_settings'] = [1, 2]
                elif mutation == 'private_ids': capability['images'][0]['runtime_ak820_settings'] = [22]
                elif mutation == 'private_wire': capability['images'][0]['module_storage']['modules']['ak820_settings']['wire_prefix'] = 0xfe
                elif mutation == 'leader_default': capability['images'][0]['module_storage']['modules']['ak820_settings']['fields'][1]['default'] = 301
                elif mutation == 'timing': capability['images'][0]['timing_ms'] = {}
                elif mutation == 'transition': capability['images'][0]['compatible_transitions'] = ['beta.5']
                else: capability['images'][0]['build_identity']['profile'] = 'game'
                (root / 'web/firmware-matrix.json').write_bytes(assets.canonical(matrix))
                (root / 'tools/installer/settings-catalog.json').write_text(json.dumps(setting))
                (root / 'web/capability-catalog.json').write_bytes(assets.canonical(capability))
                output = root / 'output'
                with patch.object(assets, 'ROOT', root), patch.object(
                        assets.ak820, 'release_contexts', return_value=contexts), \
                     self.assertRaisesRegex(ValueError, expected):
                    assets.build(bundles, output, 'v0.7.0-beta.1')
                self.assertFalse(output.exists())

    def test_asset_builder_fails_closed_without_all_approved_contexts(self):
        with tempfile.TemporaryDirectory() as temp:
            bundles, output = Path(temp) / 'bundles', Path(temp) / 'assets'
            bundles.mkdir()
            with patch.object(assets.ak820, 'release_contexts', return_value=()):
                with self.assertRaisesRegex(ValueError, 'exact ordered release'):
                    assets.build(bundles, output, 'v0.7.0-beta.1')
            self.assertFalse(output.exists())

    def test_rejects_duplicate_or_reordered_contexts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); bundles, contexts, *_ = self.make_inputs(root)
            with self.assertRaisesRegex(ValueError, 'exact ordered release'):
                with patch.object(assets.ak820, 'release_contexts', return_value=contexts + (contexts[0],)):
                    with patch.object(assets, 'ROOT', root):
                        assets.build(bundles, root / 'out', 'v0.7.0-beta.1')

    def test_capability_image_order_is_irrelevant_but_profiles_must_be_unique_and_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); bundles, contexts, matrix, setting, capability = self.make_inputs(root)
            capability['images'].reverse()
            (root / 'web/capability-catalog.json').write_bytes(assets.canonical(capability))
            with patch.object(assets, 'ROOT', root), patch.object(
                    assets.ak820, 'release_contexts', return_value=contexts):
                assets.build(bundles, root / 'out', 'v0.7.0-beta.1')
            for invalid in ('duplicate', 'missing'):
                with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as temp2:
                    root = Path(temp2); bundles, contexts, _, _, capability = self.make_inputs(root)
                    if invalid == 'duplicate':
                        capability['images'].append(dict(capability['images'][0]))
                    else:
                        capability['images'].pop()
                    (root / 'web/capability-catalog.json').write_bytes(assets.canonical(capability))
                    with patch.object(assets, 'ROOT', root), patch.object(
                            assets.ak820, 'release_contexts', return_value=contexts), \
                         self.assertRaisesRegex(ValueError, 'capability catalog needs unique release'):
                        assets.build(bundles, root / 'out', 'v0.7.0-beta.1')

    def test_linked_code_identity_uses_complete_windows_algorithm_not_settings_code_hash(self):
        import build_capability_catalog as capability_builder
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); bundles, contexts, matrix, setting, capability = self.make_inputs(root)
            expected = capability_builder.code_identity(
                assets.pack_ak820.read_ihex(contexts[0].bundle / 'firmware/application.ihx'))
            self.assertEqual(capability['images'][0]['code_identity'], expected)
            packed_code_hash = setting['profiles'][0]['settings_identity']['code_sha256']
            self.assertNotEqual(expected['sha256'], packed_code_hash)
            payload = {'firmware-matrix.json': assets.canonical(matrix)}
            for context in contexts:
                for ext in ('ihx', 'map', 'mem'):
                    name = f'profiles/{context.profile}/firmware/application.{ext}'
                    payload[name] = (context.bundle / f'firmware/application.{ext}').read_bytes()
            assets.validate_profile_links(payload,
                contexts, setting, capability)
            for catalog in (matrix, setting):
                catalog['profiles'][0]['settings_identity']['leader_default']['milliseconds'] = 517
            payload['firmware-matrix.json'] = assets.canonical(matrix)
            with self.assertRaisesRegex(ValueError, 'Capability image differs'):
                assets.validate_profile_links(payload, contexts, setting, capability)

    def test_rejects_module_description_registry_drift_preserving_descriptive_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); self.make_inputs(root)
            value = json.loads((root / 'web/module-descriptions.json').read_bytes())
            value['profiles'][0]['configuration']['profile'] = 'game'
            with self.assertRaisesRegex(ValueError, 'Module description profile'):
                assets.validate_module_descriptions(value)


class StandaloneGuideTests(unittest.TestCase):
    def test_rebases_english_and_russian_links_preserving_external_and_anchors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for language, directory in [('en', 'docs'), ('ru', 'docs/ru')]:
                source = root / directory / 'INSTALL.md'
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text('[profiles](profiles/README.md#limits) [status](STATUS.md) '
                                  '[web](https://example.com) [anchor](#local)')
                with patch.object(assets, 'ROOT', root):
                    data = assets.standalone_guide(source).decode()
                self.assertIn('](' + directory + '/profiles/README.md#limits)', data)
                self.assertIn('](' + directory + '/STATUS.md)', data)
                self.assertIn('](https://example.com)', data)
                self.assertIn('](#local)', data)


if __name__ == '__main__': unittest.main()
