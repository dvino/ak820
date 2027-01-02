"""Offline linked-image regression; no physical device I/O."""
from pathlib import Path
import hashlib
import json

from support import emitted



def run(build: Path, sim: Path, output: Path):
    build, sim, output = Path(build), Path(sim), Path(output)
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError('Output directory must be fresh')
    fw = emitted.Firmware(build, sim, output)
    dma = fw.address('_ak820_led_dma')
    slots = [fw.code[fw.address('_ak820_rgb_slots') + i] for i in range(82)]
    if dma != 0x200 or len(set(slots)) != 82 or max(slots) >= 128:
        raise ValueError('Unexpected DMA layout or LED slot map')

    # Nonuniform bytes detect accidental writes even within unmapped slots.
    filler = [(i * 73 + (i >> 3) * 19 + 41) & 255 for i in range(512)]
    rgb_values = ((3, 73, 125), (0, 0, 0))
    scenarios = []
    for enabled in (0, 1):
        for color in rgb_values:
            for slot in (0, 1, 79, 82, 127, 128, 255):
                scenarios.append(('_ak820_set_slot_rgb', slot, color, enabled))
            for index in (0, 1, 40, 81, 82, 128, 255):
                scenarios.append(('_ak820_rgb_set_color', index, color, enabled))
            for name in ('_ak820_rgb_set_color_all', '_rgb_matrix_set_color_all'):
                scenarios.append((name, None, color, enabled))

    commands = fw.initialize()
    expected = {}
    for i, (name, index, color, enabled) in enumerate(scenarios):
        tag = 'case_%03d' % i
        data = filler.copy()
        selected = (list(slots) if index is None else
                    ([index] if name == '_ak820_set_slot_rgb' and index < 128 else
                     [slots[index]] if name == '_ak820_rgb_set_color' and index < 82 else []))
        pixel = [255 if any(color) else 0, *color]
        for slot in selected:
            data[slot * 4:slot * 4 + 4] = pixel
        expected[tag] = data, enabled
        commands += fw.write('_ak820_led_dma', filler)
        # IE_PWM_I2C is bit 5 of IE_EX (SFR E8). Global interrupts remain off.
        commands += [emitted.memory('sfr', 0xe8, [enabled << 5])]
        if index is None:
            commands += fw.write(name + '_PARM_2', [color[1]])
            commands += fw.write(name + '_PARM_3', [color[2]])
            commands += fw.call(name, color[0])
        else:
            for param, value in enumerate(color, 2):
                commands += fw.write(name + '_PARM_' + str(param), [value])
            commands += fw.call(name, index)
        commands += fw.dump_symbol(tag, '_ak820_led_dma', 512)
        commands += fw.dump(tag + '_irq', 'sfr', 0xe8, 1)

    log, stack = fw.execute('sharing', commands)
    for i, scenario in enumerate(scenarios):
        tag = 'case_%03d' % i
        wanted, enabled = expected[tag]
        actual = fw.extract(log, tag, dma, 512)
        if actual != wanted:
            differences = [(n, a, b) for n, (a, b) in enumerate(zip(actual, wanted)) if a != b]
            raise AssertionError(f'{tag} {scenario}: DMA mismatch {differences[:8]}')
        irq = fw.extract(log, tag + '_irq', 0xe8, 1)[0]
        if irq != enabled << 5:
            raise AssertionError(f'{tag} {scenario}: interrupt SFR changed to {irq:#x}')
    result = {
        'image_sha256': hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        'simulator_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
        'cases': len(scenarios), 'dma_bytes_checked_per_case': 512,
        'irq_states': [0, 1], 'slots': slots, 'stack': stack,
        'hardware_validated': False,
        'limitations': ['C52 CPU simulation only; no physical DMA, LEDs or interrupt concurrency.',
                        'Stack peak covers these calls only and does not qualify IRQ overlap.',
                        'Legacy effects, Direct and actual indicator updates are tested separately.'],
    }
    (output / 'results.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result
