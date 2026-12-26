// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <stdint.h>

/* Foreground XDATA buffers only. No overlap, no hardware registers. */
#ifdef __SDCC_mcs51
#    ifndef __SDCC_MODEL_LARGE
#        error AK820 byte copies require the large model
#    endif
/* The target returns true on any changed byte. */
__bit ak820_copy_bytes(void __xdata *dst, const void __xdata *src, uint8_t count);
void ak820_zero_bytes(void __xdata *dst, uint8_t count);
#else
#    include <string.h>
#    define ak820_copy_bytes(dst, src, count) memcpy((dst), (src), (count))
#    define ak820_zero_bytes(dst, count) memset((dst), 0, (count))
#endif

#define AK820_COPY_OBJECT(dst, src) do { \
    _Static_assert(sizeof(dst) == sizeof(*(src)) && sizeof(dst) <= UINT8_MAX, "AK820 copy size"); \
    ak820_copy_bytes(&(dst), (src), sizeof(dst)); \
} while (0)
#define AK820_ZERO_OBJECT(dst) do { \
    _Static_assert(sizeof(dst) <= UINT8_MAX, "AK820 clear size"); \
    ak820_zero_bytes(&(dst), sizeof(dst)); \
} while (0)
