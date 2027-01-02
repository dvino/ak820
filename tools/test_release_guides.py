from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import release_guides as builder


class GuideTests(unittest.TestCase):
    def test_missing_or_symlinked_public_guide_blocks_inventory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            guide = root / builder.PUBLIC_GUIDES[0]
            guide.parent.mkdir(parents=True, exist_ok=True)
            guide.write_text('guide', encoding='utf-8')
            with patch.object(builder, 'ROOT', root):
                with self.assertRaisesRegex(ValueError, 'Missing or unsafe public guide'):
                    builder.guide_files()
                for name in builder.PUBLIC_GUIDES[1:]:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text('guide', encoding='utf-8')
                for name in builder.PUBLIC_ASSETS:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'image fixture')
                self.assertEqual(builder.guide_files(), [*builder.PUBLIC_GUIDES, *builder.PUBLIC_ASSETS])
                guide.unlink()
                outside = root / 'outside.md'
                outside.write_text('private', encoding='utf-8')
                guide.symlink_to(outside)
                with self.assertRaisesRegex(ValueError, 'Missing or unsafe public guide'):
                    builder.guide_files()

    def test_public_readme_images_are_explicit_binary_hash_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in builder.PUBLIC_GUIDES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('guide', encoding='utf-8')
            for name in builder.PUBLIC_ASSETS:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'\x00\xffwebp fixture')
            with patch.object(builder, 'ROOT', root):
                names = builder.guide_files()
                self.assertEqual(set(names), set((*builder.PUBLIC_GUIDES, *builder.PUBLIC_ASSETS)))
                (root / builder.PUBLIC_GUIDES[0]).write_bytes(b'\xff')
                with self.assertRaisesRegex(ValueError, 'Invalid UTF-8'):
                    builder.guide_files()
