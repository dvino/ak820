#!/usr/bin/env python3
"""Historical layout is diagnosed, and prior-image trial transfer is rejected."""
import test_trial_candidate as candidate
from test_entropy_schema import legacy_nvm
import pack_ak820 as packer
import prepare_ak820_trial as trial_builder


class LegacyTrialMigrationTest(candidate.TrialCandidateTest):
    def test_historical_readback_rejected_before_output(self):
        rom = bytearray(self.live)
        rom[0xc700:0xef00] = legacy_nvm()
        before = bytes(rom)
        files = self.session_bytes()
        out = self.root / 'old-rejected'
        with self.assertRaisesRegex(ValueError, 'earlier images is unsupported'):
            trial_builder.write_trial(self.ihx, self.mapfile,
                self.root / 'reference/stock-full.bin', self.nativepath, self.backup, out,
                current_rom=before, current_trial=self.payloads['trial'],
                source_build_id=packer.LEGACY_BUILD_ID, target_build_id=packer.EXTENSION_BUILD_ID)
        self.assertFalse(out.exists())
        self.assertEqual(bytes(rom), before)
        self.assertEqual(self.session_bytes(), files)
        self.application.assert_not_called()
        self.hid.assert_not_called()


for _name in dir(candidate.TrialCandidateTest):
    if _name.startswith('test_'):
        setattr(LegacyTrialMigrationTest, _name, None)
