// SPDX-License-Identifier: GPL-2.0-or-later
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "ak820_settings.h"
#include "ak820_crc.h"
#include "ak820_leader_timeout.h"
static unsigned writes, clears, faults, magic_calls;
static uint8_t applied_as, applied_language;
static uint16_t applied_magic;
static bool healthy = true, fail_write, fail_flush;
static uint8_t storage[AK820_NVM_SIZE];
bool ak820_nvm_ok(void) { return healthy; }
void ak820_nvm_schema_fault(void) { ++faults; healthy = false; }
void ak820_nvm_flush(void) { if (fail_flush) healthy = false; }
void clear_keyboard(void) { ++clears; }
void ak820_autoshift_configure(uint8_t v) { applied_as = v; }
void ak820_caps_word_configure(uint8_t v) { applied_language = v; }
void ak820_magic_configure(uint16_t v) { ++magic_calls; applied_magic = v; }
void ak820_eeprom_read_block_xdata(void *out, const void *addr, size_t n) { memcpy(out, storage + (size_t)addr, n); }
void ak820_eeprom_update_block_xdata(const void *in, void *addr, size_t n) {
    assert((size_t)addr == AK820_SETTINGS_ADDR && n == AK820_SETTINGS_SIZE);
    ++writes;
    if (fail_write) { healthy = false; return; }
    memcpy(storage + (size_t)addr, in, n);
}
static int get(uint8_t ns, uint16_t id, uint8_t *v, uint8_t n) { return ak820_settings_access(ns, id, v, NULL, n); }
static int set(uint8_t ns, uint16_t id, const uint8_t *v, uint8_t n) { return ak820_settings_access(ns, id, NULL, v, n); }
static uint8_t width(unsigned id) {
    return id == 21 ? 4 : (id == 1 || id == 3 || id == 5 || id == 20 ||
        id == 22 || id == 23 || id == 24 || id == 26 ? 1 : 2);
}
static bool active(unsigned id) {
    if (!id || id > 27 || id == 8) return false;
#ifndef AK820_COMPACT_AUTOSHIFT
    if (id == 3 || id == 4) return false;
#endif
#ifndef AK820_COMPACT_ONESHOT
    if (id == 5 || id == 6) return false;
#endif
#if !defined(MOUSEKEY_ENABLE) && !defined(AK820_COMPACT_MOUSEKEY)
    if (id >= 9 && id <= 17) return false;
#endif
    return true;
}
static void seal_record(uint8_t *p) {
    uint16_t crc = ak820_crc16(p, 50); p[50] = crc; p[51] = crc >> 8;
}
static void check_query_and_widths(void) {
    uint8_t output[32], value[5]; unsigned cursor, size, id, n, used;
    for (cursor = 0; cursor <= 29; ++cursor) {
        for (size = 0; size <= 32; ++size) {
            memset(output, 0x5a, sizeof(output));
            ak820_settings_query(cursor, output, size);
            used = 0;
            for (id = 1; id <= 27 && used + 2 <= size; ++id) {
                if (active(id) && id > cursor) {
                    assert(output[used++] == id); assert(output[used++] == 0);
                }
            }
            for (; used < size; ++used) assert(output[used] == 0xff);
            for (; used < sizeof(output); ++used) assert(output[used] == 0x5a);
        }
    }
    for (id = 0; id <= 28; ++id) {
        for (n = 0; n <= 5; ++n) {
            unsigned before_writes = writes, before_clears = clears;
            memset(output, 0x5a, sizeof(output)); memset(value, 0, sizeof(value));
            int expected = active(id) && n >= width(id) ? 0 : -1;
            assert(get(0xfe, id, output, n) == expected);
            if (expected) for (used = 0; used < sizeof(output); ++used) assert(output[used] == 0x5a);
            else for (used = width(id); used < sizeof(output); ++used) assert(output[used] == 0x5a);
            /* Save the current value: a short or equal write must have no effect. */
            if (active(id)) assert(!get(0xfe,id,value,5));
            assert(set(0xfe,id,value,n) == expected);
            assert(writes == before_writes && clears == before_clears);
        }
    }
    for (id = 29; id <= 65535; ++id) {
        assert(get(0xfe,id,output,5) == -1);
        assert(set(0xfe,id,value,5) == -1);
    }
    assert(get(0xfd, 0x116, output, 5) == -1);
    assert(set(0xfd, 0x116, value, 5) == -1);
}
static void check_save_and_reset(void) {
    uint8_t v[4] = {0}; unsigned w, c;
    memset(storage + AK820_SETTINGS_ADDR, 0xff, AK820_SETTINGS_SIZE);
    healthy = true; ak820_settings_init();
    /* Both same/changed writes and healthy/unhealthy persistence paths. */
    w=writes; c=clears; v[0]=40; assert(!set(0xfe,2,v,2));
    assert(writes==w && clears==c);
    v[0]=41; assert(!set(0xfe,2,v,2)); assert(writes==w+1 && clears==c+1);
    healthy=false; w=writes; c=clears; v[0]=41;
    assert(set(0xfe,2,v,2)==-1 && writes==w && clears==c);
    v[0]=42; assert(set(0xfe,2,v,2)==-1 && writes==w && clears==c);
    healthy=true;
    v[0]=0; assert(!set(0xfd,22,v,1));
#ifdef AK820_COMPACT_LEADER
    v[0]=0x58; v[1]=2; assert(!set(0xfd,23,v,2));
#endif
#ifdef AK820_COMPACT_AUTOSHIFT
    applied_as=1; v[0]=0; assert(!set(0xfe,3,v,1) && applied_as==1);
    v[0]=1; assert(!set(0xfe,3,v,1) && applied_as==1);
    applied_as=0; assert(!set(0xfe,3,v,1) && applied_as==0);
#endif
    v[0]=1; assert(!set(0xfe,22,v,1));
    assert(!ak820_settings_reset(false));
    assert(ak820_settings_caps_word_language()==0 && ak820_settings_tapping_flags()==0);
#ifdef AK820_COMPACT_LEADER
    assert(ak820_settings_leader_timeout()==600);
#endif
#ifdef AK820_COMPACT_AUTOSHIFT
    assert(applied_as==0);
#endif
    assert(!ak820_settings_reset(true)); assert(ak820_settings_caps_word_language()==1);
#ifdef AK820_COMPACT_LEADER
    assert(ak820_settings_leader_timeout()==AK820_LEADER_TIMEOUT);
#endif
    v[0]=55; v[1]=0; assert(!set(0xfe,2,v,2));
    fail_write=true; w=writes; c=clears; v[0]=56;
    assert(set(0xfe,2,v,2)==-1 && writes==w+1 && clears==c+1);
    assert(ak820_settings_combo_term()==55 && !healthy);
    w=writes; c=clears; assert(ak820_settings_reset(true)==-1 && writes==w && clears==c);
    fail_write=false; healthy=true; ak820_settings_init(); assert(ak820_settings_combo_term()==55);
    /* A flush fault also prevents publication, with no second write or retry. */
    fail_flush=true; w=writes; c=clears; v[0]=57;
    assert(set(0xfe,2,v,2)==-1 && writes==w+1 && clears==c+1);
    assert(ak820_settings_combo_term()==55 && !healthy);
    fail_flush=false; healthy=true;
}
static void check_record_corruption(void) {
    uint8_t good[AK820_SETTINGS_SIZE], before[AK820_SETTINGS_SIZE]; unsigned i, f, w;
    /* A nonblank valid record makes CRC and schema errors distinguishable. */
    memset(storage + AK820_SETTINGS_ADDR, 0xff, AK820_SETTINGS_SIZE); healthy=true;
    ak820_settings_init(); { uint8_t v[2]={55,0}; assert(!set(0xfe,2,v,2)); }
    memcpy(good,storage+AK820_SETTINGS_ADDR,sizeof(good));
    for (i=0;i<sizeof(good);++i) {
        memcpy(storage+AK820_SETTINGS_ADDR,good,sizeof(good));
        storage[AK820_SETTINGS_ADDR+i] ^= 1;
        memcpy(before,storage+AK820_SETTINGS_ADDR,sizeof(before));
        f=faults; w=writes; healthy=true; ak820_settings_init();
        assert(!healthy && faults==f+1 && writes==w && ak820_settings_combo_term()==40);
        assert(!memcmp(before,storage+AK820_SETTINGS_ADDR,sizeof(before)));
        /* All valid single-byte data changes must be accepted after reseal;
         * header mismatches and byte 31's reserved bit are invalid. */
        seal_record(storage+AK820_SETTINGS_ADDR); f=faults; w=writes; healthy=true;
        ak820_settings_init();
        if (i < 5 || i == 31) assert(!healthy && faults==f+1);
        else assert(healthy && faults==f);
        assert(writes==w);
    }
    /* Valid CRC does not excuse invalid fields at each persisted limit. */
    {
        static const struct { uint8_t pos, lo, hi, bytes; } bad[] = {
            {5,16,0,1},{6,0x11,0x27,2},{8,0x11,0x27,2},{10,0xe9,3,2},
            {12,0xe9,3,2},{14,0xe9,3,2},{16,128,0,1},{17,2,0,1},
            {18,0x61,0xea,2},{20,0,0,2},{20,0xe9,3,2},{22,51,0,1},
            {23,101,0,1},{24,16,0,1},{25,0x11,0x27,2},{27,0x11,0x27,2},
            {29,0,4,2},{31,1,0,1},{32,0x11,0x27,2},{34,0x11,0x27,2},
            {36,0xe9,3,2},{38,0xe9,3,2},{40,0xe9,3,2},{42,0x11,0x27,2},
            {44,0x11,0x27,2},{46,0xe9,3,2},{48,0xe9,3,2}
        };
        for (i=0;i<sizeof(bad)/sizeof(bad[0]);++i) {
            uint8_t *p=storage+AK820_SETTINGS_ADDR;
            memcpy(p,good,sizeof(good)); p[bad[i].pos]=bad[i].lo;
            if (bad[i].bytes==2) p[bad[i].pos+1]=bad[i].hi;
            seal_record(p); memcpy(before,p,sizeof(before)); f=faults; w=writes;
            healthy=true; ak820_settings_init();
            assert(!healthy && faults==f+1 && writes==w && !memcmp(before,p,sizeof(before)));
        }
    }
    for (i=0;i<2;++i) {
        uint8_t blank = i ? 0xff : 0;
        memset(storage+AK820_SETTINGS_ADDR,blank,sizeof(good)); healthy=true;
        f=faults; w=writes; ak820_settings_init(); assert(healthy && faults==f && writes==w);
    }
}
int main(void) {
    uint8_t v[4] = {0}, out[32], good[52]; unsigned id, i;
    memset(storage, 0xff, sizeof(storage)); ak820_settings_init();
    assert(healthy && !writes && ak820_settings_oneshot_timeout() == 5000);
    assert(ak820_settings_oneshot_toggle() == 5 && ak820_settings_tapping_toggle() == 5);
    assert(ak820_settings_quick_tap_term() == 200 && ak820_settings_flow_tap_term() == 0);
    assert(ak820_settings_mouse(0) == 10 && ak820_settings_mouse(8) == 40);
    ak820_settings_query(0, out, sizeof(out));
    for (i = 0; i < 16 && out[2*i] != 255; ++i) assert(!out[2*i+1]);
    if (i == 16) { uint8_t last = out[30]; ak820_settings_query(last, out, sizeof(out)); assert(out[0] > last && out[0] <= 27); }
    ak820_settings_query(65535, out, sizeof(out)); for (i=0;i<32;++i) assert(out[i] == 255);
    for (id = 1; id <= 27; ++id) {
        uint8_t width = id == 21 ? 4 : (id == 1 || id == 3 || id == 5 || id == 20 || id == 22 || id == 23 || id == 24 || id == 26 ? 1 : 2);
        memset(v, 0, sizeof(v));
        if (get(0xfe, id, v, 4)) { assert(id == 8 || id == 3 || id == 4 || id == 5 || id == 6 || (id >= 9 && id <= 17)); continue; }
        assert(get(0xfe, id, out, width - 1) == -1);
        assert(set(0xfe, id, v, width - 1) == -1);
        assert(!set(0xfe, id, v, width));
    }
    assert(get(0xfe, 28, out, 4) == -1 && get(0xfd, 2, out, 4) == -1);
    /* Exercise every active standard field at its boundary and reject an
     * out-of-range value without cancellation or a storage write. */
    {
        static const uint16_t max[] = {0,15,10000,127,1000,50,60000,10000,0,
            10000,10000,1000,1000,1000,10000,10000,1000,1000,
            1000,1000,100,1023,1,1,1,10000,1,10000};
        for (id = 1; id <= 27; ++id) {
            uint8_t width = id == 21 ? 4 : (id == 1 || id == 3 || id == 5 || id == 20 || id == 22 || id == 23 || id == 24 || id == 26 ? 1 : 2);
            unsigned before_writes, before_clears; uint16_t bad;
            if (get(0xfe,id,out,4)) continue;
            memset(v,0,sizeof(v)); v[0] = max[id]; v[1] = max[id] >> 8;
            assert(!set(0xfe,id,v,width));
            assert(!get(0xfe,id,out,4));
            assert(out[0] == v[0] && (width == 1 || out[1] == v[1]));
            bad = max[id] + 1; v[0] = bad; v[1] = bad >> 8;
            before_writes = writes; before_clears = clears;
            assert(set(0xfe,id,v,width) == -1);
            assert(writes == before_writes && clears == before_clears);
            ak820_settings_init(); assert(healthy);
        }
        assert(!ak820_settings_reset(true));
    }
    v[0] = 1; assert(!set(0xfe, 22, v, 1)); assert(ak820_settings_tapping_flags() == 1);
    assert(!set(0xfd, 22, v, 1)); assert(ak820_settings_caps_word_language() == 1);
    v[0] = 0; assert(!set(0xfd, 22, v, 1)); assert(ak820_settings_tapping_flags() == 1);
    v[0] = 2; assert(set(0xfe, 22, v, 1) == -1);
    v[0] = 0; v[1] = 4; assert(set(0xfe, 21, v, 4) == -1);
    v[1] = 0; v[2] = 1; assert(set(0xfe, 21, v, 4) == -1);
    v[0] = 7; v[2] = 0; assert(!set(0xfe, 21, v, 4));
#ifdef AK820_QMK_SETTINGS
    assert(applied_magic == 7); i = magic_calls; assert(!set(0xfe, 21, v, 4) && magic_calls == i);
#endif
#ifdef AK820_COMPACT_AUTOSHIFT
    applied_as = 1; v[0] = 0; assert(!set(0xfe, 3, v, 1) && applied_as == 1);
#endif
    assert(!ak820_settings_reset(false)); assert(ak820_settings_tapping_flags() == 0 && ak820_settings_caps_word_language() == 0);
    v[0] = 55; v[1] = 0; assert(!set(0xfe, 2, v, 2)); memcpy(good, storage + AK820_SETTINGS_ADDR, 52);
    fail_write = true; v[0] = 56; i = clears; assert(set(0xfe, 2, v, 2) == -1 && clears == i+1 && ak820_settings_combo_term() == 55);
    fail_write = false; healthy = true; ak820_settings_init(); assert(ak820_settings_combo_term() == 55);
    for (i=0;i<52;++i) { memcpy(storage+AK820_SETTINGS_ADDR,good,52); storage[AK820_SETTINGS_ADDR+i] ^= 1; healthy=true; ak820_settings_init(); assert(!healthy && ak820_settings_combo_term()==40); }
    memcpy(storage+AK820_SETTINGS_ADDR,good,52); storage[AK820_SETTINGS_ADDR+24] = 16;
    { uint16_t crc = ak820_crc16(storage+AK820_SETTINGS_ADDR,50); storage[AK820_SETTINGS_ADDR+50]=crc; storage[AK820_SETTINGS_ADDR+51]=crc>>8; }
    healthy=true; ak820_settings_init(); assert(!healthy && faults);
    memset(storage + AK820_SETTINGS_ADDR, 0xff, AK820_SETTINGS_SIZE);
    healthy = true; ak820_settings_init();
    check_query_and_widths();
    check_save_and_reset();
    check_record_corruption();
    (void)applied_language; (void)applied_magic; (void)magic_calls; (void)applied_as;
    puts("AK820 settings host model PASS");
}
