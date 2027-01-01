// SPDX-License-Identifier: GPL-2.0-or-later
// Runs the actual EEPROM backend against zero-erased, 0->1 flash, with
// power cuts during individual erase/program bits and journal recovery.
/* Run from qmk-8051-ak820 (without AK820_BOARD: isolate the journal backend):
 * cc -std=c11 -O1 -g -Wall -Wextra -Werror -Wno-clobbered \
 *    -fsanitize=address,undefined -fno-omit-frame-pointer \
 *    -Ikeyboards/ajazz/ak820 keyboards/ajazz/ak820/tests/nvm_powercut.c \
 *    keyboards/ajazz/ak820/ak820_nvm.c keyboards/ajazz/ak820/ak820_crc.c \
 *    -o /tmp/ak820-nvm-test
 * ASAN_OPTIONS=detect_leaks=0 /tmp/ak820-nvm-test
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include "ak820_nvm.h"

static uint8_t flash_image[65536], original[65536], after_cut[65536];
static unsigned long operations, cut_at, commit_end;
static unsigned erase_order;
static bool replace_block;
static jmp_buf power_loss;
static bool inject;
static unsigned erase_count, program_count;

void eeprom_driver_init(void);
void eeprom_read_block(void *, const void *, size_t);
void eeprom_write_block(const void *, void *, size_t);
void eeprom_driver_erase(void);

static void step(void) {
    ++operations;
    if (inject && operations == cut_at) longjmp(power_loss, 1);
}

uint8_t ak820_flash_read(uint16_t address) { return flash_image[address]; }

bool ak820_flash_erase(uint16_t address) {
    unsigned i, bit;
    if (address < AK820_NVM_BASE || address >= AK820_NVM_WRITE_END || (address & 63)) abort();
    ++erase_count;
    for (i = 0; i < 64; ++i) {
        unsigned offset = erase_order == 0 ? i : erase_order == 1 ? 63 - i : (i * 17) % 64;
        for (bit = 0; bit < 8; ++bit) {
            flash_image[address + offset] &= (uint8_t)~(1u << bit);
            step();
        }
    }
    return true;
}

bool ak820_flash_program(uint16_t address, uint8_t value) {
    uint8_t stage[AK820_FLASH_PAGE];
    if (address != AK820_JOURNAL_HEADER || value != 0xa5 || flash_image[address]) abort();
    memcpy(stage, flash_image + address, sizeof(stage));
    stage[0] |= value;
    return ak820_flash_program_page(address, stage);
}

static bool program_byte(uint16_t address, uint8_t value) {
    unsigned bit;
    if (address < AK820_NVM_BASE || address >= AK820_NVM_WRITE_END) abort();
    if (flash_image[address] & (uint8_t)~value) abort();
    for (bit = 0; bit < 8; ++bit) {
        uint8_t mask = (uint8_t)(1u << bit);
        if (replace_block) flash_image[address] &= (uint8_t)~mask;
        flash_image[address] |= value & mask;
        step();
    }
    return true;
}

bool ak820_flash_program_page(uint16_t address, const uint8_t *data) {
    unsigned i;
    if (address & 63) abort();
    ++program_count;
    if (address == AK820_JOURNAL_HEADER) {
        if (data[0] == 0xa5) commit_end = operations + 8 * AK820_FLASH_PAGE;
        else if (data[0]) abort();
        for (i = 9; i < 64; ++i) if (data[i]) abort();
    }
    /* A physical block may lose power partway through programming. Exercise
     * every byte/bit in three orders; do not treat one IAP as atomic. */
    for (i = 0; i != 64; ++i) {
        unsigned offset = erase_order == 0 ? i : erase_order == 1 ? 63 - i : (i * 17) % 64;
        if (!program_byte(address + offset, data[offset])) return false;
    }
    return true;
}

static void require(bool pass, const char *name) {
    if (!pass) { fprintf(stderr, "FAIL %s, cut=%lu, order=%u\n", name, cut_at, erase_order); exit(1); }
}

static void init_fixture(void) {
    unsigned i;
    for (i = 0; i < sizeof(flash_image); ++i) flash_image[i] = (uint8_t)((i * 29 + 113) >> 2);
    memset(flash_image + AK820_JOURNAL_DATA, 0, 128);
    memcpy(original, flash_image, sizeof(original));
    inject = false;
    operations = erase_count = program_count = 0;
    eeprom_driver_init();
}

int main(void) {
    uint8_t desired[64], before[64], readback[64], cross[91];
    unsigned i, order;
    unsigned long max_operations, cut;
    volatile unsigned long cases = 0;
    const uint16_t offset = 7 * 64;
    for (i = 0; i < sizeof(desired); ++i) desired[i] = (uint8_t)(i * 7 + 41);
    for (i = 0; i < sizeof(cross); ++i) cross[i] = (uint8_t)(251 - i * 2);

    require(AK820_NVM_BASE == 0xD700 && AK820_NVM_SIZE == 0x1800 &&
            AK820_JOURNAL_DATA == 0xEF00 && AK820_JOURNAL_HEADER == 0xEF40 &&
            AK820_NVM_WRITE_END == 0xEF80, "v4 storage and journal boundaries");
    init_fixture();
    memcpy(before, flash_image + AK820_NVM_BASE + offset, 64);
    eeprom_write_block(desired, (void *)(uintptr_t)offset, sizeof(desired));
    require(ak820_nvm_ok() && program_count == 4 && erase_count == 4 &&
            operations == 4096 && commit_end == 2560, "four erase and four block commands");
    max_operations = operations;
    eeprom_driver_init();
    eeprom_read_block(readback, (void *)(uintptr_t)offset, sizeof(readback));
    require(!memcmp(desired, readback, 64), "power-cycle persistence");

    // Every bit operation in prepare/commit/target/cleanup, for three erase
    // orders. Recover with a fresh backend state, using the same implementation.
    for (order = 0; order < 6; ++order) {
        erase_order = order / 2; replace_block = order & 1;
        for (cut = 1; cut <= max_operations; ++cut) {
            memcpy(flash_image, original, sizeof(original));
            inject = false;
            eeprom_driver_init();
            operations = 0; cut_at = cut; inject = true;
            if (!setjmp(power_loss)) eeprom_write_block(desired, (void *)(uintptr_t)offset, 64);
            inject = false;
            eeprom_driver_init();
            require(ak820_nvm_ok(), "recovery after power cut");
            eeprom_read_block(readback, (void *)(uintptr_t)offset, 64);
            require(!memcmp(readback, before, 64) || !memcmp(readback, desired, 64), "page is old or new, never torn");
            require(!memcmp(flash_image, original, AK820_NVM_BASE + offset) &&
                    !memcmp(flash_image + AK820_NVM_BASE + offset + 64, original + AK820_NVM_BASE + offset + 64,
                            AK820_NVM_SIZE - offset - 64), "only target or journal changed");
            if (cut <= 2048) require(!memcmp(readback, before, 64), "uncommitted page not published");
            if (cut >= commit_end) require(!memcmp(readback, desired, 64), "committed page not lost");
            require(!memcmp(flash_image + AK820_NVM_WRITE_END, original + AK820_NVM_WRITE_END,
                            sizeof(flash_image) - AK820_NVM_WRITE_END), "manifest and tail unchanged");
            ++cases;
        }
    }

    // Exercise every interruption on the last page too, adjacent to the journal.
    {
        const uint16_t last = AK820_NVM_SIZE - AK820_FLASH_PAGE;
        init_fixture();
        memcpy(before, flash_image + AK820_NVM_BASE + last, 64);
        eeprom_write_block(desired, (void *)(uintptr_t)last, 64);
        max_operations = operations;
        for (order = 0; order < 6; ++order) {
            erase_order = order / 2; replace_block = order & 1;
            for (cut = 1; cut <= max_operations; ++cut) {
                memcpy(flash_image, original, sizeof(original));
                inject = false; eeprom_driver_init();
                operations = 0; cut_at = cut; inject = true;
                if (!setjmp(power_loss)) eeprom_write_block(desired, (void *)(uintptr_t)last, 64);
                inject = false; eeprom_driver_init();
                require(ak820_nvm_ok(), "last page recovery");
                eeprom_read_block(readback, (void *)(uintptr_t)last, 64);
                require(!memcmp(readback, before, 64) || !memcmp(readback, desired, 64), "last page old or new");
                require(!memcmp(flash_image, original, AK820_NVM_BASE + last), "last page preserves preceding data");
                require(!memcmp(flash_image + AK820_NVM_WRITE_END, original + AK820_NVM_WRITE_END,
                                sizeof(flash_image) - AK820_NVM_WRITE_END), "last page preserves protected tail");
                ++cases;
            }
        }
    }

    // Interrupt replay itself after a valid committed record is left behind.
    for (order = 0; order < 6; ++order) {
        erase_order = order / 2; replace_block = order & 1;
        init_fixture();
        eeprom_write_block(desired, (void *)(uintptr_t)offset, 64);
        memcpy(flash_image, original, sizeof(original));
        eeprom_driver_init(); operations = 0; cut_at = commit_end; inject = true;
        if (!setjmp(power_loss)) eeprom_write_block(desired, (void *)(uintptr_t)offset, 64);
        inject = false;
        require(flash_image[AK820_JOURNAL_HEADER] == 0xa5 &&
                !memcmp(flash_image + AK820_NVM_BASE + offset, original + AK820_NVM_BASE + offset, 64),
                "actual commit boundary before target erase");
        memcpy(after_cut, flash_image, sizeof(after_cut));
        operations = 0; eeprom_driver_init(); max_operations = operations;
        require(max_operations == 1536, "recovery must run");
        for (cut = 1; cut <= max_operations; ++cut) {
            memcpy(flash_image, after_cut, sizeof(after_cut));
            operations = 0; cut_at = cut; inject = true;
            if (!setjmp(power_loss)) eeprom_driver_init();
            inject = false; eeprom_driver_init();
            require(ak820_nvm_ok(), "repeated recovery");
            eeprom_read_block(readback, (void *)(uintptr_t)offset, 64);
            require(!memcmp(readback, desired, 64), "committed journal replays new page");
            ++cases;
        }
    }

    init_fixture();
    ak820_nvm_begin();
    for (i = 0; i < 64; ++i) eeprom_write_block(desired + i, (void *)(uintptr_t)(offset + i), 1);
    require(operations == 0, "batch coalesces bytes");
    ak820_nvm_flush();
    require(ak820_nvm_ok() && erase_count == 4 && program_count == 4, "one journal transaction for page");
    ak820_nvm_end();
    operations = 0;
    eeprom_write_block(desired, (void *)(uintptr_t)offset, 64);
    require(operations == 0, "retry of durable same data does not erase");
    eeprom_write_block(cross, (void *)(uintptr_t)(offset + 53), sizeof(cross));
    eeprom_driver_init();
    for (i = 0; i < sizeof(cross); ++i) require(ak820_flash_read(AK820_NVM_BASE + offset + 53 + i) == cross[i], "cross-page write");
    operations = 0;
    eeprom_write_block(cross, (void *)(uintptr_t)(AK820_NVM_SIZE - 5), 6);
    require(!ak820_nvm_ok() && operations == 0, "out-of-bounds request rejected before mutation");
    // Every valid page can become the cache, including the final page. Diagnostic
    // high bytes stay zero; a repeated unchanged byte does not write flash.
    init_fixture();
    for (i = 0; i < AK820_NVM_SIZE / AK820_FLASH_PAGE; ++i) {
        uint16_t address = i * AK820_FLASH_PAGE + 63;
        uint8_t value = flash_image[AK820_NVM_BASE + address];
        uint8_t diagnostic[7], observed;
        eeprom_write_block(&value, (void *)(uintptr_t)address, 1);
        eeprom_read_block(&observed, (void *)(uintptr_t)address, 1);
        ak820_nvm_diagnostic(diagnostic);
        require(ak820_nvm_ok() && diagnostic[1] && diagnostic[4] == i && !diagnostic[5], "all cache page indices and diagnostic width");
        require(observed == value && !operations, "all-page unchanged writes and cached reads");
    }
    eeprom_driver_erase();
    require(ak820_nvm_ok(), "complete byte-indexed erase");
    for (i = 0; i < AK820_NVM_SIZE; ++i)
        require(!flash_image[AK820_NVM_BASE + i], "erase reaches every byte through the final page");
    require(!memcmp(flash_image, original, AK820_NVM_BASE), "all-page erase preserves code and loader");
    require(!memcmp(flash_image + AK820_NVM_WRITE_END, original + AK820_NVM_WRITE_END,
                    sizeof(flash_image) - AK820_NVM_WRITE_END), "all-page erase preserves protected tail");
    // Stored journal page numbers remain 16-bit. No high byte may be dropped
    // before checking the valid range, and rejection never mutates flash.
    for (i = 0; i < 3; ++i) {
        const uint16_t bad_pages[] = {AK820_NVM_SIZE / AK820_FLASH_PAGE, 256, 65535};
        uint8_t *header;
        unsigned j;
        init_fixture();
        header = flash_image + AK820_JOURNAL_HEADER;
        header[0] = 0xa5;
        header[1] = (uint8_t)bad_pages[i];
        header[2] = (uint8_t)(bad_pages[i] >> 8);
        header[3] = header[4] = 0;
        for (j = 1; j < 5; ++j) header[j + 4] = (uint8_t)~header[j];
        eeprom_driver_init();
        ak820_nvm_diagnostic(readback);
        require(!ak820_nvm_ok() && readback[6] == AK820_NVM_FAULT_RECOVERY_PAGE && !operations, "full-width malformed journal page rejection");
    }
    printf("PASS: %lu power-cut cases plus persistence, batching, retry, bounds, cross-page checks\n", cases);
    return 0;
}
