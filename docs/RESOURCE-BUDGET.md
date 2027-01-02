Русский перевод: [Память и число слоёв](ru/RESOURCE-BUDGET.md).

# Memory and layers

The [Main image](STATUS.md) in beta.2 contains all 17 modules. The program
occupies 44,579 bytes. The two code windows leave 13 and 4 bytes free.
A routine that needs 17 consecutive bytes will not fit in either gap.

| Region | Used | Capacity | Free |
| --- | ---: | ---: | ---: |
| Low CODE | 1,875 | 1,888 | 13 |
| Main CODE | 42,704 | 42,708 | 4 |
| XRAM | 3,004 | 3,008 | 4 |
| Stack | 169 | 176 | 7 |

Startup uses at most two stack bytes. The runtime bound includes the
two-byte return address at entry to `main`, 107 bytes for foreground calls
and 60 for interrupts. See the [stack calculation](RUNTIME-STACK.md) and
[linked image checks](../audits/beta0702-20270102/README.md).

The six layers hold 498 physical key assignments and 12 encoder assignments.
Settings occupy `[0xd700,0xef00)` with schema `0x082004`. The 16 saved Vial
macros share 4,096 bytes at NVM offset `0x0800`. Changing these limits affects
the layout, Vial definition, persistent format and update checks. Free space
in XRAM cannot extend the settings area or either code window.

The SDCC build uses the board's default empty keyboard and user callbacks.
A new callback requires fresh checks of call paths, interrupt coverage,
stack, timing and behavior.
