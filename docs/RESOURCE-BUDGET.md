Русский перевод: [Память и число слоёв](ru/RESOURCE-BUDGET.md).

# Memory and layers

The [beta.6 main candidate](MAXIMUM-FUNCTIONALITY-STATUS.md) uses 40,419
CODE bytes. The last occupied addresses are `0x2ff9` and `0xc6b4` in the
two independent windows `[0x28a0,0x3000)` and `[0x3027,0xc700)`.
The tails have 6 and 75 free bytes. Five more bytes are gaps inside the
layout. A single block must fit in one contiguous region.

Ordinary XRAM occupies `0x0440` through `0x0fad` inclusive. Of 3,072 bytes,
2,926 are allocated, 64 are reserved for the flash staging buffer and
82 are free. After 85 static bytes the initial SP is `0x54`. The bound for
the application and all enabled interrupt handlers is 162 of 171 stack bytes.
See the [stack check](RUNTIME-STACK.md) for the assumptions.

The six layers hold 498 physical key assignments and 12 encoder assignments.
Settings occupy `[0xc700,0xef00)` with schema `0x082003`. The 16 saved Vial
macros share 8,192 bytes at NVM offset `0x0800`. Changing these limits would
affect the layout, Vial definition, persistent format and installer checks.
NVM, XRAM and CODE have separate budgets.

The SDCC build uses the board's default empty keyboard and user callbacks.
A new callback requires a fresh check of the linked call paths, interrupt
coverage, stack, timing and behavior.
