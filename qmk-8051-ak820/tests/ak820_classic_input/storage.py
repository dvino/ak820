#!/usr/bin/env python3
"""Classic controls and Vial rows in the linked C52 + CH555 storage model."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('iap_model', HERE.parent / 'ak820_iap/run.py')
iap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iap)
memory = iap.emitted.memory

BASE = 0xd700
EVENT = 0x3000
HEADER = [0xe6, 0xfe, 0, 1, 0x21, 0x94] + [0] * 31 + [4, 0x20, 8] + [0] * 24


def position(f, row, code):
    f.console.command(memory('rom', BASE + 64 + (row * 8 + 2) * 2, [code >> 8, code & 255]))


def event(f, row, down, time):
    data = [2, row, time & 255, time >> 8, 1, int(down)]
    f.console.command(f.fw.clock(time) + ['fill xram 0x2201 0x2203 0x12', memory('xram', EVENT, data)])
    f.call('_ak820_physical_input', EVENT)


def press(f, row, time):
    event(f, row, True, time)
    event(f, row, False, time + 10)


def preference(f, *, pdf, fault):
    f.console.command(memory('rom', BASE, HEADER))
    f.call('_default_layer_set', 1)
    f.call('_ak820_oneshot_init')
    position(f, 1, 0x52e1 if pdf else 0x7c5b)
    position(f, 2, 0x52a2)
    if fault:
        f.fault_at = 1
    event(f, 1, True, 100)
    if pdf:
        assert not f.operations and f.symbol('_default_layer_state', 1) == [1]
    event(f, 1, False, 110)
    assert f.operations and f.healthy() != fault
    expected = HEADER.copy()
    if not fault:
        if pdf:
            expected[3] = 2
        else:
            expected[5] &= ~4
    assert f.read('rom', BASE, 64) == expected
    assert f.symbol('_default_layer_state', 1) == [expected[3]]
    count = len(f.operations)
    if fault:
        if not pdf:
            press(f, 2, 200)
            assert f.symbol('_ak820_oneshot_mods', 1) == [2]
        assert count == len(f.operations) == 1
        return dict(stop_on_write_error=True)

    # Invalidate the backend cache, poison the RAM choice, then load it
    # from the saved bytes. No switch scan or physical reboot is modeled.
    f.call('_eeprom_driver_init')
    if pdf:
        f.call('_default_layer_set', 1)
        f.call('_eeconfig_read_default_layer')
        saved = f.read('sfr', 0x82, 1)[0]
        assert saved == 2
        f.call('_default_layer_set', saved)
        assert f.symbol('_default_layer_state', 1) == [2]
    else:
        f.write('_os_disabled', [0])
        f.call('_ak820_oneshot_init')
        press(f, 2, 200)
        assert f.symbol('_ak820_oneshot_mods', 1) == [0]
        press(f, 1, 300)  # OS_OFF again
        assert len(f.operations) == count
        position(f, 1, 0x7c5c)
        press(f, 1, 400)
        assert len(f.operations) > count and f.read('rom', BASE, 64) == HEADER
        press(f, 2, 500)
        assert f.symbol('_ak820_oneshot_mods', 1) == [2]
        count = len(f.operations)
    assert f.healthy() and len(f.operations) == count
    return dict(preference_reloaded=True, neighbors_preserved=True)


def extension(f, *, alt, fault):
    # Both rows are near a page boundary. Their leading and trailing
    # neighbors must survive the page rewrite, including macro metadata.
    get, slot, address, data = ((7, 7, 0xdeea, struct.pack('<HHBB', 4, 5, 0, 10)) if alt else
                                (3, 3, 0xdd76, struct.pack('<5H', 4, 5, 6, 7, 8)))
    before = f.read('rom', address & ~63, 64)
    before[0] = 0x22
    f.console.command(memory('rom', address & ~63, before))
    expected = before.copy()
    offset = address & 63
    expected[offset:offset+len(data)] = data
    f.write('_vial_unlocked', [1])
    if fault:
        f.partial_at = 3  # accepted journal write with only 13 bytes stored
    packet = [0xfe, 0x0d, get+1, slot, *data]
    reply = f.packet(packet)
    if fault:
        assert not f.healthy() and not f.ack()
        assert f.read('rom', address & ~63, 64) == before
        return dict(no_success_on_bad_readback=True, target_unchanged=True)
    assert f.healthy() and f.ack() and reply[0] == 0 and f.operations
    count = len(f.operations)
    assert f.read('rom', address & ~63, 64) == expected
    f.call('_eeprom_driver_init')
    f.call('_ak820_combo_reload')
    reply = f.packet([0xfe, 0x0d, get, slot])
    assert f.ack() and reply[:len(data)+1] == [0, *data]
    assert f.packet(packet)[0] == 0 and f.ack() and len(f.operations) == count
    if not alt:
        for i in range(4):
            position(f, i+1, 4+i)
            event(f, i+1, True, 100+i)
        assert f.symbol('_actual_keyboard_report', 8) == [0, 0, 8, 0, 0, 0, 0, 0]
        for i in range(4):
            event(f, i+1, False, 200+i)
        assert f.symbol('_actual_keyboard_report', 8) == [0]*8
    return dict(getter_after_reinit=True, neighbors_preserved=True, identical_set_wrote_nothing=True)


def header_settings(f, *, fault):
    """Private header settings: full wire replies, persistence and live state."""
    f.console.command(memory('rom', BASE, HEADER))
    f.call('_eeprom_driver_init')
    f.call('_default_layer_set', 1)
    f.call('_ak820_oneshot_init')

    def request(prefix, op, ident, value=0xa5):
        return [prefix, op, ident & 255, ident >> 8, value] + [0xa5] * 27

    def exchange(packet, status=0, value=None):
        reply = packet.copy()
        reply[0] = status
        if value is not None:
            reply[1] = value
        assert f.packet(packet) == reply and f.ack()

    def get(ident, value):
        exchange(request(0xfd, 10, ident), value=value)

    def set_value(ident, value, status=0):
        exchange(request(0xfd, 11, ident, value), status=status)

    f.write('_vial_unlocked', [0])
    for mask in (0, 3, 0x40, 0x80, 0xff):
        f.console.command(memory('rom', BASE + 3, [mask]))
        f.call('_eeprom_driver_init')
        exchange(request(0xfd, 10, 24), status=255)
    f.console.command(memory('rom', BASE, HEADER))
    f.call('_eeprom_driver_init')
    get(24, 1)
    get(25, 1)
    set_value(24, 2, 255)
    set_value(25, 0, 255)
    assert f.read('rom', BASE, 64) == HEADER and not f.operations
    assert f.symbol('_default_layer_state', 1) == [1]
    assert f.symbol('_os_disabled', 1) == [0]
    f.write('_vial_unlocked', [1])
    for ident in (0x118, 0x119, 0xffff):
        exchange(request(0xfd, 10, ident), status=255)
        set_value(ident, 1, 255)
    for value in (0, 3, 0x40, 0x80, 0xff):
        set_value(24, value, 255)
    for value in (2, 0xff):
        set_value(25, value, 255)
    assert f.read('rom', BASE, 64) == HEADER and not f.operations
    assert f.symbol('_default_layer_state', 1) == [1]
    assert f.symbol('_os_disabled', 1) == [0]

    if fault:
        f.fault_at = 1
        f.packet(request(0xfd, 11, 24, 2))
        assert not f.ack() and not f.healthy() and len(f.operations) == 1
        assert f.read('rom', BASE, 64) == HEADER
        assert f.symbol('_default_layer_state', 1) == [1]
        return dict(write_fault_stops_without_ack=True, live_and_target_unchanged=True)

    # Public QMK IDs occupy a separate namespace and remain independent.
    public = {}
    for ident in (24, 25):
        packet = request(0xfe, 10, ident)
        public[ident] = f.packet(packet)
        assert f.ack() and public[ident][0] == 0

    expected = HEADER.copy()
    for value in (2, 4, 8, 16, 32, 1):
        set_value(24, value)
        expected[3] = value
        assert f.read('rom', BASE, 64) == expected
        assert f.symbol('_default_layer_state', 1) == [value]
        get(24, value)
    for value in (0, 1):
        set_value(25, value)
        expected[5] = (expected[5] & ~4) | (value << 2)
        assert f.read('rom', BASE, 64) == expected
        assert f.symbol('_os_disabled', 1) == [1 - value]
        get(25, value)
    for ident in (24, 25):
        assert f.packet(request(0xfe, 10, ident)) == public[ident] and f.ack()

    # DF is volatile: an identical persisted Set must restore the live mask.
    position(f, 1, 0x5241)
    press(f, 1, 100)
    assert f.symbol('_default_layer_state', 1) == [2]
    assert f.read('rom', BASE, 64) == expected
    count = len(f.operations)
    set_value(24, 1)
    assert f.symbol('_default_layer_state', 1) == [1]
    f.write('_os_disabled', [1])
    set_value(25, 1)
    assert f.symbol('_os_disabled', 1) == [0]
    assert len(f.operations) == count and f.read('rom', BASE, 64) == expected

    # QMK settings reset is distinct from VIA factory reset.
    set_value(24, 2)
    set_value(25, 0)
    exchange(request(0xfe, 12, 0))
    get(24, 2)
    get(25, 0)
    assert f.symbol('_default_layer_state', 1) == [2]
    assert f.symbol('_os_disabled', 1) == [1]
    expected[3], expected[5] = 2, expected[5] & ~4
    assert f.read('rom', BASE, 64) == expected
    return dict(full_packets=True, lock_and_invalid_values=True, all_layers=True,
                no_op_reapplies_live=True, public_ids_independent=True,
                classic_reset_preserves_header=True, neighbors_preserved=True)


def unrelated_save_fault(f, *, duplicate):
    """RGB save does not clear held keys before the failed transaction."""
    row = struct.pack('<HHHBBBB', 4, 9, 0x3f, 2, 0, 2, 0xa7)
    f.console.command(memory('rom', BASE + 0x718, row))
    position(f, 1, 4)
    position(f, 5, 0xe1)
    position(f, 6, 9)
    f.call('_ak820_key_override_reload')
    event(f, 5, True, 90)
    event(f, 1, True, 100)
    if duplicate:
        event(f, 6, True, 105)
    projected, = [name for name in f.fw.symbols if name.startswith('_send_keyboard_report_projected_')]
    assert f.symbol(projected, 8)[0] == 0 and 9 in f.symbol(projected, 8)[2:]
    f.write('_vial_unlocked', [1])
    f.write('_rgb_matrix_config', [1, 2, 3, 4, 5, 6])
    f.fault_at = 1
    f.packet([9])
    assert not f.ack() and not f.healthy() and len(f.operations) == 1
    f.call('_protocol_post_task')
    expected = [2, 0, 9 if duplicate else 0, 0, 0, 0, 0, 0]
    assert f.symbol(projected, 8) == expected, f.symbol(projected, 8)
    event(f, 1, False, 120)
    assert f.symbol(projected, 8) == expected
    if duplicate:
        event(f, 6, False, 130)
    event(f, 5, False, 140)
    assert f.symbol(projected, 8) == [0] * 8 and len(f.operations) == 1
    return dict(duplicate=duplicate, projected_release=True, restored_modifiers=True)


def shared_page_fault(f, *, slot, active, reset):
    """A failed shared-page rewrite must revoke all cached override rows."""
    page = BASE + 0x700
    # Four independently valid rules on the page, including its last bytes.
    for i in range(4):
        row = struct.pack('<HHHBBBB', 4 + i, 9 + i, 0x3f, 2, 0, 2, 0xa7)
        f.console.command(memory('rom', BASE + 0x718 + 10 * i, row))
        position(f, i + 1, 4 + i)
    position(f, 5, 0xe1)  # left shift, suppressed by the replacement
    f.call('_ak820_key_override_reload')
    event(f, 5, True, 90)
    if active:
        event(f, 1, True, 100)
        f.call('_ak820_key_override_key')
        assert f.read('sfr', 0x82, 1) == [9]
    before = f.read('rom', page, 64)
    f.write('_vial_unlocked', [1])
    f.partial_program_address = page
    if reset:
        f.packet([6])
    else:
        f.packet([0xfe, 0x0d, 2, slot, *struct.pack('<5H', 4, 5, 6, 7, 201)])
    assert not f.ack() and not f.healthy()
    partial = [op for op in f.operations if op.get('partial_program')]
    assert len(partial) == 1 and partial[0]['address'] == page and partial[0]['opcode'] == 0x9a
    assert f.operations[-1] == partial[0]
    assert f.read('rom', page, 64) != before
    count = len(f.operations)
    f.call('_ak820_key_override_key')
    assert f.read('sfr', 0x82, 1) == [0]
    # Both setters call clear_keyboard before writing. Held positions
    # are blocked until release, even when programming fails.
    assert f.symbol('_actual_keyboard_report', 8) == [0] * 8
    if active:
        event(f, 1, False, 120)
    event(f, 5, False, 140)
    # Factory reset rewrites the keymap before reaching this page. Restore
    # only the synthetic input fixture directly in simulator ROM.
    if reset:
        for i in range(4):
            position(f, i + 1, 4 + i)
        position(f, 5, 0xe1)
    # Reload while the storage fault is latched must not repopulate triggers.
    f.call('_ak820_key_override_reload')
    for i in range(4):
        event(f, 5, True, 200 + i * 40)
        event(f, i + 1, True, 210 + i * 40)
        f.call('_ak820_key_override_key')
        assert f.read('sfr', 0x82, 1) == [0]
        event(f, i + 1, False, 220 + i * 40)
        event(f, 5, False, 230 + i * 40)
    assert f.symbol('_actual_keyboard_report', 8) == [0] * 8
    assert len(f.operations) == count
    # Model backend initialization and journal recovery, not a physical reboot.
    f.call('_eeprom_driver_init')
    assert f.healthy()
    f.call('_ak820_key_override_reload')
    if not reset:
        event(f, 5, True, 500)
        event(f, 1, True, 510)
        f.call('_ak820_key_override_key')
        assert f.read('sfr', 0x82, 1) == [9]
        event(f, 1, False, 520)
        event(f, 5, False, 530)
        assert f.symbol('_actual_keyboard_report', 8) == [0] * 8
    return dict(slot=slot, active=active, reset=reset, partial_target_program=True,
                no_ack_or_retry=True, fault_reload_disables_overrides=True,
                journal_reinitialized=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build-dir', 's51', 'output-dir'):
        parser.add_argument('--' + name, type=Path, required=True)
    a = parser.parse_args()
    a.output_dir.mkdir(parents=True, exist_ok=True)
    cases = []
    for name, run, args in (('pdf', preference, {'pdf': True}), ('oneshot', preference, {'pdf': False}),
                            ('combo', extension, {'alt': False}), ('alt-repeat', extension, {'alt': True}),
                            ('header-settings', header_settings, {})):
        for fault in (False, True):
            f = iap.Fixture(a.build_dir, a.s51, a.output_dir, name + ('-fault' if fault else ''), ie=0x80)
            try:
                result = run(f, fault=fault, **args)
                assert f.pending_post_status is None and f.read('sfr', 0xa8, 1) == [0x80]
            except BaseException:
                f.close()
                raise
            cases.append(f.finish(result))
    for duplicate in (False, True):
        f = iap.Fixture(a.build_dir, a.s51, a.output_dir, f'rgb-fault-{int(duplicate)}', ie=0x80)
        try:
            cases.append(f.finish(unrelated_save_fault(f, duplicate=duplicate)))
        except BaseException:
            f.close()
            raise
    for reset in (False, True):
        for slot in ((6, 7) if not reset else (6,)):
            for active in (False, True):
                name = f'shared-page-{("reset" if reset else "td" + str(slot))}-active-{int(active)}'
                f = iap.Fixture(a.build_dir, a.s51, a.output_dir, name, ie=0x80)
                try:
                    result = shared_page_fault(f, slot=slot, active=active, reset=reset)
                    assert f.pending_post_status is None and f.read('sfr', 0xa8, 1) == [0x80]
                    cases.append(f.finish(result))
                except BaseException:
                    f.close()
                    raise
    files = [Path(__file__), Path(iap.__file__), Path(iap.emitted.__file__), a.s51,
             a.build_dir / 'ajazz_ak820_vial.ihx', a.build_dir / 'ajazz_ak820_vial.map']
    report = {'pass': True, 'tests': cases,
              'sha256': [dict(name=p.name, digest=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files],
              'limits': 'C52 with modeled ROM status and storage effects. No hardware, real power cuts or timing.'}
    (a.output_dir / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'pass': True, 'tests': len(cases)}))


if __name__ == '__main__':
    main()
