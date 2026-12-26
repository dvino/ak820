// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <stdbool.h>

/* SDCC stores flags in bit-addressable RAM and returns predicates in carry. */
#ifdef __SDCC_mcs51
typedef __bit ak820_flag_t;
#else
typedef bool ak820_flag_t;
#endif
typedef ak820_flag_t ak820_predicate_t;
