"""Extra per-input C52 timings; full-domain equivalence is checked separately.

Each list is ordered by input byte, then incoming carry (0, 1). Cycles include
contracts' call trampoline. The caller owns image authentication and log retention.
"""
import contracts
from generate import codec


_BATCH = 64
_ADDRESSES = {'normal': 0x2820, 'crossing': 0x28f7}


def collect(fw) -> dict[str, list[int]]:
    """Measure targeted output and nonempty Key Override paths on a linked image."""
    if any(0x2600 <= address <= 0x2700 for address in fw.code):
        raise ValueError('Simulator trampoline overlaps linked code')
    groups = {}

    def measure(name, inputs, override):
        cases = [(arg, carry, expected) for arg, expected in inputs for carry in (0, 1)]
        cycles = []
        for start in range(0, len(cases), _BATCH):
            _, times = contracts._check_batch(
                fw, f'probe_{name}_{start:04d}', cases[start:start + _BATCH], override)
            cycles.extend(times)
        if len(cycles) != len(cases):
            raise AssertionError(f'{name}: incomplete timings')
        groups[name] = cycles

    for page in (0x00, 0x10, 0x7c):
        measure(f'output_{page:02x}',
                [(page << 8 | low, int(codec.generated_output_valid(page << 8 | low)))
                 for low in range(256)], False)

    def rows(address, values):
        return [((address, row), contracts._oracle(row)) for row in values]

    for location, address in _ADDRESSES.items():
        for page in (0x00, 0x10, 0x20):
            measure(f'override_replacement_{page:02x}_{location}',
                    rows(address, (contracts._row(4, page << 8 | low, 0xa55a,
                                                  0x81, 0x42, 0xff, 0x80)
                                   for low in range(256))), True)
        measure(f'override_trigger_{location}',
                rows(address, (contracts._row(low, 0x1fe7, 0xa55a, 0x81, 0x42, 0xff, 0x80)
                               for low in range(256))), True)
        measure(f'override_trigger_high_{location}',
                rows(address, (contracts._row(value, 0x1fe7, options=0x80)
                               for value in (0x100, 0x104, 0xffff))), True)
        measure(f'override_options_{location}',
                rows(address, (contracts._row(4, 0x1fe7, 0xa55a, 0x81, 0x42, 0xff, low)
                               for low in range(256))), True)
    return groups
