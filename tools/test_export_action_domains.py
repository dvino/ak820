"""Check the nine offline admission maps and exact release boundaries."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import export_action_domains as exporter


def fixture(ihx):
    # Exercise the version-specific predicates alone, without pretending
    # to reconstruct the older packed image or authorize an upgrade.
    catalog = json.loads((exporter.ROOT / 'tools/installer/settings-catalog.json').read_bytes())
    for key in ('identity', 'settings_identity', 'reproducible_identity'):
        catalog['profiles'][0][key]['ihx_sha256'] = ihx
    if ihx in exporter.IMAGES:
        row = catalog['profiles'][0]
        row['settings_identity']['code_sha256'], row['reproducible_identity']['symbols_sha256'] = exporter.IMAGES[ihx]
    catalog['settings_transitions'] = [{'source': ihx, 'target': ihx}]
    return catalog


class ExportTests(unittest.TestCase):
    def test_maps(self):
        for ihx, count, pinned in (
            (exporter.settings.EXPANDED_ACTIONS_IHX, (7255, 162, 5431),
             '5adc197e6ddc99316ba7651dccf4bcd0a1fc3b9b9b0b65a7dab5b553981e6247'),
            (exporter.settings.BETA2_ACTIONS_IHX, (7333, 211, 6950),
             'f8c00f5b4a59338f4b78a5963098d5e22ae483232c6ae2aae293830cdb946da1'),
        ):
            with self.subTest(ihx=ihx), tempfile.TemporaryDirectory() as tmp:
                source, out = Path(tmp) / 'catalog.json', Path(tmp) / 'maps'
                source.write_text(json.dumps(fixture(ihx)))
                report = exporter.export(source, out)
                self.assertEqual(report, json.loads((out / 'checks.json').read_bytes()))
                self.assertIsNone(report['linked_corroboration'])
                maps = report['maps']
                self.assertEqual(tuple(maps[k]['accepted'] for k in exporter.FIELDS), count)
                self.assertEqual(sha256(json.dumps(maps, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
                                 pinned)
                for name in exporter.CONTEXTS + exporter.FIELDS:
                    data = (out / (name + '.bin')).read_bytes()
                    self.assertEqual(set(data), {0, 1})
                    self.assertEqual(maps[name], dict(bytes=65536, accepted=sum(data), sha256=sha256(data).hexdigest()))
                    self.assertEqual(len(data), 65536)
                with self.assertRaises(FileExistsError):
                    exporter.export(source, out)

    def test_version_specific_overrides(self):
        for ihx in (exporter.settings.EXPANDED_ACTIONS_IHX, exporter.settings.BETA2_ACTIONS_IHX):
            image = exporter.image_for(fixture(ihx))
            later = ihx == exporter.settings.BETA2_ACTIONS_IHX
            for key in (0xa5, 0xc2, 0xcd, 0xdf):
                self.assertEqual(exporter.permitted(image, 'trigger', key), later)
                self.assertEqual(exporter.permitted(image, 'override', key | 0x100), later)
                self.assertFalse(exporter.permitted(image, 'override', key | 0x1000))
                self.assertFalse(exporter.permitted(image, 'trigger', key | 0x100))
            self.assertEqual(exporter.permitted(image, 'generated', 0x7800), later)
            for code in range(0x701e, 0x7024):
                self.assertEqual(exporter.permitted(image, 'generated', code), later and 0x7020 <= code <= 0x7022)

    def test_unknown_or_mixed_catalog(self):
        with self.assertRaises(ValueError):
            exporter.image_for(fixture('0' * 64))
        for mutate in ('repeat', 'schema', 'fields', 'default', 'reproducible', 'transitions'):
            catalog = fixture(exporter.settings.BETA2_ACTIONS_IHX)
            row = catalog['profiles'][0]
            if mutate == 'repeat':
                catalog['profiles'].append(row)
            elif mutate == 'schema':
                row['settings_identity']['nvm_schema'] = 1
            elif mutate == 'fields':
                row['settings_identity']['unknown'] = True
            elif mutate == 'default':
                catalog['default_profile'] = 'another'
            elif mutate == 'reproducible':
                row['reproducible_identity']['ihx_sha256'] = exporter.settings.EXPANDED_ACTIONS_IHX
            else:
                catalog['settings_transitions'] = []
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                exporter.image_for(catalog)

    def test_identity_fields_are_bound_to_ihx(self):
        for ihx in exporter.IMAGES:
            for key in ('code_sha256', 'definition_sha256', 'symbols_sha256',
                        'configuration_sha256', 'compiler_sha256'):
                data = fixture(ihx)
                row = data['profiles'][0]
                for block in ('settings_identity', 'identity', 'reproducible_identity'):
                    if key in row[block]:
                        row[block][key] = '0' * 64
                with self.subTest(ihx=ihx, field=key), self.assertRaises(ValueError):
                    exporter.image_for(data)

    def test_linked_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = exporter.image_for(fixture(exporter.settings.BETA2_ACTIONS_IHX))
            maps = {name: bytes([0, 1]) * 32768 for name in exporter.FIELDS}
            proof = dict(image_sha256=image['ihx_sha256'], hardware_validated=False,
                         physical_device_commands=0, domains={}, contracts={})
            for name, data in maps.items():
                (root / (name + '.bin')).write_bytes(data)
                info = {'cases': len(data), 'accepted': sum(data)}
                if name == 'trigger':
                    proof['contracts'][name] = dict(info, results_sha256=sha256(data).hexdigest())
                else:
                    proof['domains'][name] = dict(info, sha256=sha256(data).hexdigest())
            (root / 'checks.json').write_text(json.dumps(proof))
            self.assertEqual(exporter.compare_linked(root, image, maps)['maps'], list(exporter.FIELDS))
            for name in exporter.FIELDS:
                path = root / (name + '.bin')
                path.write_bytes(maps[name][::-1])
                with self.subTest(name=name), self.assertRaises(ValueError):
                    exporter.compare_linked(root, image, maps)
                path.write_bytes(maps[name])
            proof['image_sha256'] = exporter.settings.EXPANDED_ACTIONS_IHX
            (root / 'checks.json').write_text(json.dumps(proof))
            with self.assertRaises(ValueError):
                exporter.compare_linked(root, image, maps)


if __name__ == '__main__':
    unittest.main()
