// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

/* Schema 4 aligns journal boundaries with row boundaries. */
#define AK820_TAP_DANCE_ADDR 0x06c4u
#define AK820_KEY_OVERRIDE_ADDR 0x0718u
#define AK820_SETTINGS_ADDR 0x0780u
#define AK820_SETTINGS_SIZE 52u
#define AK820_ALT_REPEAT_ADDR 0x07c0u
#define AK820_ALT_REPEAT_SIZE 6u
#define AK820_EXTENSION_ENTRIES 8u
#define AK820_EXTENSION_SLOT_SIZE 10u
#define AK820_EXTENSION_OFFSET(i) ((i) * AK820_EXTENSION_SLOT_SIZE)
_Static_assert(AK820_TAP_DANCE_ADDR + AK820_EXTENSION_OFFSET(6) == 0x700u, "Tap Dance page");
_Static_assert(AK820_KEY_OVERRIDE_ADDR + AK820_EXTENSION_OFFSET(4) == 0x740u, "Key Override page");
_Static_assert(AK820_TAP_DANCE_ADDR + AK820_EXTENSION_OFFSET(8) <= AK820_KEY_OVERRIDE_ADDR, "Tap Dance extent");
_Static_assert(AK820_KEY_OVERRIDE_ADDR + AK820_EXTENSION_OFFSET(8) <= AK820_SETTINGS_ADDR, "Key Override extent");
_Static_assert(AK820_SETTINGS_ADDR + AK820_SETTINGS_SIZE <= AK820_ALT_REPEAT_ADDR, "Settings extent");
_Static_assert(AK820_ALT_REPEAT_ADDR + AK820_EXTENSION_ENTRIES * AK820_ALT_REPEAT_SIZE == 0x7f0u, "Alternate Repeat extent");
