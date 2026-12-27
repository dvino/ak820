/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once
#include "ak820_predicate.h"
#include "ak820_nvm.h"
#include <stdbool.h>
#include <stdint.h>

/* Metadata is outside the six keymaps, encoders and macro payload.
 * The committed logical length is little endian at 07F1..07F2. */
#define AK820_MACRO_BUSY_ADDR 0x07F0u
#define AK820_MACRO_LENGTH_ADDR (AK820_MACRO_BUSY_ADDR + 1)

void ak820_macro_init(void);
ak820_predicate_t ak820_macro_ready(void);
uint16_t ak820_macro_length(void);
ak820_predicate_t ak820_macro_write(uint16_t offset, uint16_t size, const uint8_t AK820_XDATA *data);
ak820_predicate_t ak820_macro_reset(void);
