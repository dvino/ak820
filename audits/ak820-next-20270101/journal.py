#!/usr/bin/env python3
"""Exercise real linked flash calls with a simulated controller. No USB access."""
import argparse
import binascii
import hashlib
import importlib.util
import json
from pathlib import Path
from focus import ROOT, CONTROL, config, emitted, require, sha, verify

TEST = ROOT / 'qmk-8051-ak820/tests/ak820_iap/run.py'
spec = importlib.util.spec_from_file_location('iap', TEST)
iap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iap)
HEADER, DATA, BASE = 0xef40, 0xef00, 0xd700
PROGRAM, ERASE = 0x9a, 0xa6


class Fixture(iap.Fixture):
    corrupt = None

    def _iap(self):
        require(len(self.operations) < 280, 'Unexpected transaction count')
        super()._iap()
        op = self.operations[-1]
        if op['opcode'] == PROGRAM:
            require(op['mode'] == 63 and op['dptr'] == 0x400, 'Unexpected block operation')
            if op['address'] == HEADER:
                block = self.read('xram', 0x400, 64)
                op['header'] = block[:9]
                require(not any(block[9:]), 'Uninitialized stage tail')
        if self.corrupt and len(self.operations) == self.corrupt[0]:
            address = HEADER + self.corrupt[1]
            value = self.read('rom', address, 1)[0] ^ self.corrupt[2]
            self.console.command(emitted.memory('rom', address, [value]))


def sample(f, page, data, candidate):
    target = BASE + 64 * page
    f.write('_cached_page', [page])
    f.write('_page_valid', [1])
    f.write('_page_dirty', [1])
    f.write('_page_data', data)
    f.console.command('fill xram 0x400 0x43f 0xcc')
    f.call('_ak820_nvm_flush')
    assert f.healthy() and f.read('rom', target, 64) == data
    assert f.read('rom', HEADER, 64) == [0] * 64 and f.read('rom', DATA, 64) == data
    crc = binascii.crc_hqx(bytes(data), 0xffff)
    fields = [page, 0, crc & 255, crc >> 8]
    metadata = fields + [255 ^ v for v in fields]
    count = 1 if candidate else sum(bool(v) for v in metadata)
    expected = [(HEADER, ERASE), (DATA, ERASE), (DATA, PROGRAM)] + [(HEADER, PROGRAM)] * (count + 1)
    expected += [(target, ERASE), (target, PROGRAM), (HEADER, ERASE)]
    assert [(e['address'], e['opcode']) for e in f.operations] == expected
    assert f.operations[2 + count]['header'] == [0] + metadata
    assert f.operations[3 + count]['header'] == [0xa5] + metadata
    return dict(page=page, crc=crc, metadata_programs=count, commands=len(expected))


def fault(f, stage, corrupt):
    old = f.read('rom', 0xd740, 64)
    if corrupt:
        f.corrupt = corrupt
    else:
        f.fault_at = 4 if stage == 8 else 5
    request = [5, 0, 0, 0, 1, 5]
    f.packet(request)
    assert not f.ack() and not f.healthy()
    count = 4 if stage < 10 else 5
    assert len(f.operations) == count and f.read('rom', 0xd740, 64) == old
    assert all(e['address'] in (DATA, HEADER) for e in f.operations)
    diagnostic = f.packet([0xfd, 1])
    assert f.ack() and diagnostic[4:11] == [1, 1, 1, 0, 1, 0, stage]
    f.call('_ak820_nvm_flush')
    assert not f.healthy() and len(f.operations) == count
    f.call('_eeprom_driver_init')
    assert f.healthy() and f.read('rom', 0xd740, 64) == old and len(f.operations) == count
    return dict(stage=stage, commands=count, corruption=corrupt, false_ack=False,
                target_unchanged=True, no_retry=True, invalid_record_not_replayed=True)


def reset(f):
    # Force every map page and the encoder page to require a real flush.
    f.console.command('fill rom 0xd740 0xdd57 0xff')
    f.console.command(emitted.memory('rom', BASE + 37, [4, 32, 8]))
    # The RAW dispatcher wraps a reset in a page batch and gates the ACK.
    assert f.packet([6])[0] == 6 and f.ack()
    assert f.healthy()
    keys = emitted.factory_keymaps(f.fw.code, f.fw.symbols)
    expected = [keys[i ^ 1] for i in range(512)] + [0, 1] * 512
    enc = f.fw.address('_encoder_map')
    expected += [f.fw.code[enc + (i ^ 1)] for i in range(8)] + [0, 1] * 8
    for start in range(0, len(expected), 64):
        block = expected[start:start + 64]
        assert f.read('rom', 0xd740 + start, len(block)) == block, start
    assert f.read('rom', BASE + 37, 3) == [4, 32, 8]
    assert f.read('rom', HEADER, 64) == [0] * 64
    pages = [e['address'] for e in f.operations if e['opcode'] == PROGRAM and e['address'] < DATA]
    assert pages[0] == pages[-1] == BASE and pages[1:26] == list(range(0xd740, 0xdd80, 64))
    assert len(f.operations) == 8 * len(pages)
    return dict(ordered_target_pages=pages, commands=len(f.operations), keys=768, encoders=12,
                stream_sha256=hashlib.sha256(bytes(expected)).hexdigest())


def main(generator, parent, trial, output):
    builds = [parent, trial]
    ids = [verify(generator, b)[1] for b in builds]
    require(ids[0]['ihx_sha256'] == CONTROL and __debug__, 'Expected the reviewed control')
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    results = {}
    def run(index, replace, name, test, *args):
        f = Fixture(builds[index], sim, output, name, dense=True, ie=0x80)
        f.replace_block = replace
        try:
            row = test(f, *args)
            assert f.read('sfr', 0xa8, 1) == [0x80] and not f.read('sfr', 0xb1, 1)[0] & 8
        except BaseException:
            f.close()
            raise
        report = f.finish(dict(row))
        assert report['image_sha256'] == ids[index]['ihx_sha256']
        results[name] = dict(row, image=index, replacement=replace, trace_sha256=sha(output / (name + '.json')))

    for replace in (False, True):
        for page, data in [(0, [0xff, 0xff] + [0]*62), (95, list(range(64)))]:
            for index in (0, 1):
                run(index, replace, f'page-{page}-{int(replace)}-{index}', sample, page, data, index)
        for stage, damage in [(8, None), (9, (4, 6, 1)), (9, (4, 0, 1)),
                              (10, None), (11, (5, 0, 1)), (11, (5, 6, 1))]:
            run(1, replace, f'fault-{stage}-{damage[1] if damage else "status"}-{int(replace)}', fault, stage, damage)
        run(1, replace, 'reset-' + str(int(replace)), reset)
    assert sorted({v['commands'] for k, v in results.items() if k.startswith('page-')}) == [8, 11, 14]
    assert ids == [verify(generator, b)[1] for b in builds]
    result = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), fixture=sha(TEST),
                  hardware_validated=False, cases=results, passed=True)
    (output / 'journal.json').write_text(json.dumps(result, indent=2) + '\n')
    print(len(results), 'cases', results['reset-0'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'parent', 'trial', 'output'):
        parser.add_argument(name, type=Path)
    main(**vars(parser.parse_args()))
