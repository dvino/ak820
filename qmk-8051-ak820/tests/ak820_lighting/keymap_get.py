"""Check a GET carrying an FF FF placeholder in the response bytes."""
from pc_status import raw, reply
from support import IMAGE, config, emitted, load_json, require, verify


def run(build, sim, output):
    identity = load_json(build / 'configuration-report.json')['identity']
    verify(build, identity)
    fw = emitted.Firmware(build, sim, output)
    data = {}
    for unlocked in (0,1):
        for layer in range(6):
            commands = fw.initialize() + fw.write('_vial_unlocked', [unlocked])
            expected = {}
            for i, key in enumerate((0,1,4,0x5221,0x7820,0x7c5e,0x1004,0x00a8)):
                slot = (0,1,31,32,63,64,96,127)[i]
                row, col = divmod(slot,8)
                address = 0xd740 + 256*layer + 2*slot
                name = f'get_{unlocked}_{layer}_{slot}'
                word = [key >> 8, key & 255]
                commands.append(emitted.memory('rom', address, word))
                request = [4, layer, row, col, 255, 255] + [0]*26
                expected[name] = request[:4] + word + request[6:]
                raw(fw, commands, name, request)
            log, _ = fw.execute(f'get_{unlocked}_{layer}', commands)
            for name, response in expected.items():
                actual = reply(fw, log, name)
                require(actual == response, 'Bad GET ' + str((name, actual, response)))
                data[name] = actual
    verify(build, identity)
    result = dict(ihx_sha256=identity['ihx_sha256'], checks=len(data), replies=data,
                  physical_device_commands=0, hardware_validated=False)
    (output / 'results.json').write_bytes(config.canonical(result))
    return result
