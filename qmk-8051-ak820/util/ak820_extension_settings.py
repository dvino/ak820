"""Strict offline codec for schema 0x082004 compact module storage."""
import binascii
import json
import struct

SCHEMA = 0x082004
SETTINGS_ADDR = 0x780
# Each tuple gives the record offset, width, minimum, maximum and default.
# Historical layouts remain available for decoding offline files.
LEGACY_FIELDS = {1: (5, 1, 0, 15, 0), 2: (6, 2, 1, 1000, 40),
                 4: (14, 2, 1, 1000, 175), 7: (8, 2, 1, 1000, 200),
                 18: (10, 2, 0, 100, 0), 19: (12, 2, 0, 100, 80)}
V2_FIELDS = {**LEGACY_FIELDS, 3: (16, 1, 0, 29, 1), 6: (18, 2, 0, 30000, 0),
             22: (17, 1, 0, 1, 0)}
# In v3 the last two selectors share the record but use a private command.
# Leader's default is read from the exact image marker.
FIELDS = {1: (5, 1, 0, 15, 0), 2: (6, 2, 0, 10000, 40),
          3: (16, 1, 0, 127, 0), 4: (14, 2, 0, 1000, 175),
          6: (18, 2, 0, 60000, 0), 7: (8, 2, 0, 10000, 200),
          18: (10, 2, 0, 1000, 0), 19: (12, 2, 0, 1000, 80),
          22: (17, 1, 0, 1, 1), 23: (20, 2, 1, 1000, None)}
PRIVATE_SETTINGS = (22, 23)

# v4 keys are strings so the public and board-private IDs cannot collide.
V4_FIELDS = {str(k): v for k, v in FIELDS.items() if k not in PRIVATE_SETTINGS}
V4_FIELDS.update({'ak820_22': FIELDS[22], 'ak820_23': FIELDS[23],
                  '5': (22, 1, 0, 50, 5), '6': (18, 2, 0, 60000, 5000),
                  '20': (23, 1, 0, 100, 5), '25': (25, 2, 0, 10000, 200),
                  '27': (27, 2, 0, 10000, 0), '21': (29, 2, 0, 1023, 0)})
for _i, (_high, _default) in enumerate(zip(
        (10000, 10000, 1000, 1000, 1000, 10000, 10000, 1000, 1000),
        (10, 20, 8, 10, 30, 10, 80, 8, 40))):
    V4_FIELDS[str(9 + _i)] = (32 + 2 * _i, 2, 0, _high, _default)
V4_BITS = {'22': 0, '23': 1, '24': 2, '26': 3}
V4_HEADER = ('ak820_24', 'ak820_25')


def setting_prefix(qsid, version):
    if version == 4:
        key = str(qsid)
        require(key in V4_FIELDS or key in V4_BITS or key in V4_HEADER, 'Unknown settings ID for exact image')
        return 0xfd if key.startswith('ak820_') else 0xfe
    require(type(qsid) is int and qsid in fields_for(version), 'Unknown settings ID for exact image')
    return 0xfd if version == 3 and qsid in PRIVATE_SETTINGS else 0xfe


def fields_for(version):
    require(type(version) is int and version in (1, 2, 3), 'Unknown settings version')
    return (LEGACY_FIELDS, V2_FIELDS, FIELDS)[version - 1]


def leader_default(value):
    require(type(value) is int and 1 <= value <= 1000, 'Missing or invalid exact-image Leader default')
    return value

def require(ok, message):
    if not ok:
        raise ValueError(message)


def field_value(qsid, value, *, version=2):
    if version == 4:
        key = str(qsid)
        require(key in V4_FIELDS or key in V4_BITS or key in V4_HEADER, 'Unknown settings ID')
        if key in V4_HEADER:
            require(type(value) is int and value in ((1, 2, 4, 8, 16, 32) if key == 'ak820_24' else (0, 1)), 'Settings value out of range')
            return bytes((value,))
        if key in V4_BITS:
            require(type(value) is int and value in (0, 1), 'Settings value out of range')
            return bytes((value,))
        _, width, low, high, _ = V4_FIELDS[key]
        require(type(value) is int and low <= value <= high, 'Settings value out of range')
        return value.to_bytes(4 if key == '21' else width, 'little')
    fields = fields_for(version)
    require(type(qsid) is int and qsid in fields, 'Unknown settings ID')
    _, width, low, high, _ = fields[qsid]
    require(type(value) is int and low <= value <= high and (qsid != 3 or version == 3 or not value & ~0x1d), 'Settings value out of range')
    return value.to_bytes(width, 'little')


def settings_record(values=None, *, version=2, default_leader=None):
    if version == 4:
        if values is None:
            values = {k: (leader_default(default_leader) if k == 'ak820_23' else f[4]) for k, f in V4_FIELDS.items()}
            values.update({k: 0 for k in V4_BITS})
        require(type(values) is dict and set(values) == set(V4_FIELDS) | set(V4_BITS), 'Missing or unknown settings field')
        raw = bytearray(b'QS\x04\x2d\xff' + bytes(47))
        for k, (offset, width, _, _, _) in V4_FIELDS.items():
            raw[offset:offset+width] = field_value(k, values[k], version=4)[:width]
        for k, bit in V4_BITS.items():
            raw[24] |= field_value(k, values[k], version=4)[0] << bit
        raw[50:52] = binascii.crc_hqx(raw[:50], 0xffff).to_bytes(2, 'little')
        return bytes(raw)
    fields = fields_for(version)
    if values is None:
        values = {str(i): (leader_default(default_leader) if i == 23 else f[4]) for i, f in fields.items()}
    require(isinstance(values, dict) and set(values) == {str(i) for i in fields}, 'Missing or unknown settings field')
    raw = bytearray((b'QS\x01\x0b\x3f', b'QS\x02\x0f\x7f', b'QS\x03\x11\xff')[version - 1] + bytes(19))
    for qsid, (offset, width, _, _, _) in fields.items():
        raw[offset:offset+width] = field_value(qsid, values[str(qsid)], version=version)
    raw[22:] = binascii.crc_hqx(raw[:22], 0xFFFF).to_bytes(2, 'little')
    return bytes(raw)


def settings_slice(version):
    if version == 4:
        return slice(SETTINGS_ADDR, SETTINGS_ADDR + 52)
    require(version in (1, 2, 3), 'Unknown settings version')
    return slice(0x6a8, 0x6c0)


def header_settings(nvm):
    values = {'ak820_24': nvm[3], 'ak820_25': (nvm[5] >> 2) & 1}
    for key, value in values.items():
        field_value(key, value, version=4)
    return values


def update_header(nvm, key, value):
    require(key in V4_HEADER, 'Unknown header setting')
    field_value(key, value, version=4)
    if key == 'ak820_24':
        nvm[3] = value
    else:
        nvm[5] = (nvm[5] & ~4) | (value << 2)


def reapply_setting(qsid, version):
    # Reapply saved state after a volatile DF or language change. Only
    # a v2 full form save reapplies an unchanged Auto Shift setting.
    if version == 4:
        return qsid == 'ak820_22' or qsid in V4_HEADER
    return qsid == 22 or (version == 2 and qsid == 3)


def normalize_settings(values, *, version=2, source_version=None, default_leader=None):
    require(type(values) is dict, 'Invalid settings fields')
    if version == 4:
        require(source_version in (None, 4), 'Settings migration to v4 is forbidden')
        header = {k: values[k] for k in V4_HEADER if k in values}
        require(not header or len(header) == len(V4_HEADER), 'Missing header setting')
        for k, value in header.items():
            field_value(k, value, version=4)
        settings_record({k: v for k, v in values.items() if k not in V4_HEADER}, version=4)
        return dict(values)
    require(source_version != 4, 'Settings downgrade is forbidden')
    if source_version is None:
        source_version = next((v for v in (1, 2, 3) if set(values) == {str(i) for i in fields_for(v)}), None)
    settings_record(values, version=source_version)
    fields = fields_for(version)
    require(source_version <= version, 'Settings record downgrade is forbidden')
    return {str(i): values[str(i)] if str(i) in values else (leader_default(default_leader) if i == 23 else f[4]) for i, f in fields.items()}


def decode_settings(raw, *, version=None, default_leader=None):
    require(type(raw) is bytes and len(raw) in (24, 52), 'Settings record requires 24 or 52 bytes')
    if len(raw) == 52:
        if raw in (bytes(52), b'\xff' * 52):
            raw = settings_record(version=4, default_leader=default_leader)
        require(version in (None, 4), 'Settings migration from v4 is forbidden')
        require(raw[:5] == b'QS\x04\x2d\xff', 'Invalid v4 settings header')
        values = {k: int.from_bytes(raw[o:o+w], 'little') for k, (o,w,*_) in V4_FIELDS.items()}
        values.update({k: (raw[24] >> bit) & 1 for k, bit in V4_BITS.items()})
        require(raw == settings_record(values, version=4), 'Invalid settings header, reserved bytes or CRC')
        return values
    require(version != 4, 'Settings migration to v4 is forbidden')
    if raw in (bytes(24), b'\xff'*24):
        raw = settings_record(version=version or 2, default_leader=default_leader)
    source = raw[2]
    fields = fields_for(source)
    values = {str(i): int.from_bytes(raw[o:o+w], 'little') for i, (o,w,*_) in fields.items()}
    require(raw == settings_record(values, version=source), 'Invalid settings header, reserved bytes or CRC')
    return normalize_settings(values, version=version, source_version=source, default_leader=default_leader) if version is not None else values


def slot_offset(kind, index):
    require(kind in ('tap_dance', 'key_overrides'), 'Unknown extension kind')
    require(type(index) is int and 0 <= index < 8, 'Invalid extension index')
    return (0x6C4 if kind == 'tap_dance' else 0x718) + index * 10


def alt_repeat_slice(index):
    require(type(index) is int and 0 <= index < 8, 'Invalid Alt Repeat index')
    offset = 0x7c0 + 6 * index
    return slice(offset, offset + 6)


def output_valid(value, modifiers=True):
    return value == 0 or (0 <= value < 0x2000 and (
        4 <= (value & 255) <= 0xA4 or
        ((value & 255) == 0 and value >> 8 != 16) or
        (0xE0 <= (value & 255) <= 0xE7 and (modifiers or value >> 8 != 16))))


def beta1_generated_output_valid(code):
    """The original v0.7.0-beta.1 output set, retained for identity checks."""
    return (output_valid(code) or (0 <= code < 0x2000 and code >> 8 != 16 and
            (0xA5 <= (code & 255) <= 0xC2 or 0xCD <= (code & 255) <= 0xDF))
            or 0x5000 <= code < 0x50C0 or (0x5200 <= code < 0x5280 and (code & 31) < 6)
            or 0x7000 <= code <= 0x7010 or 0x7014 <= code <= 0x701D
            or 0x7700 <= code <= 0x770F or 0x7820 <= code <= 0x782D
            or 0x7C10 <= code <= 0x7C15 or 0x7C53 <= code <= 0x7C57
            or 0x7C5A <= code <= 0x7C5F or 0x7C70 <= code <= 0x7C73
            or 0x7C79 <= code <= 0x7C7B)


def generated_output_valid(code):
    """Combo and Tap Dance share the main image's dispatch table."""
    return (beta1_generated_output_valid(code) or 0x5280 <= code <= 0x5285
            or (0x52A0 <= code <= 0x52BF and (code & 15) != 0)
            or 0x52C0 <= code <= 0x52C5 or 0x52E0 <= code <= 0x52E5
            or 0x7011 <= code <= 0x7013 or 0x7020 <= code <= 0x7022
            or 0x7C18 <= code <= 0x7C1E or 0x7C50 <= code <= 0x7C52
            or 0x7800 <= code <= 0x7806 or 0x7E00 <= code <= 0x7E02
            or code in (0x7C16, 0x7C58, 0x7C77, 0x7C78))


def override_replacement_valid(value):
    return (output_valid(value, False) or
            (0 <= value < 0x2000 and value >> 8 != 16 and
             (0xA5 <= (value & 255) <= 0xC2 or 0xCD <= (value & 255) <= 0xDF)))


def validate_entry(kind, raw):
    require(type(raw) is bytes and len(raw) == 10, 'Extension entry requires ten bytes')
    require(kind in ('tap_dance', 'key_overrides'), 'Unknown extension kind')
    if kind == 'tap_dance':
        *outputs, term = struct.unpack('<5H', raw)
        require(all(generated_output_valid(v) for v in outputs) and term <= 32767, 'Invalid Tap Dance output or term')
    elif raw != bytes(10):
        trigger, replacement, layers, mods, negative, suppressed, options = struct.unpack('<HHHBBBB', raw)
        require((trigger == 0 or 4 <= trigger <= 0xC2 or 0xCD <= trigger <= 0xDF)
                and override_replacement_valid(replacement)
                and not options & 0x40, 'Invalid Key Override entry')
    return raw


def from_nvm(nvm, *, version=None, default_leader=None):
    require(version in (None, 4), 'Extension schema requires settings v4')
    require(len(nvm) == 0x1800 and nvm[37:40] == SCHEMA.to_bytes(3, 'little'), 'Extension schema differs')
    values = decode_settings(bytes(nvm[SETTINGS_ADDR:SETTINGS_ADDR+52]), version=version, default_leader=default_leader)
    values.update(header_settings(nvm))
    result = {'version': 1, 'qmk_settings': values}
    for kind in ('tap_dance', 'key_overrides'):
        result[kind] = [validate_entry(kind, bytes(nvm[slot_offset(kind,i):slot_offset(kind,i)+10])).hex() for i in range(8)]
    result['alt_repeat_keys'] = [validate_alt_repeat(bytes(nvm[alt_repeat_slice(i)])).hex() for i in range(8)]
    return result


def validate_alt_repeat(raw):
    require(type(raw) is bytes and len(raw) == 6, 'Alt Repeat entry requires six bytes')
    key, alternate, mods, options = struct.unpack('<HHBB', raw)
    require(not options & 0xf0 and all(
        code == 0 or code < 0x5000 and 4 <= (code & 255) <= 0xa4 or
        code < 0x2000 and code >> 8 != 16 and
        (0xa5 <= (code & 255) <= 0xc2 or 0xcd <= (code & 255) <= 0xdf)
        for code in (key, alternate)), 'Invalid Alt Repeat entry')
    return raw


def validate_json(value):
    require(type(value) is dict and set(value) == {'version', 'qmk_settings', 'tap_dance', 'key_overrides', 'alt_repeat_keys'}
            and type(value['version']) is int and value['version'] == 1, 'Unknown extension JSON fields/version')
    require(type(value['qmk_settings']) is dict, 'Invalid settings fields')
    require(all(key in value['qmk_settings'] for key in V4_HEADER), 'Missing header setting')
    normalize_settings(value['qmk_settings'], version=4)
    for kind in ('tap_dance', 'key_overrides'):
        require(type(value[kind]) is list and len(value[kind]) == 8, 'Extension requires eight entries')
        for entry in value[kind]:
            require(type(entry) is str and len(entry) == 20, 'Invalid entry hex')
            require(validate_entry(kind, bytes.fromhex(entry)).hex() == entry, 'Noncanonical entry hex')
    require(type(value['alt_repeat_keys']) is list and len(value['alt_repeat_keys']) == 8, 'Alt Repeat requires eight entries')
    for entry in value['alt_repeat_keys']:
        require(type(entry) is str and len(entry) == 12, 'Invalid Alt Repeat hex')
        require(validate_alt_repeat(bytes.fromhex(entry)).hex() == entry, 'Noncanonical entry hex')
    return value


def loads(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON field')
            result[key] = value
        return result
    return validate_json(json.loads(raw, object_pairs_hook=pairs))
