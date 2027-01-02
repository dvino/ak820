import os
import unittest
from pathlib import Path

import linked
import td_origin


class ProofTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.rows, cls.tables, _, cls.code = linked.load(Path(os.environ["AK820_BUILD"]))

    def test_exact_link(self):
        self.assertEqual(
            td_origin.check(self.rows, self.tables, self.code),
            {
                0x5BC9: set(range(0x7C7, 0x7E7, 4)),
                0x5E9D: set(range(0x7C6, 0x7E6, 4)),
            },
        )

    def test_changed_branch_or_helper_rejected(self):
        for pc in (0x5B96, 0x5E89, 0x5A98, 0x30C5):
            code = dict(self.code)
            code[pc] ^= 1
            with self.subTest(pc=pc), self.assertRaises(ValueError):
                td_origin.check(self.rows, self.tables, code)

    def test_computed_side_entry_rejected(self):
        for target in (0x5BC9, 0x5E9D, 0x5F32):
            tables = list(self.tables) + [{"pc": 0, "targets": [[target, "mutation"]]}]
            with self.subTest(target=target), self.assertRaises(ValueError):
                td_origin.check(self.rows, tables, self.code)


if __name__ == "__main__":
    unittest.main()
