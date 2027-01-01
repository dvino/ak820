Русский перевод: [Память и число слоёв](ru/RESOURCE-BUDGET.md).

# Memory and layers

The [0.7.0-beta.1 main image](MAXIMUM-FUNCTIONALITY-STATUS.md) uses 44,552
CODE bytes. The last occupied addresses are `0x2fe4` and `0xd6ee` in the
two independent windows `[0x28a0,0x3000)` and `[0x3027,0xd700)`.
The tails have 27 and 17 free bytes. Five more bytes are gaps inside the
layout. A single block must fit in one contiguous region.

Ordinary XRAM occupies `0x0440` through `0x0fbe` inclusive. Of 3,072 bytes,
2,943 are allocated, 64 are reserved for the flash staging buffer and
65 are free. After 80 static bytes the initial SP is `0x4f`. The bound for
the application and all enabled interrupt handlers is 170 of 176 stack bytes.
See the [stack check](RUNTIME-STACK.md) for the assumptions.

The six layers hold 498 physical key assignments and 12 encoder assignments.
Settings occupy `[0xd700,0xef00)` with schema `0x082004`. The 16 saved Vial
macros share 4,096 bytes at NVM offset `0x0800`. Changing these limits would
affect the layout, Vial definition, persistent format and installer checks.
NVM, XRAM and CODE have separate budgets.

The SDCC build uses the board's default empty keyboard and user callbacks.
A new callback requires a fresh check of the linked call paths, interrupt
coverage, stack, timing and behavior.
