#include "sdcc_dummy_macros.h"
/*
Copyright 2013 Jun Wako <wakojun@gmail.com>

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 2 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <http://www.gnu.org/licenses/>.
*/
#include "host.h"
#include "report.h"
#include "debug.h"
#include "action_util.h"
#include "action_layer.h"
#include "timer.h"
#include "keycode_config.h"
#include "qmk_settings.h"
#include <string.h>
#ifdef AK820_COMPACT_KEY_OVERRIDE
#    include "ak820_key_override.h"
#endif

extern keymap_config_t keymap_config;

#ifdef AK820_QMK_SETTINGS
/* A saved pair can select just one side. The existing session toggles
 * operate on both sides and take precedence until a changed Magic record. */
static uint8_t alt_gui_mask, ctrl_gui_mask;
#endif
static uint8_t real_mods = 0;
static uint8_t weak_mods = 0;
#ifdef AK820_MAC_PC
#    include "ak820_mac_pc.h"
#    if defined(__SDCC_mcs51)
__bit ak820_mac_mode;
#    else
bool ak820_mac_mode;
#    endif
#endif
#if defined(AK820_COMPACT_GUI_LOCK) || defined(AK820_COMPACT_CTRL_GUI_SWAP) || defined(AK820_MAC_PC)
#ifdef AK820_COMPACT_GUI_LOCK
/* Session-only output mask: keep every physical and generated owner intact.
 * Re-enabling GUI immediately exposes any GUI modifier still held. */
#    if defined(__SDCC_mcs51)
static __bit gui_disabled;
#    else
static bool gui_disabled;
#    endif
#endif
#    if defined(AK820_COMPACT_CTRL_GUI_SWAP)
#        if defined(__SDCC_mcs51)
static __bit ctrl_gui_swapped;
#        else
static bool ctrl_gui_swapped;
#        endif
#    endif
#    if defined(AK820_CLASSIC_INPUT) && defined(AK820_COMPACT_GUI_LOCK) && defined(AK820_MAC_PC) && defined(AK820_COMPACT_CTRL_GUI_SWAP)
#        define AK820_MAGIC_COMMANDS
void ak820_magic_configure(uint16_t flags);
/* Each QK_MAGIC command selects one byte of the session flags. The two
 * low bits encode clear, set or toggle. On paired toggles QMK derives
 * both sides from the previous left value. NKRO owns its own report switch. */
enum { MAGIC_OFF = 0, MAGIC_ON = 1, MAGIC_FLIP = 2, MAGIC_HIGH_BYTE = 4 };
#        ifdef __SDCC_mcs51
static const __code uint8_t magic_commands[][2] = {
#        else
static const uint8_t magic_commands[][2] = {
#        endif
    {1, MAGIC_ON}, {1, MAGIC_OFF}, {1, MAGIC_FLIP}, {2, MAGIC_OFF}, {2, MAGIC_ON},
    {4, MAGIC_ON}, {4, MAGIC_OFF}, {8, MAGIC_ON}, {8, MAGIC_OFF},
    {16, MAGIC_OFF}, {16, MAGIC_ON}, {16, MAGIC_FLIP}, {32, MAGIC_ON}, {32, MAGIC_OFF},
    {64, MAGIC_ON}, {64, MAGIC_OFF}, {64, MAGIC_FLIP},
    {0, 0}, {0, 0}, {0, 0},
    {12, MAGIC_ON}, {12, MAGIC_OFF}, {12, MAGIC_FLIP},
    {1, MAGIC_HIGH_BYTE | MAGIC_ON}, {1, MAGIC_HIGH_BYTE | MAGIC_OFF}, {2, MAGIC_HIGH_BYTE | MAGIC_ON}, {2, MAGIC_HIGH_BYTE | MAGIC_OFF},
    {3, MAGIC_HIGH_BYTE | MAGIC_ON}, {3, MAGIC_HIGH_BYTE | MAGIC_OFF}, {3, MAGIC_HIGH_BYTE | MAGIC_FLIP},
};
_Static_assert(QK_MAGIC_SWAP_CONTROL_CAPS_LOCK == 0x7000 && QK_MAGIC_TOGGLE_CTL_GUI == 0x701d &&
               QK_MAGIC_NKRO_ON == 0x7011 && sizeof(magic_commands) == 60, "Magic command table");
#    endif
bool ak820_gui_process(uint16_t code, bool pressed)
#    if defined(AK820_MAGIC_COMMANDS) && defined(__SDCC_mcs51)
    __naked
#    endif
{
#    if defined(AK820_MAGIC_COMMANDS) && defined(__SDCC_mcs51)
    code; pressed;
    __asm
        ; Ordinary keycodes leave without a single XRAM access.
        mov a,dph
        cjne a,#0x70,00001$
        mov a,dpl
        clr c
        subb a,#30
        jc 00002$
    00001$:
        mov dpl,#1
        ret
    00002$:
        mov a,dpl
        rl a
        mov dptr,#_magic_commands
        push acc
        movc a,@a+dptr
        mov b,a
        pop acc
        inc a
        movc a,@a+dptr
        push ar7
        mov r7,a
        mov a,b
        jnz 00003$
        pop ar7
        sjmp 00001$
    00003$:
        mov dptr,#_ak820_gui_process_PARM_2
        movx a,@dptr
        jz 00009$
        mov dptr,#_keymap_config
        mov a,r7
        jnb acc.2,00004$
        inc dptr
    00004$:
        jb acc.0,00006$
        jnb acc.1,00005$
        ; Isolate the left (lowest) bit of the selected mask.
        mov a,b
        cpl a
        inc a
        anl a,b
        mov r7,a
        movx a,@dptr
        anl a,r7
        jz 00006$
    00005$:
        mov a,b
        cpl a
        mov b,a
        movx a,@dptr
        anl a,b
        sjmp 00007$
    00006$:
        movx a,@dptr
        orl a,b
    00007$:
        movx @dptr,a
        mov dptr,#_keymap_config
        movx a,@dptr
        mov b,a
        inc dptr
        movx a,@dptr
        mov dph,a
        mov dpl,b
        lcall _ak820_magic_configure
        lcall _send_keyboard_report
    00009$:
        pop ar7
        mov dpl,#0
        ret
    __endasm;
#    elif defined(AK820_MAGIC_COMMANDS)
    if (code < 0x7000 || code > QK_MAGIC_TOGGLE_CTL_GUI) return true;
    const uint8_t *command = magic_commands[(uint8_t)code];
    if (!command[0]) return true;
    if (pressed) {
        uint16_t mask = (uint16_t)command[0] << (command[1] & MAGIC_HIGH_BYTE ? 8 : 0);
        uint16_t flags = keymap_config.raw;
        if ((command[1] & MAGIC_ON) || ((command[1] & MAGIC_FLIP) && !(flags & (mask & -mask)))) flags |= mask;
        else flags &= ~mask;
        ak820_magic_configure(flags);
        send_keyboard_report();
    }
    return false;
#    else
    if ((code >> 8) != 0x70) return true;
    uint8_t command = (uint8_t)code;
#    if defined(AK820_MAC_PC)
    _Static_assert(QK_MAGIC_SWAP_ALT_GUI == 0x7014 && QK_MAGIC_UNSWAP_ALT_GUI == 0x7015 && QK_MAGIC_TOGGLE_ALT_GUI == 0x7016, "Mac control range");
    if ((uint8_t)(command - (uint8_t)QK_MAGIC_SWAP_ALT_GUI) < 3) {
        if (!pressed) return false;
        ak820_mac_mode = command == (uint8_t)QK_MAGIC_TOGGLE_ALT_GUI ? !ak820_mac_mode : command == (uint8_t)QK_MAGIC_SWAP_ALT_GUI;
#        ifdef AK820_QMK_SETTINGS
        alt_gui_mask = ak820_mac_mode ? 0x44 : 0;
#        endif
        goto changed;
    }
#    endif
#    if defined(AK820_COMPACT_CTRL_GUI_SWAP)
    _Static_assert(QK_MAGIC_SWAP_CTL_GUI == 0x701b && QK_MAGIC_UNSWAP_CTL_GUI == 0x701c && QK_MAGIC_TOGGLE_CTL_GUI == 0x701d, "Ctrl/GUI control range");
    if ((uint8_t)(command - (uint8_t)QK_MAGIC_SWAP_CTL_GUI) < 3) {
        if (!pressed) return false;
        ctrl_gui_swapped = command == (uint8_t)QK_MAGIC_TOGGLE_CTL_GUI ? !ctrl_gui_swapped : command == (uint8_t)QK_MAGIC_SWAP_CTL_GUI;
#        ifdef AK820_QMK_SETTINGS
        ctrl_gui_mask = ctrl_gui_swapped ? 0x11 : 0;
#        endif
        goto changed;
    }
#    endif
#    if defined(AK820_COMPACT_GUI_LOCK)
    _Static_assert(QK_MAGIC_GUI_ON == 0x7009 && QK_MAGIC_GUI_OFF == 0x700a && QK_MAGIC_TOGGLE_GUI == 0x700b, "GUI lock control range");
    if ((uint8_t)(command - (uint8_t)QK_MAGIC_GUI_ON) >= 3) return true;
    if (!pressed) return false;
    gui_disabled = command == (uint8_t)QK_MAGIC_TOGGLE_GUI ? !gui_disabled : command == (uint8_t)QK_MAGIC_GUI_OFF;
#    else
    return true;
#    endif
#    if defined(AK820_MAC_PC) || defined(AK820_COMPACT_CTRL_GUI_SWAP)
changed:
#    endif
    send_keyboard_report();
    return false;
#    endif
}
#    ifdef AK820_COMPACT_GUI_LOCK
bool ak820_gui_lock_is_active(void) { return gui_disabled; }
#    endif
#endif
#ifdef AK820_QMK_SETTINGS
#    if defined(__SDCC_mcs51)
/* SDCC passes flags in DPTR. Build the two projection masks directly from
 * those bits; B is scratch. Preserve R7 across the call. */
void ak820_magic_configure(uint16_t flags) __naked {
    flags;
    __asm
        push ar7
        mov b,dpl
        mov r7,dph
        mov dptr,#_keymap_config
        mov a,b
        movx @dptr,a
        inc dptr
        mov a,r7
        movx @dptr,a
        mov a,b
        mov c,acc.3
        anl a,#4
        mov acc.6,c
        mov dptr,#_alt_gui_mask
        movx @dptr,a
        mov a,r7
        mov c,acc.1
        anl a,#1
        mov acc.4,c
        mov dptr,#_ctrl_gui_mask
        movx @dptr,a
    __endasm;
#        ifdef AK820_MAC_PC
    __asm
        mov a,b
        mov c,acc.2
        anl c,acc.3
        mov _ak820_mac_mode,c
    __endasm;
#        endif
#        ifdef AK820_COMPACT_CTRL_GUI_SWAP
    __asm
        mov a,r7
        mov c,acc.0
        anl c,acc.1
        mov _ctrl_gui_swapped,c
    __endasm;
#        endif
#        ifdef AK820_COMPACT_GUI_LOCK
    __asm
        mov a,b
        mov c,acc.4
        mov _gui_disabled,c
    __endasm;
#        endif
    __asm
        pop ar7
        ret
    __endasm;
}
#    else
void ak820_magic_configure(uint16_t flags) {
    keymap_config.raw = flags;
    alt_gui_mask = (flags & 4 ? 4 : 0) | (flags & 8 ? 0x40 : 0);
    ctrl_gui_mask = (flags & 256 ? 1 : 0) | (flags & 512 ? 0x10 : 0);
#    ifdef AK820_MAC_PC
    ak820_mac_mode = alt_gui_mask == 0x44;
#    endif
#    ifdef AK820_COMPACT_CTRL_GUI_SWAP
    ctrl_gui_swapped = ctrl_gui_mask == 0x11;
#    endif
#    ifdef AK820_COMPACT_GUI_LOCK
    gui_disabled = (flags & 16) != 0;
#    endif
}
#    endif
#endif
#ifdef AK820_COMPACT_TAPPING
/* Raw temporary modifiers (Caps Word, macros) and held action owners are
 * separate. Clearing temporary weak state cannot release an encoded action. */
static uint8_t owned_mod_refs[8], owned_weak_refs[8];
static uint8_t owned_mods, owned_weak_mods;
static uint8_t macro_mods[2];
ak820_flag_t ak820_macro_primitive, ak820_macro_cancelled;
uint8_t ak820_macro_held[AK820_LAYER_BIT / 8 + 1];
#ifdef __SDCC_mcs51
/* Low byte selects one owner bit, bit 8 requests a press. Return in carry
 * only when a macro changed the bit or a physical owner bypassed the map.
 * SDCC can keep a caller's key in R7 across this local naked function.
 * Leave R0..R7 intact. Only the mask occupies a temporary stack byte. */
ak820_owner_result_t ak820_macro_change(uint16_t request) __naked {
    request;
    __asm
        jnb _ak820_macro_primitive,00003$
        mov a,dpl
        anl a,#7
        inc a
        mov b,a
        mov a,#0x80
00001$:
        rl a
        djnz b,00001$
        push acc
        mov b,dph
        mov a,dpl
        rr a
        rr a
        rr a
        anl a,#0x1f
        add a,#<(_ak820_macro_held)
        mov dpl,a
        clr a
        addc a,#>(_ak820_macro_held)
        mov dph,a
        movx a,@dptr
        jnb b.0,00002$
        cpl a
00002$:
        pop b
        anl a,b
        jz 00004$
        movx a,@dptr
        xrl a,b
        movx @dptr,a
00003$:
        setb c
        ret
00004$:
        clr c
        ret
    __endasm;
}
#else
ak820_owner_result_t ak820_macro_change(uint16_t request) {
    if (!ak820_macro_primitive) return true;
    uint8_t index = request;
    uint8_t mask = 1u << (index & 7);
    uint8_t *target = ak820_macro_held + (index >> 3);
    uint8_t old = *target;
    uint8_t delta = mask & (request & AK820_MACRO_ADD ? ~old : old);
    *target = old ^ delta;
    return delta != 0;
}
#endif
/* Low byte is the modifier mask. In the high byte bit 0 adds an owner
 * and bit 1 selects weak modifiers. A macro can own each bit only once. */
#ifdef __SDCC_mcs51
static void change_owned(uint16_t request) __naked {
    request;
    /* DPL = mask, DPH = mode. Leaf, caller-saved A/B/DPTR/R5..R7.
     * Each counter is loaded once. R6 walks the bits, R5 collects the result. */
    __asm
        mov r7,dpl
        mov b,dph
        jnb _ak820_macro_primitive,00003$
        mov dptr,#_macro_mods
        jnb b.1,00001$
        inc dptr
00001$:
        movx a,@dptr
        mov r5,a
        jnb b.0,00002$
        cpl a
00002$:
        anl a,r7
        mov r7,a
        xrl a,r5
        movx @dptr,a
00003$:
        mov dptr,#_owned_mod_refs
        jnb b.1,00004$
        mov dptr,#_owned_weak_refs
00004$:
        mov r5,#0
        mov r6,#1
00005$:
        mov a,r7
        anl a,r6
        jz 00008$
        movx a,@dptr
        jb b.0,00006$
        jz 00010$
        dec a
        sjmp 00007$
00006$:
        inc a
00007$:
        movx @dptr,a
        sjmp 00009$
00008$:
        movx a,@dptr
00009$:
        jz 00010$
        mov a,r5
        orl a,r6
        mov r5,a
00010$:
        inc dptr
        mov a,r6
        add a,r6
        mov r6,a
        jnz 00005$
        mov dptr,#_owned_mods
        jnb b.1,00011$
        mov dptr,#_owned_weak_mods
00011$:
        mov a,r5
        movx @dptr,a
        ret
    __endasm;
}
#else
static void change_owned(uint16_t request) {
    uint8_t mods = request, mode = request >> 8;
    uint8_t AK820_STATE_MEM *refs = (mode & 2) ? owned_weak_refs : owned_mod_refs;
    if (ak820_macro_primitive) {
        uint8_t old = macro_mods[mode >> 1];
        macro_mods[mode >> 1] = (mode & 1) ? old | mods : old & ~mods;
        mods &= (mode & 1) ? ~old : old;
    }
    uint8_t result = 0, bit = 1;
    do {
        uint8_t count = *refs;
        if (mods & bit) {
            if (mode & 1) ++count;
            else if (count) --count;
            *refs = count;
        }
        if (count) result |= bit;
        ++refs;
        bit <<= 1;
    } while (bit);
    if (mode & 2) owned_weak_mods = result;
    else owned_mods = result;
}
#endif
void add_owned_mods(uint8_t mods) { change_owned(0x100u | mods); }
void del_owned_mods(uint8_t mods) { change_owned(mods); }
void add_owned_weak_mods(uint8_t mods) { change_owned(0x300u | mods); }
void del_owned_weak_mods(uint8_t mods) { change_owned(0x200u | mods); }
void clear_owned_mods(void) {
    for (uint8_t i = 0; i < 8; ++i) owned_mod_refs[i] = owned_weak_refs[i] = 0;
    owned_mods = owned_weak_mods = macro_mods[0] = macro_mods[1] = 0;
    ak820_macro_cancelled = true;
}
/* Keyboard usages need ownership even when a 6KRO packet has no free slot.
 * The usage-domain bound also covers synthetic Repeat and immediate taps. */
static uint8_t key_refs[KC_EXSEL + 1];
static uint8_t distinct_keys;
#if defined(AK820_COMPACT_DYNAMIC_MACRO) && defined(AK820_QMK_SETTINGS)
/* Never inject a digit into a chord or borrow a held digit. Include
 * rollover-hidden owners and modifier-only override projections. */
bool ak820_print_blocked(void) {
#    ifdef AK820_COMPACT_KEY_OVERRIDE
    if (ak820_override_source != 255) return true;
#    endif
    return (distinct_keys | real_mods | weak_mods | owned_mods | owned_weak_mods) != 0;
}
#endif
_Static_assert(KC_EXSEL < AK820_EXTRA_BIT, "Macro key bit range");
void clear_owned_keys(void) {
    for (uint8_t i = 0; i <= KC_EXSEL; ++i) key_refs[i] = 0;
    distinct_keys = 0;
    for (uint8_t i = 0; i < AK820_EXTRA_BIT / 8; ++i) ak820_macro_held[i] = 0;
}
ak820_owner_result_t add_owned_key(uint8_t code) {
    if (!ak820_macro_change(AK820_MACRO_ADD + code)) return false;
    if (key_refs[code]++) return false;
    ++distinct_keys;
#ifdef NKRO_ENABLE
    if (keyboard_protocol && keymap_config.nkro) { add_key(code); return true; }
#endif
    if (distinct_keys > KEYBOARD_REPORT_KEYS) {
        for (uint8_t i = 0; i < KEYBOARD_REPORT_KEYS; ++i) keyboard_report->keys[i] = 1; /* HID ErrorRollOver */
    } else add_key(code);
    return true;
}
ak820_owner_result_t del_owned_key(uint8_t code) {
    if (!ak820_macro_change(code)) return false;
    if (!key_refs[code] || --key_refs[code]) return false;
    --distinct_keys;
#ifdef NKRO_ENABLE
    if (keyboard_protocol && keymap_config.nkro) { del_key(code); return true; }
#endif
    if (distinct_keys > KEYBOARD_REPORT_KEYS) return true;
    if (distinct_keys == KEYBOARD_REPORT_KEYS) {
        clear_keys();
        /* Leaving rollover: every surviving owner is now representable. */
        for (uint8_t key = KC_A; key <= KC_EXSEL; ++key) if (key_refs[key]) add_key(key);
    } else del_key(code);
    return true;
}

/* Each namespace is a bounded activation-order list. A second owner of the
 * same usage keeps its original priority; removing the winner restores the
 * most recently activated remaining usage, never a later deferred tap. */
#define USAGE_COUNT (KC_LAUNCHPAD - KC_SYSTEM_POWER + 1)
#define SYSTEM_COUNT (KC_SYSTEM_WAKE - KC_SYSTEM_POWER + 1)
/* Zero terminates the list. Slots 0 and 1 hold the two heads; real
 * nodes are indexed from 2 so a removal always updates one link. */
static uint8_t usage_refs[USAGE_COUNT], usage_next[USAGE_COUNT + 2];
_Static_assert(AK820_EXTRA_BIT + USAGE_COUNT <= AK820_LAYER_BIT, "Macro usage bit range");
_Static_assert(USAGE_COUNT == 30 && SYSTEM_COUNT == 3, "owned extra usage domain");
_Static_assert(SYSTEM_SLEEP == SYSTEM_POWER_DOWN + 1 && SYSTEM_WAKE_UP == SYSTEM_POWER_DOWN + 2, "system usage order");
void clear_owned_usages(void) {
    for (uint8_t i = 0; i < USAGE_COUNT; ++i) usage_refs[i] = 0;
    usage_next[0] = usage_next[1] = 0;
    for (uint8_t i = AK820_EXTRA_BIT / 8; i < AK820_LAYER_BIT / 8; ++i) ak820_macro_held[i] = 0;
}
void owned_usage_key(uint8_t code, bool pressed) {
    uint8_t which = code >= KC_AUDIO_MUTE;
    uint8_t index = code - KC_SYSTEM_POWER;
    uint8_t node = index + 2;
    uint8_t owner_bit = AK820_EXTRA_BIT + index;
    if (!ak820_macro_change((pressed ? AK820_MACRO_ADD : 0) | owner_bit)) return;
    if (pressed) {
        if (usage_refs[index]++) return;
        usage_next[node] = usage_next[which];
        usage_next[which] = node;
    } else {
        if (!usage_refs[index] || --usage_refs[index]) return;
        uint8_t previous = which;
        while (usage_next[previous] != node) previous = usage_next[previous];
        usage_next[previous] = usage_next[node];
        if (previous != which) return;
    }
    /* Node zero is empty; system nodes 2..4 map to the consecutive usages. */
    node = usage_next[which];
    if (which) host_consumer_send(KEYCODE2CONSUMER(node + (KC_SYSTEM_POWER - 2)));
    else host_system_send(node ? (SYSTEM_POWER_DOWN - 2) + node : 0);
}

#endif

#ifdef KEY_OVERRIDE_ENABLE
static uint8_t weak_override_mods = 0;
static uint8_t suppressed_mods    = 0;
#endif

// TODO: pointer variable is not needed
// report_keyboard_t keyboard_report = {};
//report_keyboard_t *keyboard_report = &(report_keyboard_t){};
report_keyboard_t actual_keyboard_report = {.raw={0,0,0,0,0,0,0,0}};
// = {} raise error. ={.raw={}} and ={.raw={0}} compiles but sdcc just refuses to initialize them as 0. damm you sdcc.
#ifndef AK820_BOARD
report_keyboard_t *keyboard_report = &actual_keyboard_report;
#endif

extern inline void add_key(uint8_t key);
extern inline void del_key(uint8_t key);
extern inline void clear_keys(void);

#ifndef NO_ACTION_ONESHOT
static uint8_t oneshot_mods        = 0;
static uint8_t oneshot_locked_mods = 0;
uint8_t        get_oneshot_locked_mods(void) {
    return oneshot_locked_mods;
}
void add_oneshot_locked_mods(uint8_t mods) {
    if ((oneshot_locked_mods & mods) != mods) {
        oneshot_locked_mods |= mods;
        oneshot_locked_mods_changed_kb(oneshot_locked_mods);
    }
}
void set_oneshot_locked_mods(uint8_t mods) {
    if (mods != oneshot_locked_mods) {
        oneshot_locked_mods = mods;
        oneshot_locked_mods_changed_kb(oneshot_locked_mods);
    }
}
void clear_oneshot_locked_mods(void) {
    if (oneshot_locked_mods) {
        oneshot_locked_mods = 0;
        oneshot_locked_mods_changed_kb(oneshot_locked_mods);
    }
}
void del_oneshot_locked_mods(uint8_t mods) {
    if (oneshot_locked_mods & mods) {
        oneshot_locked_mods &= ~mods;
        oneshot_locked_mods_changed_kb(oneshot_locked_mods);
    }
}
static uint16_t oneshot_time = 0;
bool            has_oneshot_mods_timed_out(void) {
    return QS_oneshot_timeout > 0 && TIMER_DIFF_16(timer_read(), oneshot_time) >= QS_oneshot_timeout;
}
#endif

/* oneshot layer */
#ifndef NO_ACTION_ONESHOT
/** \brief oneshot_layer_data bits
 * LLLL LSSS
 * where:
 *   L => are layer bits
 *   S => oneshot state bits
 */
static uint8_t oneshot_layer_data = 0;

inline uint8_t get_oneshot_layer(void) {
    return oneshot_layer_data >> 3;
}
inline uint8_t get_oneshot_layer_state(void) {
    return oneshot_layer_data & 0b111;
}

#    ifdef SWAP_HANDS_ENABLE
enum {
    SHO_OFF,
    SHO_ACTIVE,  // Swap hands button was pressed, and we didn't send any swapped keys yet
    SHO_PRESSED, // Swap hands button is currently pressed
    SHO_USED,    // Swap hands button is still pressed, and we already sent swapped keys
} swap_hands_oneshot = SHO_OFF;
#    endif

static uint16_t oneshot_layer_time = 0;
inline bool     has_oneshot_layer_timed_out(void) {
    return TIMER_DIFF_16(timer_read(), oneshot_layer_time) >= QS_oneshot_timeout && !(get_oneshot_layer_state() & ONESHOT_TOGGLED);
}
#        ifdef SWAP_HANDS_ENABLE
static uint16_t oneshot_swaphands_time = 0;
inline bool     has_oneshot_swaphands_timed_out(void) {
    return TIMER_DIFF_16(timer_read(), oneshot_swaphands_time) >= QS_oneshot_timeout && (swap_hands_oneshot == SHO_ACTIVE);
}
#        endif

#    ifdef SWAP_HANDS_ENABLE

void set_oneshot_swaphands(void) {
    swap_hands_oneshot = SHO_PRESSED;
    swap_hands         = true;
    oneshot_swaphands_time = timer_read();
    if (oneshot_layer_time != 0) {
        oneshot_layer_time = oneshot_swaphands_time;
    }
}

void release_oneshot_swaphands(void) {
    if (swap_hands_oneshot == SHO_PRESSED) {
        swap_hands_oneshot = SHO_ACTIVE;
    }
    if (swap_hands_oneshot == SHO_USED) {
        clear_oneshot_swaphands();
    }
}

void use_oneshot_swaphands(void) {
    if (swap_hands_oneshot == SHO_PRESSED) {
        swap_hands_oneshot = SHO_USED;
    }
    if (swap_hands_oneshot == SHO_ACTIVE) {
        clear_oneshot_swaphands();
    }
}

void clear_oneshot_swaphands(void) {
    swap_hands_oneshot = SHO_OFF;
    swap_hands         = false;
    oneshot_swaphands_time = 0;
}

#    endif

/** \brief Set oneshot layer
 *
 * FIXME: needs doc
 */
void set_oneshot_layer(uint8_t layer, uint8_t state) {
    if (keymap_config.oneshot_enable) {
        oneshot_layer_data = layer << 3 | state;
        layer_on(layer);
        oneshot_layer_time = timer_read();
        oneshot_layer_changed_kb(get_oneshot_layer());
    } else {
        layer_on(layer);
    }
}
/** \brief Reset oneshot layer
 *
 * FIXME: needs doc
 */
void reset_oneshot_layer(void) {
    oneshot_layer_data = 0;
    oneshot_layer_time = 0;
    oneshot_layer_changed_kb(get_oneshot_layer());
}
/** \brief Clear oneshot layer
 *
 * FIXME: needs doc
 */
void clear_oneshot_layer_state(oneshot_fullfillment_t state) {
    uint8_t start_state = oneshot_layer_data;
    oneshot_layer_data &= ~state;
    if ((!get_oneshot_layer_state() && start_state != oneshot_layer_data) && keymap_config.oneshot_enable) {
        layer_off(get_oneshot_layer());
        reset_oneshot_layer();
    }
}
/** \brief Is oneshot layer active
 *
 * FIXME: needs doc
 */
bool is_oneshot_layer_active(void) {
    return get_oneshot_layer_state();
}

/** \brief set oneshot
 *
 * FIXME: needs doc
 */
void oneshot_set(bool active) {
    if (keymap_config.oneshot_enable != active) {
        keymap_config.oneshot_enable = active;
        eeconfig_update_keymap(keymap_config.raw);
        clear_oneshot_layer_state(ONESHOT_OTHER_KEY_PRESSED);
        dprintf("Oneshot: active: %d\n", active);
    }
}

/** \brief toggle oneshot
 *
 * FIXME: needs doc
 */
void oneshot_toggle(void) {
    oneshot_set(!keymap_config.oneshot_enable);
}

/** \brief enable oneshot
 *
 * FIXME: needs doc
 */
void oneshot_enable(void) {
    oneshot_set(true);
}

/** \brief disable oneshot
 *
 * FIXME: needs doc
 */
void oneshot_disable(void) {
    oneshot_set(false);
}

bool is_oneshot_enabled(void) {
    return keymap_config.oneshot_enable;
}

#endif

/** \brief Send keyboard report
 *
 * FIXME: needs doc
 */
void send_keyboard_report(void) {
    keyboard_report->mods = real_mods;
    keyboard_report->mods |= weak_mods;
#ifdef AK820_COMPACT_TAPPING
    keyboard_report->mods |= owned_mods | owned_weak_mods;
#endif

#ifndef NO_ACTION_ONESHOT
    if (oneshot_mods) {
        if (QS_oneshot_timeout > 0 && has_oneshot_mods_timed_out()) {
            dprintf("Oneshot: timeout\n");
            clear_oneshot_mods();
        }
        keyboard_report->mods |= oneshot_mods;
        if (has_anykey(keyboard_report)) {
            clear_oneshot_mods();
        }
    }

#endif

#ifdef KEY_OVERRIDE_ENABLE
    // These need to be last to be able to properly control key overrides
    keyboard_report->mods &= ~suppressed_mods;
    keyboard_report->mods |= weak_override_mods;
#endif

#ifdef AK820_COMPACT_KEY_OVERRIDE
#    ifdef __SDCC_mcs51
    /* The trigger press samples modifiers before capture. Without a
     * captured position no modifier edge can activate a replacement. */
    if (ak820_override_source != 255)
#    endif
    {
        ak820_key_override_sync(keyboard_report->mods, get_highest_layer(layer_state | default_layer_state));
        keyboard_report->mods = ak820_key_override_mods(keyboard_report->mods);
    }
#endif
#ifdef AK820_QMK_SETTINGS
    /* Swap only the selected bit pairs in the final report. */
    uint8_t mods = keyboard_report->mods;
    if (mods) {
        uint8_t diff = (mods ^ (mods >> 1)) & alt_gui_mask;
        mods ^= diff | (diff << 1);
        diff = (mods ^ (mods >> 3)) & ctrl_gui_mask;
        keyboard_report->mods = mods ^ (diff | (diff << 3));
    }
#    ifndef AK820_COMPACT_GUI_LOCK
    if (keymap_config.no_gui) keyboard_report->mods &= ~0x88;
#    endif
#else
#ifdef AK820_MAC_PC
    /* Transform only the final aggregate; every owner keeps physical bits. */
    if (ak820_mac_mode) {
        uint8_t mods = keyboard_report->mods;
        keyboard_report->mods = (mods & 0x33) | ((mods & 0x44) << 1) | ((mods & 0x88) >> 1);
    }
#endif
#ifdef AK820_COMPACT_CTRL_GUI_SWAP
    if (ctrl_gui_swapped) {
        uint8_t mods = keyboard_report->mods;
        keyboard_report->mods = (mods & 0x66) | ((mods & 0x11) << 3) | ((mods & 0x88) >> 3);
    }
#endif
#endif
#ifdef AK820_COMPACT_GUI_LOCK
    if (gui_disabled) keyboard_report->mods &= ~(MOD_BIT(KC_LGUI) | MOD_BIT(KC_RGUI));
#endif

#if defined(AK820_BOARD) && defined(__SDCC_mcs51)
    /* Only foreground code can enable NKRO, after clearing the previous
     * report. Use the full union whenever enabled, even in boot protocol.
     * A USB interrupt can change the protocol mid-copy. */
    uint8_t report_bytes = sizeof(report_keyboard_t);
#    ifdef NKRO_ENABLE
    if (!keymap_config.nkro) report_bytes = KEYBOARD_REPORT_SIZE;
#    endif
#endif
#ifdef AK820_COMPACT_KEY_OVERRIDE
    /* Projection owns no shared references. Macros/other physical keys may
     * hold the same usage; releasing the override cannot remove them. */
    static report_keyboard_t projected;
#    ifdef __SDCC_mcs51
    ak820_copy_bytes(&projected, keyboard_report, report_bytes);
#    else
    projected = *keyboard_report;
#    endif
    uint8_t overlay_key = ak820_key_override_key();
    if (overlay_key) {
#    ifdef NKRO_ENABLE
        if (keyboard_protocol && keymap_config.nkro) {
            projected.nkro.bits[overlay_key >> 3] |= 1u << (overlay_key & 7);
        } else
#    endif
        {
            uint8_t empty = 255;
            for (uint8_t i = 0; i < KEYBOARD_REPORT_KEYS; ++i) {
                if (projected.keys[i] == overlay_key) goto projected_ready;
                if (!projected.keys[i]) empty = i;
            }
            if (empty != 255) projected.keys[empty] = overlay_key;
            else for (uint8_t i = 0; i < KEYBOARD_REPORT_KEYS; ++i) projected.keys[i] = 1;
        }
    }
projected_ready: ;
#    define AK820_REPORT_OUT (&projected)
#else
#    define AK820_REPORT_OUT keyboard_report
#endif
#ifdef PROTOCOL_VUSB
    host_keyboard_send(AK820_REPORT_OUT);
#else
    static report_keyboard_t last_report;

    /* Only send the report if there are changes to propagate to the host. */
#ifdef AK820_BOARD
    _Static_assert(sizeof(report_keyboard_t) <= UINT8_MAX, "Report byte index range");
#    if defined(__SDCC_mcs51)
    if (ak820_copy_bytes(&last_report, AK820_REPORT_OUT, report_bytes)) host_keyboard_send(AK820_REPORT_OUT);
#    else
    bool changed = false;
    uint8_t *dest = (uint8_t *)&last_report;
    const uint8_t *src = (const uint8_t *)AK820_REPORT_OUT;
    for (uint8_t i = 0; i < sizeof(report_keyboard_t); ++i) {
        if (dest[i] != src[i]) {
            dest[i] = src[i];
            changed = true;
        }
    }
    if (changed) host_keyboard_send(AK820_REPORT_OUT);
#    endif
#else
    if (memcmp(AK820_REPORT_OUT, &last_report, sizeof(report_keyboard_t)) != 0) {
        memcpy(&last_report, AK820_REPORT_OUT, sizeof(report_keyboard_t));
        host_keyboard_send(AK820_REPORT_OUT);
    }
#endif
#endif
#undef AK820_REPORT_OUT
}

/** \brief Get mods
 *
 * FIXME: needs doc
 */
uint8_t get_mods(void) {
    return real_mods
#ifdef AK820_COMPACT_TAPPING
        | owned_mods
#endif
        ;
}
/** \brief add mods
 *
 * FIXME: needs doc
 */
void add_mods(uint8_t mods) {
    real_mods |= mods;
}
/** \brief del mods
 *
 * FIXME: needs doc
 */
void del_mods(uint8_t mods) {
    real_mods &= ~mods;
}
/** \brief set mods
 *
 * FIXME: needs doc
 */
void set_mods(uint8_t mods) {
    real_mods = mods;
}
/** \brief clear mods
 *
 * FIXME: needs doc
 */
void clear_mods(void) {
    real_mods = 0;
}

/** \brief get weak mods
 *
 * FIXME: needs doc
 */
uint8_t get_weak_mods(void) {
    return weak_mods
#ifdef AK820_COMPACT_TAPPING
        | owned_weak_mods
#endif
        ;
}
/** \brief add weak mods
 *
 * FIXME: needs doc
 */
void add_weak_mods(uint8_t mods) {
    weak_mods |= mods;
}
/** \brief del weak mods
 *
 * FIXME: needs doc
 */
void del_weak_mods(uint8_t mods) {
    weak_mods &= ~mods;
}
/** \brief set weak mods
 *
 * FIXME: needs doc
 */
void set_weak_mods(uint8_t mods) {
    weak_mods = mods;
}
/** \brief clear weak mods
 *
 * FIXME: needs doc
 */
void clear_weak_mods(void) {
    weak_mods = 0;
}

#ifdef KEY_OVERRIDE_ENABLE
/** \brief set weak mods used by key overrides. DO not call this manually
 */
void set_weak_override_mods(uint8_t mods) {
    weak_override_mods = mods;
}
/** \brief clear weak mods used by key overrides. DO not call this manually
 */
void clear_weak_override_mods(void) {
    weak_override_mods = 0;
}

/** \brief set suppressed mods used by key overrides. DO not call this manually
 */
void set_suppressed_override_mods(uint8_t mods) {
    suppressed_mods = mods;
}
/** \brief clear suppressed mods used by key overrides. DO not call this manually
 */
void clear_suppressed_override_mods(void) {
    suppressed_mods = 0;
}
#endif

#ifndef NO_ACTION_ONESHOT
/** \brief get oneshot mods
 *
 * FIXME: needs doc
 */
uint8_t get_oneshot_mods(void) {
    return oneshot_mods;
}

void add_oneshot_mods(uint8_t mods) {
    if ((oneshot_mods & mods) != mods) {
        oneshot_time = timer_read();
        oneshot_mods |= mods;
        oneshot_mods_changed_kb(mods);
    }
}

void del_oneshot_mods(uint8_t mods) {
    if (oneshot_mods & mods) {
        oneshot_mods &= ~mods;
        oneshot_time = oneshot_mods ? timer_read() : 0;
        oneshot_mods_changed_kb(oneshot_mods);
    }
}

/** \brief set oneshot mods
 *
 * FIXME: needs doc
 */
void set_oneshot_mods(uint8_t mods) {
    if (keymap_config.oneshot_enable) {
        if (oneshot_mods != mods) {
            oneshot_time = timer_read();
            oneshot_mods = mods;
            oneshot_mods_changed_kb(mods);
        }
    }
}

/** \brief clear oneshot mods
 *
 * FIXME: needs doc
 */
void clear_oneshot_mods(void) {
    if (oneshot_mods) {
        oneshot_mods = 0;
        oneshot_time = 0;
        oneshot_mods_changed_kb(oneshot_mods);
    }
}
#endif

/** \brief Called when the one shot modifiers have been changed.
 *
 * \param mods Contains the active modifiers active after the change.
 */
__attribute__((weak)) void oneshot_locked_mods_changed_user(uint8_t mods) {}

/** \brief Called when the locked one shot modifiers have been changed.
 *
 * \param mods Contains the active modifiers active after the change.
 */
__attribute__((weak)) void oneshot_locked_mods_changed_kb(uint8_t mods) {
    oneshot_locked_mods_changed_user(mods);
}

/** \brief Called when the one shot modifiers have been changed.
 *
 * \param mods Contains the active modifiers active after the change.
 */
__attribute__((weak)) void oneshot_mods_changed_user(uint8_t mods) {}

/** \brief Called when the one shot modifiers have been changed.
 *
 * \param mods Contains the active modifiers active after the change.
 */
__attribute__((weak)) void oneshot_mods_changed_kb(uint8_t mods) {
    oneshot_mods_changed_user(mods);
}

/** \brief Called when the one shot layers have been changed.
 *
 * \param layer Contains the layer that is toggled on, or zero when toggled off.
 */
__attribute__((weak)) void oneshot_layer_changed_user(uint8_t layer) {}

/** \brief Called when the one shot layers have been changed.
 *
 * \param layer Contains the layer that is toggled on, or zero when toggled off.
 */
__attribute__((weak)) void oneshot_layer_changed_kb(uint8_t layer) {
    oneshot_layer_changed_user(layer);
}

/** \brief inspect keyboard state
 *
 * FIXME: needs doc
 */
uint8_t has_anymod(void) {
    return bitpop(get_mods());
}

#ifdef DUMMY_MOD_NEUTRALIZER_KEYCODE
/** \brief Send a dummy keycode in between the register and unregister event of a modifier key, to neutralize the "flashing modifiers" phenomenon.
 *
 * \param active_mods 8-bit packed bit-array describing the currently active modifiers (in the format GASCGASC).
 *
 * Certain QMK features like  key overrides or retro tap must unregister a previously
 * registered modifier before sending another keycode but this can trigger undesired
 * keyboard shortcuts if the clean tap of a single modifier key is bound to an action
 * on the host OS, as is for example the case for the left GUI key on Windows, which
 * opens the Start Menu when tapped.
 */
void neutralize_flashing_modifiers(uint8_t active_mods) {
    // In most scenarios, the flashing modifiers phenomenon is a problem
    // only for a subset of modifier masks.
    const static uint8_t mods_to_neutralize[] = MODS_TO_NEUTRALIZE;
    const static uint8_t n_mods               = ARRAY_SIZE(mods_to_neutralize);
    for (uint8_t i = 0; i < n_mods; ++i) {
        if (active_mods == mods_to_neutralize[i]) {
            tap_code(DUMMY_MOD_NEUTRALIZER_KEYCODE);
            break;
        }
    }
}
#endif
