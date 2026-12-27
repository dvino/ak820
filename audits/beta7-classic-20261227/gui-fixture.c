// SPDX-License-Identifier: GPL-2.0-or-later
/* In-memory storage and observable side effects for the production host C. */
#include <assert.h>
#include <string.h>
#include "ak820_settings.h"
static uint8_t storage[AK820_NVM_SIZE];
static unsigned writes, clears, applications;
static uint8_t applied;
static bool healthy = true;
bool ak820_nvm_ok(void) { return healthy; }
void ak820_nvm_schema_fault(void) { healthy = false; }
void ak820_nvm_flush(void) {}
void clear_keyboard(void) { ++clears; }
void ak820_autoshift_configure(uint8_t flags) { applied = flags; ++applications; }
void ak820_magic_configure(uint16_t flags) { (void)flags; }
void ak820_caps_word_configure(uint8_t ru) { (void)ru; }
void ak820_eeprom_read_block_xdata(void *out, const void *addr, size_t n) { memcpy(out, storage + (size_t)addr, n); }
void ak820_eeprom_update_block_xdata(const void *in, void *addr, size_t n) {
    assert((size_t)addr == AK820_SETTINGS_ADDR && n == AK820_SETTINGS_SIZE);
    ++writes; memcpy(storage + (size_t)addr, in, n);
}
void fixture_start(void) { memset(storage, 0xff, sizeof(storage)); ak820_settings_init(); }
void fixture_session(uint8_t flags) { applied = flags; }
unsigned fixture_applied(void) { return applied; }
unsigned fixture_applications(void) { return applications; }
unsigned fixture_writes(void) { return writes; }
unsigned fixture_clears(void) { return clears; }
int fixture_access(unsigned prefix, unsigned id, uint8_t *out, const uint8_t *in, unsigned capacity) {
    return ak820_settings_access(prefix, id, out, in, capacity);
}
