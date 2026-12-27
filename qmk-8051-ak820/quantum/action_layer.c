#include "sdcc_dummy_macros.h"
#include <limits.h>
#include <stdint.h>

#include "keyboard.h"
#include "action.h"
#include "encoder.h"
#include "util.h"
#include "action_layer.h"
#ifdef AK820_QMK_SETTINGS
#    include "keycode_config.h"
/* Cache the transformed press. Modifier pairs are applied once at output. */
#    ifdef __SDCC_mcs51
_Static_assert(KC_ESCAPE == 0x29 && KC_GRAVE == 0x35 && KC_BACKSPACE == 0x2a && KC_BACKSLASH == 0x31 &&
               KC_CAPS_LOCK == 0x39 && KC_LOCKING_CAPS_LOCK == 0x82 && KC_LEFT_CTRL == 0xe0,
               "Magic keyboard usages");
/* No XDATA spill for the incoming key. Keep the modifier or dual-role
 * prefix intact. The four remaps use only the low byte of Magic. */
static uint16_t ak820_magic_key(uint16_t code) __naked {
    code;
    __asm
        mov a,dph
        cjne a,#0x50,00001$
    00001$:
        jnc 00009$
        push dpl
        push dph
        mov dptr,#_keymap_config
        movx a,@dptr
        pop dph
        pop dpl
        anl a,#0x63
        jz 00009$
        mov b,a
        anl a,#3
        jz 00005$
        mov a,dpl
        cjne a,#0x39,00002$
        sjmp 00003$
    00002$:
        cjne a,#0x82,00004$
    00003$:
        mov dpl,#0xe0
        ret
    00004$:
        jnb b.0,00005$
        cjne a,#0xe0,00005$
        mov dpl,#0x39
        ret
    00005$:
        mov a,dpl
        jnb b.5,00007$
        cjne a,#0x35,00006$
        mov dpl,#0x29
        ret
    00006$:
        cjne a,#0x29,00007$
        mov dpl,#0x35
        ret
    00007$:
        jnb b.6,00009$
        cjne a,#0x31,00008$
        mov dpl,#0x2a
        ret
    00008$:
        cjne a,#0x2a,00009$
        mov dpl,#0x31
    00009$:
        ret
    __endasm;
}
#    else
static uint16_t ak820_magic_key(uint16_t code) {
    if (code >= QK_LAYER_MOD) return code;
    uint8_t key = code;
    uint8_t flags = keymap_config.raw;
    if ((flags & 3) && (key == KC_CAPS_LOCK || key == KC_LOCKING_CAPS_LOCK)) key = KC_LEFT_CTRL;
    else if ((flags & 1) && key == KC_LEFT_CTRL) key = KC_CAPS_LOCK;
    else if ((flags & 32) && (key == KC_GRAVE || key == KC_ESCAPE)) key ^= KC_GRAVE ^ KC_ESCAPE;
    else if ((flags & 64) && (key == KC_BACKSLASH || key == KC_BACKSPACE)) key ^= KC_BACKSLASH ^ KC_BACKSPACE;
    return (code & 0xff00) | key;
}
#    endif
#endif
#include "keymap_common.h"
#ifdef AK820_COMPACT_TAPPING
#    include "ak820_tapping.h"
#    include "tri_layer.h"
#    include "action_util.h"
#endif

#ifdef VIAL_ENABLE
#include "vial.h"
#endif

/** \brief Default Layer State
 */
layer_state_t default_layer_state = 0;
#ifdef AK820_COMPACT_TAPPING
void ak820_layer_refresh(void);
#endif

/** \brief Default Layer State Set At user Level
 *
 * Run user code on default layer state change
 */
__attribute__((weak)) layer_state_t default_layer_state_set_user(layer_state_t state) {
    return state;
}

/** \brief Default Layer State Set At Keyboard Level
 *
 *  Run keyboard code on default layer state change
 */
__attribute__((weak)) layer_state_t default_layer_state_set_kb(layer_state_t state) {
    return default_layer_state_set_user(state);
}

/** \brief Default Layer State Set
 *
 * Static function to set the default layer state, prints debug info and clears keys
 */
static void default_layer_state_set(layer_state_t state) {
    state = default_layer_state_set_kb(state);
    ac_dprintf("default_layer_state: ");
    default_layer_debug();
    ac_dprintf(" to ");
    default_layer_state = state;
#ifdef AK820_COMPACT_TAPPING
    ak820_layer_refresh();
#endif
    default_layer_debug();
    ac_dprintf("\n");
#if defined(STRICT_LAYER_RELEASE)
    clear_keyboard_but_mods(); // To avoid stuck keys
#elif defined(SEMI_STRICT_LAYER_RELEASE)
    clear_keyboard_but_mods_and_keys(); // Don't reset held keys
#endif
}

/** \brief Default Layer Print
 *
 * Print out the hex value of the 32-bit default layer state, as well as the value of the highest bit.
 */
#if !defined(AK820_BOARD) || !defined(NO_DEBUG)
void default_layer_debug(void) {
    ac_dprintf("%08hX(%u)", default_layer_state, get_highest_layer(default_layer_state));
}
#endif

/** \brief Default Layer Set
 *
 * Sets the default layer state.
 */
void default_layer_set(layer_state_t state) {
    default_layer_state_set(state);
}

#ifndef NO_ACTION_LAYER
/** \brief Default Layer Or
 *
 * Turns on the default layer based on matching bits between specified layer and existing layer state
 */
void default_layer_or(layer_state_t state) {
    default_layer_state_set(default_layer_state | state);
}
/** \brief Default Layer And
 *
 * Turns on default layer based on matching enabled bits between specified layer and existing layer state
 */
void default_layer_and(layer_state_t state) {
    default_layer_state_set(default_layer_state & state);
}
/** \brief Default Layer Xor
 *
 * Turns on default layer based on non-matching bits between specified layer and existing layer state
 */
void default_layer_xor(layer_state_t state) {
    default_layer_state_set(default_layer_state ^ state);
}
#endif

#ifndef NO_ACTION_LAYER
/** \brief Keymap Layer State
 */
layer_state_t layer_state = 0;
#ifdef AK820_COMPACT_TAPPING
static layer_state_t persistent_layers;
#    ifdef AK820_CLASSIC_INPUT
uint8_t ak820_locked, ak820_tt_held, ak820_os_layer;
#    endif
static uint8_t layer_refs[MAX_LAYER];
_Static_assert(MAX_LAYER <= 8, "Macro layer bit range");
void ak820_layer_refresh(void) {
    layer_state_t state = persistent_layers;
#    ifdef AK820_CLASSIC_INPUT
    state = (state ^ ak820_tt_held) | ak820_os_layer | ak820_locked;
#    endif
    layer_state_t mask = 1;
    for (uint8_t i = 0; i < MAX_LAYER; ++i, mask <<= 1) if (layer_refs[i]) state |= mask;
#    ifdef TRI_LAYER_ENABLE
    state |= ak820_tri_layer_derived(state | default_layer_state);
#    endif
    layer_state = layer_state_set_kb(state);
}
void layer_hold_on(uint8_t layer) { if (layer < MAX_LAYER && ak820_macro_change(AK820_MACRO_ADD + AK820_LAYER_BIT + layer)) { ++layer_refs[layer]; ak820_layer_refresh(); } }
void layer_hold_off(uint8_t layer) { if (layer < MAX_LAYER && ak820_macro_change(AK820_LAYER_BIT + layer) && layer_refs[layer]) { --layer_refs[layer]; ak820_layer_refresh(); } }
void layer_hold_clear(void) { ak820_macro_held[AK820_LAYER_BIT / 8] = 0; for (uint8_t i = 0; i < MAX_LAYER; ++i) layer_refs[i] = 0; ak820_layer_refresh(); }
#endif

/** \brief Layer state set user
 *
 * Runs user code on layer state change
 */
__attribute__((weak)) layer_state_t layer_state_set_user(layer_state_t state) {
    return state;
}

/** \brief Layer state set keyboard
 *
 * Runs keyboard code on layer state change
 */
__attribute__((weak)) layer_state_t layer_state_set_kb(layer_state_t state) {
    return layer_state_set_user(state);
}

/** \brief Layer state set
 *
 * Sets the layer to match the specified state (a bitmask)
 */
void layer_state_set(layer_state_t state) {
#ifdef AK820_COMPACT_TAPPING
    persistent_layers = state;
#    ifdef AK820_CLASSIC_INPUT
    ak820_locked &= state;
#    endif
    ak820_layer_refresh();
    return;
#endif
    state = layer_state_set_kb(state);
    ac_dprintf("layer_state: ");
    layer_debug();
    ac_dprintf(" to ");
    layer_state = state;
    layer_debug();
    ac_dprintf("\n");
#    if defined(STRICT_LAYER_RELEASE)
    clear_keyboard_but_mods(); // To avoid stuck keys
#    elif defined(SEMI_STRICT_LAYER_RELEASE)
    clear_keyboard_but_mods_and_keys(); // Don't reset held keys
#    endif
}

/** \brief Layer clear
 *
 * Turn off all layers
 */
void layer_clear(void) {
    layer_state_set(0);
}

/** \brief Layer state is
 *
 * Return whether the given state is on (it might still be shadowed by a higher state, though)
 */
bool layer_state_is(uint8_t layer) {
    return layer_state_cmp(layer_state, layer);
}

/** \brief Layer state compare
 *
 * Used for comparing layers {mostly used for unit testing}
 */
bool layer_state_cmp(layer_state_t cmp_layer_state, uint8_t layer) {
    if (!cmp_layer_state) {
        return layer == 0;
    }
    return (cmp_layer_state & ((layer_state_t)1 << layer)) != 0;
}

/** \brief Layer move
 *
 * Turns on the given layer and turn off all other layers
 */
void layer_move(uint8_t layer) {
    layer_state_set((layer_state_t)1 << layer);
}

/** \brief Layer on
 *
 * Turns on given layer
 */
void layer_on(uint8_t layer) {
    layer_state_set(
#ifdef AK820_COMPACT_TAPPING
        persistent_layers |
#else
        layer_state |
#endif
 ((layer_state_t)1 << layer));
}

/** \brief Layer off
 *
 * Turns off given layer
 */
void layer_off(uint8_t layer) {
    layer_state_set(
#ifdef AK820_COMPACT_TAPPING
        persistent_layers &
#else
        layer_state &
#endif
 ~((layer_state_t)1 << layer));
}

/** \brief Layer invert
 *
 * Toggle the given layer (set it if it's unset, or unset it if it's set)
 */
void layer_invert(uint8_t layer) {
    layer_state_set(
#ifdef AK820_COMPACT_TAPPING
        persistent_layers ^
#else
        layer_state ^
#endif
 ((layer_state_t)1 << layer));
}

/** \brief Layer or
 *
 * Turns on layers based on matching bits between specified layer and existing layer state
 */
void layer_or(layer_state_t state) {
    layer_state_set(
#ifdef AK820_COMPACT_TAPPING
        persistent_layers |
#else
        layer_state |
#endif
 state);
}
/** \brief Layer and
 *
 * Turns on layers based on matching enabled bits between specified layer and existing layer state
 */
void layer_and(layer_state_t state) {
    layer_state_set(
#ifdef AK820_COMPACT_TAPPING
        persistent_layers &
#else
        layer_state &
#endif
 state);
}
/** \brief Layer xor
 *
 * Turns on layers based on non-matching bits between specified layer and existing layer state
 */
void layer_xor(layer_state_t state) {
    layer_state_set(
#ifdef AK820_COMPACT_TAPPING
        persistent_layers ^
#else
        layer_state ^
#endif
 state);
}

/** \brief Layer debug printing
 *
 * Print out the hex value of the 32-bit layer state, as well as the value of the highest bit.
 */
#if !defined(AK820_BOARD) || !defined(NO_DEBUG)
void layer_debug(void) {
    ac_dprintf("%08hX(%u)", layer_state, get_highest_layer(layer_state));
}
#endif
#endif

#if !defined(NO_ACTION_LAYER) && !defined(STRICT_LAYER_RELEASE)
/** \brief source layer cache
 */

#ifdef AK820_BOARD
/* Vial can rewrite NVM while a key is held. A layer alone is insufficient:
 * releases must use the keycode captured on press, not the new mapping.
 * A direct array also avoids the original 8051 bit-plane cache loop. */
_Static_assert(MATRIX_ROWS * MATRIX_COLS <= 256, "AK820 cache index width");
#    ifdef AK820_COMPACT_TAPPING
#        ifdef AK820_CLASSIC_INPUT
/* Vial retains its full 16x8 wire geometry. On this PCB only columns 0..5
 * have physical contacts; allocate press/release storage for those and
 * the two encoder directions. The scanner applies AK820_MATRIX_MASK. */
_Static_assert(MATRIX_ROWS == 16 && MATRIX_COLS == 8 && NUM_ENCODERS == 1, "cache layout");
static uint16_t source_keycodes_cache[MATRIX_ROWS * 6 + 2];
#        else
static uint16_t source_keycodes_cache[MATRIX_ROWS * MATRIX_COLS + 2 * NUM_ENCODERS];
#        endif
#    else
static uint16_t source_keycodes_cache[MATRIX_ROWS * MATRIX_COLS];
#    endif
#    ifdef KEY_OVERRIDE_ENABLE
/* Key Overrides additionally needs the origin layer; the normal AK820
 * profile has no layer-cache reader and does not pay for this array. */
static uint8_t source_layers_cache[MATRIX_ROWS * MATRIX_COLS];
#    endif
#    ifdef ENCODER_MAP_ENABLE
#        ifndef AK820_COMPACT_TAPPING
static uint16_t encoder_source_keycodes_cache[2 * NUM_ENCODERS];
#        endif
#        ifdef KEY_OVERRIDE_ENABLE
static uint8_t encoder_source_layers_cache[NUM_ENCODERS];
#        endif
#    endif

#    if defined(__SDCC_mcs51)
#        define SOURCE_CACHE_MEM __xdata
#    else
#        define SOURCE_CACHE_MEM
#    endif

/* All keycode-cache operations use the same checked address calculation. */
#    if defined(__SDCC_mcs51) && defined(AK820_CLASSIC_INPUT) && defined(ENCODER_MAP_ENABLE)
_Static_assert(KEYLOC_ENCODER_CW == 253 && KEYLOC_ENCODER_CCW == 252, "encoder cache rows");
/* Input row:column, result a checked XDATA pointer or NULL. Six wired
 * columns per row plus two knob positions. No register bank changes. */
static uint16_t SOURCE_CACHE_MEM *source_keycode_cache_slot(uint16_t position) __naked {
    position;
    __asm
        mov a,dph
        cjne a,#16,00001$
    00001$:
        jnc 00003$
        mov a,dpl
        cjne a,#6,00002$
    00002$:
        jnc 00006$
        mov a,dph
        mov b,#6
        mul ab
        add a,dpl
        sjmp 00005$
    00003$:
        mov a,dpl
        jnz 00006$
        mov a,dph
        cjne a,#253,00004$
        mov a,#96
        sjmp 00005$
    00004$:
        cjne a,#252,00006$
        mov a,#97
    00005$:
        add a,acc
        add a,#_source_keycodes_cache
        mov dpl,a
        clr a
        addc a,#(_source_keycodes_cache >> 8)
        mov dph,a
        ret
    00006$:
        mov dptr,#0
        ret
    __endasm;
}
#    else
static uint16_t SOURCE_CACHE_MEM *source_keycode_cache_slot(uint16_t position) {
#    ifdef AK820_COMPACT_TAPPING
    uint8_t id = ak820_source_id(position);
#        ifndef ENCODER_MAP_ENABLE
    if (id >= MATRIX_ROWS * MATRIX_COLS) return 0;
#        else
    if (id == 255) return 0;
#        endif
#        ifdef AK820_CLASSIC_INPUT
    if ((uint8_t)position >= 6) return 0;
    id -= (id >> 3) << 1;
#        endif
    return &source_keycodes_cache[id];
#    else
    uint8_t row = position >> 8, col = position;
    if (row < MATRIX_ROWS && col < MATRIX_COLS) {
        return &source_keycodes_cache[(uint8_t)(row * MATRIX_COLS + col)];
    }
#    ifdef ENCODER_MAP_ENABLE
    if ((row == KEYLOC_ENCODER_CW || row == KEYLOC_ENCODER_CCW) && col < NUM_ENCODERS) {
        return &encoder_source_keycodes_cache[col + (row == KEYLOC_ENCODER_CCW ? NUM_ENCODERS : 0)];
    }
#    endif
    return 0;
#    endif
}

/* Resolve a compound key's release to the basic action actually registered
 * on press. Vial's virtual position has its own synchronous state. */
#    endif

bool ak820_cache_keycode(uint16_t position, uint16_t keycode) {
    uint16_t SOURCE_CACHE_MEM *slot = source_keycode_cache_slot(position);
    if (!slot) return false;
    *slot = keycode;
    return true;
}

void ak820_cache_layer(uint16_t position, uint8_t layer) {
    uint16_t SOURCE_CACHE_MEM *slot = source_keycode_cache_slot(position);
    if (!slot) return;
    layer &= (1u << MAX_LAYER_BITS) - 1;
#    ifdef KEY_OVERRIDE_ENABLE
    uint8_t row = position >> 8, col = position;
    if (row < MATRIX_ROWS && col < MATRIX_COLS) {
        source_layers_cache[(uint8_t)(row * MATRIX_COLS + col)] = layer;
    }
#        ifdef ENCODER_MAP_ENABLE
    else {
        encoder_source_layers_cache[col] = layer;
    }
#        endif
#    endif
#    ifdef AK820_QMK_SETTINGS
    *slot = ak820_magic_key(ak820_keycode_at(layer, position));
#    else
    *slot = ak820_keycode_at(layer, position);
#    endif
}

#    ifdef KEY_OVERRIDE_ENABLE
uint8_t read_source_layers_cache(keypos_t key) {
#    ifdef VIAL_ENABLE
    if (key.row == VIAL_MATRIX_MAGIC) return 0;
#    endif
    if (key.row < MATRIX_ROWS && key.col < MATRIX_COLS) {
        uint8_t index = key.row * MATRIX_COLS + key.col;
        return source_layers_cache[index];
    }
#    ifdef ENCODER_MAP_ENABLE
    else if ((key.row == KEYLOC_ENCODER_CW || key.row == KEYLOC_ENCODER_CCW) && key.col < NUM_ENCODERS) {
        return encoder_source_layers_cache[key.col];
    }
#    endif
    return 0;
}

#    endif

uint16_t ak820_cached_key(uint16_t position) {
#    ifdef VIAL_ENABLE
    /* Preserve unlock suppression and the synchronous virtual-key ABI. */
    if (vial_unlock_in_progress) return KC_NO;
    if (position == (((uint16_t)VIAL_MATRIX_MAGIC << 8) | VIAL_MATRIX_MAGIC)) return g_vial_magic_keycode_override;
#    endif
    uint16_t SOURCE_CACHE_MEM *slot = source_keycode_cache_slot(position);
    return slot ? *slot : KC_NO;
}
/* Public QMK compatibility wrappers remain available to callers and tests.
 * The AK820 event path calls the scalar forms above directly. */
bool update_source_keycode_cache(keypos_t key, uint16_t keycode) {
    return ak820_cache_keycode(AK820_KEYPOS_VALUE(key), keycode);
}
void update_source_layers_cache(keypos_t key, uint8_t layer) {
    ak820_cache_layer(AK820_KEYPOS_VALUE(key), layer);
}
uint16_t read_source_keycode_cache(keypos_t key) {
    return ak820_cached_key(AK820_KEYPOS_VALUE(key));
}
#    undef SOURCE_CACHE_MEM
#else
uint8_t source_layers_cache[((MATRIX_ROWS * MATRIX_COLS) + (CHAR_BIT)-1) / (CHAR_BIT)][MAX_LAYER_BITS] = {{0}};
#    ifdef ENCODER_MAP_ENABLE
uint8_t encoder_source_layers_cache[(NUM_ENCODERS + (CHAR_BIT)-1) / (CHAR_BIT)][MAX_LAYER_BITS] = {{0}};
#    endif // ENCODER_MAP_ENABLE

/** \brief update source layers cache impl
 *
 * Updates the supplied cache when changing layers
 */
void update_source_layers_cache_impl(uint8_t layer, uint16_t entry_number, uint8_t cache[][MAX_LAYER_BITS]) {
    const uint16_t storage_idx = entry_number / (CHAR_BIT);
    const uint8_t  storage_bit = entry_number % (CHAR_BIT);
    for (uint8_t bit_number = 0; bit_number < MAX_LAYER_BITS; bit_number++) {
        cache[storage_idx][bit_number] ^= (-((layer & (1U << bit_number)) != 0) ^ cache[storage_idx][bit_number]) & (1U << storage_bit);
    }
}

/** \brief read source layers cache
 *
 * reads the cached keys stored when the layer was changed
 */
uint8_t read_source_layers_cache_impl(uint16_t entry_number, uint8_t cache[][MAX_LAYER_BITS]) {
    const uint16_t storage_idx = entry_number / (CHAR_BIT);
    const uint8_t  storage_bit = entry_number % (CHAR_BIT);
    uint8_t        layer       = 0;

    for (uint8_t bit_number = 0; bit_number < MAX_LAYER_BITS; bit_number++) {
        layer |= ((cache[storage_idx][bit_number] & (1U << storage_bit)) != 0) << bit_number;
    }

    return layer;
}

/** \brief update encoder source layers cache
 *
 * Updates the cached encoders when changing layers
 */
void update_source_layers_cache(keypos_t key, uint8_t layer) {
#ifdef VIAL_ENABLE
    if (key.row == VIAL_MATRIX_MAGIC) return;
#endif

    if (key.row < MATRIX_ROWS && key.col < MATRIX_COLS) {
        const uint16_t entry_number = (uint16_t)(key.row * MATRIX_COLS) + key.col;
        update_source_layers_cache_impl(layer, entry_number, source_layers_cache);
    }
#    ifdef ENCODER_MAP_ENABLE
    else if (key.row == KEYLOC_ENCODER_CW || key.row == KEYLOC_ENCODER_CCW) {
        const uint16_t entry_number = key.col;
        update_source_layers_cache_impl(layer, entry_number, encoder_source_layers_cache);
    }
#    endif // ENCODER_MAP_ENABLE
}

/** \brief read source layers cache
 *
 * reads the cached keys stored when the layer was changed
 */
uint8_t read_source_layers_cache(keypos_t key) {
#ifdef VIAL_ENABLE
    if (key.row == VIAL_MATRIX_MAGIC) return 0;
#endif

    if (key.row < MATRIX_ROWS && key.col < MATRIX_COLS) {
        const uint16_t entry_number = (uint16_t)(key.row * MATRIX_COLS) + key.col;
        return read_source_layers_cache_impl(entry_number, source_layers_cache);
    }
#    ifdef ENCODER_MAP_ENABLE
    else if (key.row == KEYLOC_ENCODER_CW || key.row == KEYLOC_ENCODER_CCW) {
        const uint16_t entry_number = key.col;
        return read_source_layers_cache_impl(entry_number, encoder_source_layers_cache);
    }
#    endif // ENCODER_MAP_ENABLE
    return 0;
}
#endif

#endif

/** \brief Store or get action (FIXME: Needs better summary)
 *
 * Make sure the action triggered when the key is released is the same
 * one as the one triggered on press. It's important for the mod keys
 * when the layer is switched after the down event but before the up
 * event as they may get stuck otherwise.
 */
#ifdef AK820_BOARD
#ifdef AK820_PH_SEAM
uint16_t ak820_observe_key(uint16_t position) {
#    ifdef VIAL_ENABLE
    if (vial_unlock_in_progress) return KC_NO;
    if (position == (((uint16_t)VIAL_MATRIX_MAGIC << 8) | VIAL_MATRIX_MAGIC)) return g_vial_magic_keycode_override;
#    endif
    return ak820_keycode_at(ak820_layer_for_key(position), position);
}
#endif
uint16_t ak820_resolve_key(uint16_t position, bool cache_press) {
    if (disable_action_cache) {
        return ak820_keycode_at(ak820_layer_for_key(position), position);
    }
#if defined(AK820_CLASSIC_INPUT) && !defined(KEY_OVERRIDE_ENABLE)
    if (cache_press) {
        uint16_t AK820_STATE_MEM *slot = source_keycode_cache_slot(position);
        if (slot) {
            uint16_t code = ak820_magic_key(ak820_keycode_at(ak820_layer_for_key(position), position));
            *slot = code;
            return code;
        }
    }
#else
    if (cache_press) ak820_cache_layer(position, ak820_layer_for_key(position));
#endif
    return ak820_cached_key(position);
}
uint16_t store_or_get_action(bool pressed, keypos_t key) {
    return action_for_keycode(ak820_resolve_key(AK820_KEYPOS_VALUE(key), pressed));
}
#else
uint16_t store_or_get_action(bool pressed, keypos_t key) {
#if !defined(NO_ACTION_LAYER) && !defined(STRICT_LAYER_RELEASE)
    if (disable_action_cache) {
        return layer_switch_get_action(key);
    }

    uint8_t layer;
    if (pressed) {
        layer = layer_switch_get_layer(key);
        update_source_layers_cache(key, layer);
    } else {
        layer = read_source_layers_cache(key);
    }
    return action_for_key(layer, key);
#else
    return layer_switch_get_action(key);
#endif
}

#endif

/** \brief Layer switch get layer
 *
 * Gets the layer based on key info
 */
#ifdef AK820_BOARD
uint8_t ak820_layer_for_key(uint16_t position) {
#else
uint8_t layer_switch_get_layer(keypos_t key) {
#endif
#ifndef NO_ACTION_LAYER
#if !defined(AK820_BOARD) || defined(MAGIC_KEYCODE_ENABLE)
    action_t action;
    action.code = ACTION_TRANSPARENT;
#endif

    layer_state_t layers = layer_state | default_layer_state;
#ifdef AK820_BOARD
    /* Layer zero is also the fallback. Avoid probing it twice on the
     * common path with no higher layer active. */
    if (!(layers & 0xfe)) return 0;
#endif
    /* check top layer first */
    layer_state_t mask = (layer_state_t)1 << (MAX_LAYER - 1);
    for (int8_t i = MAX_LAYER - 1; i >= 0; i--, mask >>= 1) {
        if (layers & mask) {
#if defined(AK820_BOARD) && !defined(MAGIC_KEYCODE_ENABLE)
            /* In the pinned AK820 decoder only KC_TRANSPARENT produces the
             * transparent action. MT/LT remain opaque even with tap byte 1. */
            if (ak820_keycode_at(i, position) != KC_TRANSPARENT) {
#else
#ifdef AK820_BOARD
            action.code = action_for_keycode(ak820_keycode_at(i, position));
#else
            action.code = action_for_key(i, key);
#endif
            if (action.code != ACTION_TRANSPARENT) {
#endif
                return i;
            }
        }
    }
    /* fall back to layer 0 */
    return 0;
#else
    //ac_dprintf("layer_sw_get_layer:default_layer_state %x\n",default_layer_state);
    return get_highest_layer(default_layer_state);
#endif
}
#ifdef AK820_BOARD
uint8_t layer_switch_get_layer(keypos_t key) {
    return ak820_layer_for_key(AK820_KEYPOS_VALUE(key));
}
#endif

/** \brief Layer switch get layer
 *
 * Gets action code based on key position
 */
uint16_t layer_switch_get_action(keypos_t key) {
#ifdef AK820_BOARD
    uint16_t position = AK820_KEYPOS_VALUE(key);
    return action_for_keycode(ak820_keycode_at(ak820_layer_for_key(position), position));
#else
    //return action_for_key(layer_switch_get_layer(key), key);
    uint8_t layer = layer_switch_get_layer(key);
    //dprintf("layer_sw_get_action:layer %x\n",layer);
    uint16_t action;
    action = action_for_key(layer, key);
    //dprintf("action %x\n",action);
    return action;
#endif
}

#ifndef NO_ACTION_LAYER
layer_state_t update_tri_layer_state(layer_state_t state, uint8_t layer1, uint8_t layer2, uint8_t layer3) {
    layer_state_t mask12 = ((layer_state_t)1 << layer1) | ((layer_state_t)1 << layer2);
    layer_state_t mask3  = (layer_state_t)1 << layer3;
    return (state & mask12) == mask12 ? (state | mask3) : (state & ~mask3);
}

void update_tri_layer(uint8_t layer1, uint8_t layer2, uint8_t layer3) {
#ifdef AK820_COMPACT_TAPPING
    (void)layer1; (void)layer2; (void)layer3;
    ak820_layer_refresh();
#else
    layer_state_set(update_tri_layer_state(layer_state, layer1, layer2, layer3));
#endif
}
#endif
