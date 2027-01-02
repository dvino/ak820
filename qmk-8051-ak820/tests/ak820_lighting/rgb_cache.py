"""Offline linked-image regression; no physical device I/O."""
from pathlib import Path
import hashlib
import re

from support import IMAGE, sha, load_json, config, require
from support import verify, emitted

memory = emitted.memory
FLASH = (0x00a5, 0x7820, 0x0000, 0x0001)
CACHE = (0x7820, 0x00a5, 0x0001, 0x0000)


def pixel(key, value):
    if key == 0:
        return (0, 0, 0, 0)
    if key == 1:
        value //= 8
        return (255 if value else 0, value, value, value)
    if 0xa5 <= key <= 0xc2:
        return (255 if value else 0, 0, value, value)
    if 0x7800 <= key <= 0x7806 or 0x7820 <= key <= 0x7834:
        return (255 if value else 0, value, 0, value)
    return (255 if value else 0, value, value, value)


def _run(build, sim, output, hints):
    build, sim, output = Path(build).resolve(), Path(sim).resolve(), Path(output).resolve()
    require(not output.exists() or (output.is_dir() and not any(output.iterdir())), 'Output must be fresh')
    identity = load_json(build / 'configuration-report.json')['identity']
    verify(build, identity)
    fw = emitted.Firmware(build, sim, output)
    slots = [fw.code[fw.address('_ak820_rgb_slots') + i] for i in range(82)]
    require(len(set(slots)) == 82 and max(slots) < 128, 'Invalid LED slot table')
    require(fw.symbol_sizes['_page_data'] == 64 and fw.symbol_sizes['_cached_page'] == 1,
            'Unexpected cache layout')
    value = fw.code[fw.address('_CIE1931_CURVE') + (110 >> 3)]
    scenarios, max_task, max_frame = [], 0, 0
    for layer in range(1, 6):
        c = fw.initialize() + fw.call('_default_layer_set', 1)
        # Distinct keycodes across every page. All edits affect simulator ROM only.
        for start in range(0, 128, 16):
            data = [v for slot in range(start, start + 16)
                    for v in (FLASH[slot % 4] >> 8, FLASH[slot % 4] & 255)]
            c.append(memory('rom', 0xd740 + 256 * layer + 2 * start, data))
        tags = []
        for page in range(4):
            logical_page = 1 + 4 * layer + page
            page_bytes = [v for slot in range(page * 32, page * 32 + 32)
                          for v in (CACHE[slot % 4] >> 8, CACHE[slot % 4] & 255)]
            for mode in ('invalid', 'clean_hit', 'dirty_hit', 'clean_miss', 'dirty_miss'):
                tag = f'l{layer}_p{page}_{mode}'
                tags.append((tag, page, mode, logical_page, page_bytes))
                cached = logical_page if mode in ('invalid', 'clean_hit', 'dirty_hit') else 0
                valid = int(mode != 'invalid')
                dirty = int(mode.startswith('dirty'))
                c += (fw.write('_page_data', page_bytes) + fw.write('_cached_page', [cached]) +
                      fw.write('_page_valid', [valid]) + fw.write('_page_dirty', [dirty]) +
                      fw.write('_storage_failed', [0]) +
                      fw.write('_rgb_matrix_config', [5, 0, 255, 110, 96, 255, 0, 0]) +
                      fw.write('_layer_state', [1 << layer]) + fw.write('_default_layer_state', [1]))
                c += ['echo @@begin_' + tag] + fw.frame(100 + len(tags) * 25) + ['echo @@end_' + tag]
                c += fw.dump_symbol(tag + '_led', '_ak820_led_dma', 512)
                for name, count in (('_page_data', 64), ('_cached_page', 1), ('_page_valid', 1),
                                    ('_page_dirty', 1), ('_storage_failed', 1)):
                    c += fw.dump_symbol(tag + name, name, count)
        log, stack = fw.execute('cache-layer-' + str(layer), c)
        for tag, page, mode, logical_page, page_bytes in tags:
            block = log.split('\n@@begin_' + tag + '\n')
            require(len(block) == 2, 'Missing timing start: ' + tag)
            block = block[1].split('\n@@end_' + tag + '\n')
            require(len(block) == 2, 'Missing timing end: ' + tag)
            ticks = [int(x) for x in re.findall(r'(?m)^Simulated (\d+) ticks ', block[0])]
            require(len(ticks) == 11 and all(t > 0 and t % 12 == 0 for t in ticks), 'Bad timing: ' + tag)
            cycles = [t // 12 for t in ticks]
            dma = fw.extract(log, tag + '_led', fw.address('_ak820_led_dma'), 512)
            for slot in slots:
                key = CACHE[slot % 4] if mode in ('clean_hit', 'dirty_hit') and slot // 32 == page else FLASH[slot % 4]
                wanted = pixel(key, value) if hints else (255, 30, 0, 0)
                got = tuple(dma[4 * slot:4 * slot + 4])
                require(got == wanted, f'{tag}: slot {slot}: {got} != {wanted}')
            states = {'_page_data': page_bytes,
                      '_cached_page': [logical_page if mode in ('invalid', 'clean_hit', 'dirty_hit') else 0],
                      '_page_valid': [int(mode != 'invalid')], '_page_dirty': [int(mode.startswith('dirty'))],
                      '_storage_failed': [0]}
            for name, expected in states.items():
                got = fw.extract(log, tag + name, fw.address(name), len(expected))
                require(got == expected, f'{tag}: {name} changed: {got} != {expected}')
            frame, task = sum(cycles), max(cycles)
            max_frame, max_task = max(max_frame, frame), max(max_task, task)
            scenarios.append(dict(tag=tag, logical_page=logical_page, visible_slots=[s for s in slots if s // 32 == page],
                                  cycles=cycles, frame_cycles=frame, worst_task_cycles=task,
                                  dma_sha256=hashlib.sha256(bytes(dma)).hexdigest()))
    verify(build, identity)
    boundaries = [31, 32, 63, 64, 95, 96, 127]
    result = dict(format='ak820-rgb-cache-1', passed=True, hints_expected=hints, identity=identity,
                  ihx_sha256=sha(build / IMAGE), simulator_sha256=sha(sim), module_sha256=sha(Path(__file__)),
                  helper_sha256=sha(Path(emitted.__file__)), led_slots=slots,
                  boundary_slots_visible=[s for s in boundaries if s in slots],
                  boundary_slots_unmapped=[s for s in boundaries if s not in slots],
                  timing_unit='C52 machine cycles; each task includes call trampoline; no IRQs; dumps outside timed region',
                  worst_task_cycles=max_task, worst_frame_cycles=max_frame, scenarios=scenarios,
                  hardware_validated=False, physical_device_commands=0,
                  limitations=['C52 models CPU and fixtures, not physical flash, LEDs, USB or timing.',
                               'Only mapped LED slots are observed; unmapped boundary words are not tested.',
                               'Single active higher layer per frame; IRQs and concurrent writes are not modeled.',
                               'Stack value in simulator is diagnostic, not an exact-image stack/IRQ proof.'])
    (output / 'results.json').write_bytes(config.canonical(result))
    return result


def run(build: Path, sim: Path, output: Path):
    return _run(build, sim, output, True)
