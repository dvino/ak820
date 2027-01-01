#!/usr/bin/env python3
"""Check each recording frontier and pending-bit position on the linked 8051."""
import argparse
import json
from pathlib import Path
from paths4 import paths, config, emitted, sha, verify, ROOT


def cases(fw):
    size = 88
    assert fw.symbol_sizes['_dm_pending'] == size // 8
    for slot in (0, 1):
        for count in range(1, size+1):
            # Leave every byte beyond the active groups stale. Begin with
            # one open key per group plus the target, and released copies
            # of the target at lower logical indices.
            current = count-1
            opened = set(range(0, current, 8)) | {current}
            taps = []
            for i in range(size):
                taps.extend([4 if i == current or i not in opened else 5+i//8, i])
            if slot:
                taps = [byte for i in reversed(range(size)) for byte in taps[2*i:2*i+2]]
            pending = [sum(1 << (i % 8) for i in opened if i//8 == group)
                       if group <= current//8 else 255 for group in range(11)]
            for key in (0xa4, 4):
                setup = fw.write('_dm_record', [1+slot]) + fw.write('_dm_open', [len(opened)])
                lengths = [size-count, count] if slot else [count, size-count]
                setup += fw.write('_dm_lengths', lengths) + fw.write('_dm_pending', pending)
                for i in range(0, len(taps), 32):
                    setup.append(emitted.memory('xram', fw.address('_dm_taps')+i, taps[i:i+32]))
                setup += fw.write('_ak820_dynamic_macro_source', [1])
                setup += fw.write('_ak820_dynamic_macro_observe_PARM_2', [0])
                after = pending.copy()
                if key == 4:
                    after[current//8] ^= 1 << (current % 8)
                checks = [('bits', '_dm_pending', after), ('open', '_dm_open', [len(opened)-(key == 4)]),
                          ('lengths', '_dm_lengths', lengths), ('data', '_dm_taps', taps)]
                yield (f's{slot}_n{count}_k{key}', setup, fw.call('_ak820_dynamic_macro_observe', key), checks)



def compaction(fw):
    # Compare both orientations against stable filtering in press order.
    # All unused positions are part of the other slot and must survive.
    for slot in (0, 1):
        for count in range(1, 89):
            pairs = [[4 + ((i*5) % 161), (i*37 + count) & 255] for i in range(88)]
            def raw(rows):
                return [v for pair in (rows[::-1] if slot else rows) for v in pair]
            taps = raw(pairs)
            for pattern, opened in enumerate([{0}, {count-1}, set(range(count)), set(range(1, count, 3))]):
                retained = [pairs[i] for i in range(count) if i not in opened]
                pending = [sum(1 << (i % 8) for i in opened if i//8 == group)
                           if group*8 < count else 255 for group in range(11)]
                setup = fw.write('_dm_record', [1+slot]) + fw.write('_dm_open', [len(opened)])
                lengths = [88-count, count] if slot else [count, 88-count]
                setup += fw.write('_dm_lengths', lengths) + fw.write('_dm_pending', pending)
                for i in range(0, len(taps), 32):
                    setup.append(emitted.memory('xram', fw.address('_dm_taps')+i, taps[i:i+32]))
                lengths[slot] = len(retained)
                expected = raw(retained + pairs[len(retained):])
                checks = [('record', '_dm_record', [0]), ('lengths', '_dm_lengths', lengths),
                          ('data', '_dm_taps', expected), ('play', '_dm_play', [0])]
                yield (f's{slot}_n{count}_p{pattern}', setup, fw.call('_ak820_dynamic_macro_cancel'), checks)


def main(generator, trial, output):
    assert __debug__
    identity = verify(generator, trial)[1]
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    fw = emitted.Firmware(trial, sim, output)
    values = paths.run(fw, 'release', cases(fw))
    stopped = paths.run(fw, 'compact', compaction(fw))
    assert len(values) == 352 and len(stopped) == 704 and identity == verify(generator, trial)[1]
    result = dict(identity=identity, simulator=sha(sim), hardware_validated=False,
                  runner=sha(Path(__file__)), release=values, stop=stopped, passed=True, unit='C52 machine cycles')
    (output / 'bitmap.json').write_text(json.dumps(result, indent=2) + '\n')
    print(len(values), len(stopped), max(values.values()), max(stopped.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    main(**vars(parser.parse_args()))
