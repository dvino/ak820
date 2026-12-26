"""Build a temporary linked-image fixture for schema 03 record v3 tests."""
import hashlib

import ak820 as app


def add_leader_marker(bundle):
    """Add a synthetic marker to a copied image, never to release inputs."""
    ihx = bundle / 'firmware/application.ihx'
    mapfile = bundle / 'firmware/application.map'
    code = app.packer.read_ihex(ihx)
    symbols = app.packer.read_symbols(mapfile)
    address = next(pos for pos in range(0x3027, 0xC700 - 5)
                   if all(pos + i not in code for i in range(6))
                   and not any(pos <= value < pos + 6 for value in symbols.values()))
    marker = b'AKL\x01' + (300).to_bytes(2, 'little')
    record = bytes([len(marker)]) + address.to_bytes(2, 'big') + b'\x00' + marker
    record += bytes([-sum(record) & 0xff])
    raw = ihx.read_bytes()
    eof = b':00000001FF'
    assert raw.rstrip().endswith(eof)
    ihx.write_bytes(raw[:raw.rfind(eof)] + b':' + record.hex().upper().encode() + b'\n' + eof + b'\n')
    with mapfile.open('a', encoding='ascii') as stream:
        stream.write(f'\nC: {address:08X} _ak820_leader_default_marker\n')


def update_report_identity(report, bundle):
    for suffix in ('.ihx', '.map'):
        data = (bundle / ('firmware/application' + suffix)).read_bytes()
        entries = [item for item in report['artifacts'] if item['path'].endswith(suffix)]
        assert len(entries) == 1
        entries[0].update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
