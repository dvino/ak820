"""Offline linked-image regression; no physical device I/O."""
from pathlib import Path
import hashlib
import itertools
import json
from support import emitted



def run(build: Path, sim: Path, output: Path):
    build, sim, output = Path(build), Path(sim), Path(output)
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError('Output directory must be fresh')
    fw = emitted.Firmware(build, sim, output)
    if fw.address('_ak820_led_dma') != 0x200:
        raise ValueError('Unexpected DMA address')
    report = json.loads((build / 'configuration-report.json').read_text())
    for suffix in ('ihx', 'map', 'mem'):
        path = build / ('ajazz_ak820_vial.' + suffix)
        if hashlib.sha256(path.read_bytes()).hexdigest() != report['identity'][suffix + '_sha256']:
            raise ValueError('Artifact identity mismatch: ' + suffix)
    filler = [(i * 73 + (i >> 3) * 19 + 41) & 255 for i in range(512)]
    # Layer masks intentionally include the top bit, and independent default
    # and current inputs. This tests the shared layer reader via its caller.
    masks = [(0, 0), (0, 1), (1, 0), (2, 0), (0, 2), (32, 0),
             (0, 128), (128, 1), (1, 128), (0x55, 0xaa)]
    cases = list(itertools.product((0, 1), (0, 1), (0, 1), masks, (0, 1), (0, 1), (0, 1)))
    # Product: USB configured, sleep, host Caps, masks, Caps Word, Mac, IRQ.
    commands = fw.initialize()
    for i, (usb, sleep, caps, (layer, default), word, mac, irq) in enumerate(cases):
        tag = f'case_{i:04d}'
        commands += fw.write('_ak820_led_dma', filler)
        commands += fw.write('_D0UsbConfig', [usb]) + fw.write('_USB_SleepStatus', [sleep * 2])
        commands += fw.write('_KB_USB_SetReport', [caps * 2])
        commands += fw.write('_layer_state', [layer]) + fw.write('_default_layer_state', [default])
        commands += fw.write('_caps_word_active', [word]) + fw.write('_ak820_mac_mode', [mac])
        commands += fw.write('_gui_disabled', [0]) + fw.write('_ak820_os_indicator_mode', [0])
        commands += [emitted.memory('sfr', 0xe8, [0x15 | (irq << 5)])]
        commands += fw.call('_ak820_update_indicators')
        commands += fw.dump_symbol(tag, '_ak820_led_dma', 512) + fw.dump(tag + '_irq', 'sfr', 0xe8, 1)
    # OS lease modes are initialized through the public entry point and tested
    # with a stable simulated timer. Breathe at 1024ms gives triangle 128.
    extra = []
    for mode, now, layer, mac in itertools.product((0, 1, 2, 3), (0, 1024, 2048), (0, 2), (0, 1)):
        tag = f'os_{len(extra):03d}'
        extra.append((tag, mode, now, layer, mac))
        commands += fw.write('_D0UsbConfig', [1]) + fw.write('_USB_SleepStatus', [0])
        commands += fw.write('_KB_USB_SetReport', [0]) + fw.write('_caps_word_active', [0])
        commands += fw.write('_gui_disabled', [0]) + fw.write('_ak820_mac_mode', [mac])
        commands += fw.write('_layer_state', [layer]) + fw.write('_default_layer_state', [1])
        commands += fw.clock(now) + fw.call('_ak820_os_indicator_set', mode)
        commands += fw.write('_ak820_led_dma', filler) + [emitted.memory('sfr', 0xe8, [0x35])]
        commands += fw.call('_ak820_update_indicators') + fw.dump_symbol(tag, '_ak820_led_dma', 512)
        commands += fw.dump(tag + '_irq', 'sfr', 0xe8, 1)
    # Start with a higher layer to reset pulse state, then exercise elapsed
    # phases on both sides of the short-branch threshold, including wrap.
    commands += fw.write('_D0UsbConfig', [1]) + fw.write('_USB_SleepStatus', [0])
    commands += fw.write('_KB_USB_SetReport', [0]) + fw.write('_caps_word_active', [0])
    commands += fw.write('_ak820_mac_mode', [0]) + fw.write('_ak820_os_indicator_mode', [0])
    commands += fw.write('_default_layer_state', [1]) + fw.write('_layer_state', [2])
    commands += fw.write('_gui_disabled', [1]) + fw.call('_ak820_update_indicators')
    commands += fw.write('_layer_state', [0])
    pulse_times = (0, 1, 127, 128, 500, 1000, 1500, 1999, 2000, 2128)
    for i, now in enumerate(pulse_times):
        tag = f'pulse_{i:02d}'
        commands += fw.clock(now) + fw.write('_ak820_led_dma', filler)
        commands += [emitted.memory('sfr', 0xe8, [0x35])]
        commands += fw.call('_ak820_update_indicators') + fw.dump_symbol(tag, '_ak820_led_dma', 512)
        commands += fw.dump(tag + '_irq', 'sfr', 0xe8, 1)
    log, stack = fw.execute('indicators', commands)
    def check(tag, cap, layer, os, irq):
        expected = filler.copy()
        for offset, value in ((0x11c, cap), (0x11d, cap), (0x13c, 255 if layer or os else 0),
                              (0x13d, layer), (0x13f, os)):
            expected[offset] = value
        got = fw.extract(log, tag, 0x200, 512)
        if got != expected:
            diff = [(hex(0x200 + n), a, b) for n, (a, b) in enumerate(zip(got, expected)) if a != b]
            raise AssertionError(f'{tag}: DMA mismatch {diff[:10]}')
        actual = fw.extract(log, tag + '_irq', 0xe8, 1)[0]
        if actual != irq:
            raise AssertionError(f'{tag}: IE_EX {actual:#x} != {irq:#x}')
    for i, (usb, sleep, caps, (layer, default), word, mac, irq) in enumerate(cases):
        live = usb and not sleep
        check(f'case_{i:04d}', 255 if live and (caps or word) else 0,
              255 if live and (layer | default) & 0xfe else 0,
              255 if live and mac else 0, 0x15 | (irq << 5))
    for tag, mode, now, layer, mac in extra:
        phase = (now >> 4) & 255
        triangle = (255 - phase if phase & 128 else phase) << 1
        os = [255 if mac else 0, 0, 255, triangle][mode]
        check(tag, 0, 255 if layer else 0, os, 0x35)
    coefficients = (0, 49, 49, 41, 90, 27, 117, 10)
    def wave(theta):
        offset = 255 - theta if theta & 0x40 else theta
        offset &= 63
        fraction = (offset & 15) + bool(theta & 0x40)
        section = (offset >> 4) * 2
        value = coefficients[section] + (coefficients[section + 1] * fraction >> 4)
        return 128 - value if theta & 0x80 else 128 + value
    for i, now in enumerate(pulse_times):
        phase = now % 2000
        theta = (192 + phase * 16 // 125) & 255
        check(f'pulse_{i:02d}', 0, wave(theta), 0, 0x35)
    result = {'image_sha256' : hashlib.sha256(fw.image.read_bytes()).hexdigest(),
              'simulator_sha256': hashlib.sha256(sim.read_bytes()).hexdigest(),
              'cases': len(cases), 'os_cases': len(extra), 'win_lock_pulse_cases': len(pulse_times), 'dma_bytes_per_case': 512,
              'shared_layer_reader_present': '_ak820_active_layers' in fw.symbols,
              'stack': stack, 'hardware_validated': False,
              'limitations': ['C52 simulated RAM and CPU only; no physical LEDs, DMA or interrupt concurrency.',
                              'No stack or interrupt overlap qualification.',
                              'OS lease expiration and pulse reset transitions require separate coverage.']}
    (output / 'results.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result
