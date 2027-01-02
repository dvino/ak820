"""Conservative, line-preserving outlined-helper tail-call experiment.

Inputs must already be authenticated against their linked image by short.modules;
entries must include all direct and proven computed entries. Startup and interrupt
reachability, and whole-image correspondence, are separate caller obligations.
"""
from dataclasses import replace
import re
import preserved
from link import short, require

# Reviewed census: module, containing function, helper, call line, return line.
SITES = (
    ('ak820_autoshift.asm', 'as_mark_time', '_ak820_outline_0010', 745, 746),
    ('quantum/keyboard.asm', 'last_matrix_activity_trigger', '_ak820_outline_0010', 737, 739),
    ('quantum/keyboard.asm', 'last_encoder_activity_trigger', '_ak820_outline_0010', 754, 756),
    ('keyboards/ajazz/ak820/ak820_rgb.asm', 'clear_reactive', '_ak820_outline_0094', 776, 778),
    ('keyboards/ajazz/ak820/ak820_rgb.asm', 'mark_dirty', '_ak820_outline_0094', 884, 886),
    ('ak820_tap_dance.asm', 'td_prepare', '_ak820_outline_0124', 985, 987),
    ('quantum/dynamic_keymap.asm', 'ak820_extension_address', '_ak820_outline_0137', 1142, 1143),
    ('quantum/dynamic_keymap.asm', 'decode_keycode', '_ak820_outline_0144', 2384, 2385),
    ('quantum/quantum.asm', 'get_record_keycode', '_ak820_outline_0144', 941, 942),
    ('keyboards/ajazz/ak820/ak820_rgb.asm', 'rgb_matrix_get_suspend_state', '_ak820_outline_0155', 1753, 1754),
    ('quantum/action_util.asm', 'ak820_gui_lock_is_active', '_ak820_outline_0155', 901, 902),
    ('quantum/action_util.asm', 'ak820_print_blocked', '_ak820_outline_0155', 1217, 1219),
    ('quantum/dynamic_keymap.asm', 'ak820_extension_valid', '_ak820_outline_0155', 1074, 1075),
    ('quantum/dynamic_keymap.asm', 'ak820_extension_valid', '_ak820_outline_0155', 1083, 1084),
    ('quantum/dynamic_keymap.asm', 'ak820_extension_valid', '_ak820_outline_0155', 1092, 1093),
    ('quantum/dynamic_keymap.asm', 'dynamic_keymap_macro_set_buffer', '_ak820_outline_0155', 2348, 2350),
    ('quantum/quantum.asm', 'pre_process_record_quantum', '_ak820_outline_0155', 1074, 1076),
    ('quantum/via.asm', 'via_eeprom_is_valid', '_ak820_outline_0155', 712, 714),
    ('ak820_indicators.asm', 'gui_pulse_reset', '_ak820_outline_0166', 613, 615),
    ('quantum/repeat_key.asm', 'repeat_key_cancel', '_ak820_outline_0166', 647, 649),
    ('quantum/dynamic_keymap.asm', 'ak820_extension_address', '_ak820_outline_0167', 1124, 1125),
    ('quantum/keymap_common.asm', 'ak820_keycode_at', '_ak820_outline_0187', 637, 638),
)
BODIES = {
    '_ak820_outline_0010': ('ec','f0','ed','a3','f0','ee','a3','f0','ef','a3','f0','22'),
    '_ak820_outline_0094': ('f0','e5f0','a3','f0','22'),
    '_ak820_outline_0124': ('e0','540f','4410','f0','22'),
    '_ak820_outline_0137': ('fd','8c82','8d83','22'),
    '_ak820_outline_0144': ('8c82','8d83','22'),
    '_ak820_outline_0155': ('e4','33','f582','22'),
    '_ak820_outline_0166': ('e4','f0','a3','f0','22'),
    '_ak820_outline_0167': ('8e82','8d83','22'),
    '_ak820_outline_0187': ('8c82','8f83','22'),
}
REMOVED = '; Offline outlined tail-call return removed.\n'


def _body(index, symbols, helper, entries, folded):
    require(helper in symbols, 'Missing helper ' + helper)
    pc = symbols[helper]
    affected = set()
    owner = folded.get(helper, helper)
    for expected in BODIES[helper]:
        require(pc in index, 'Missing helper instruction')
        _, _, row = index[pc]
        require(row.function == owner[1:] and row.area in ('CSEG', 'AK820LOW')
                and row.data.hex() == expected, 'Changed helper body: ' + helper)
        require(not any(a in entries for a in range(pc + 1, pc + len(row.data))),
                'Entry inside helper instruction')
        affected.add(pc)
        pc += len(row.data)
    return affected


def _source(row, source):
    text = source.split(';', 1)[0].strip().split(None, 1)
    require(bool(text) and text[0].lower() == row.opcode and
            re.sub(r'\s+', '', text[1] if len(text) > 1 else '') == row.operand,
            'Source/instruction mismatch')


def _check(modules, symbols, entries, final, folded=None):
    index = preserved._index(modules)
    result = []
    affected = set()
    for name, function, helper, line, ret_line in SITES:
        require(name in modules and line-1 in modules[name].instructions, 'Missing call site')
        mod = modules[name]
        row = mod.instructions[line-1]
        require(short.eligible(name) and not any(
            r.function == function and (r.opcode == 'jmp' or 'pc' in r.operand.lower())
            for r in mod.instructions.values()), 'Ineligible caller')
        require(row.function == function and row.area == 'CSEG' and row.operand == helper,
                'Changed site identity')
        _source(row, mod.source[line-1])
        if final:
            require((row.opcode == 'ljmp' and len(row.data) == 3 and row.data[0] == 2) or
                    (row.opcode == 'ajmp' and len(row.data) == 2 and row.data[0] & 31 == 1),
                    'Expected tail jump')
        else:
            require(row.opcode == 'lcall' and len(row.data) == 3 and row.data[0] == 0x12,
                    'Expected long call')
        require(short.edge(row) == short.resolve(mod, function, helper, symbols) == symbols.get(helper),
                'Wrong helper target')
        require(not any(a in entries for a in range(row.address+1, row.address+len(row.data))),
                'Side entry into call')
        if final:
            require(ret_line-1 not in mod.instructions and mod.source[ret_line-1] == REMOVED,
                    'Removed return reappeared')
        else:
            require(ret_line-1 in mod.instructions, 'Missing return')
            ret = mod.instructions[ret_line-1]
            _source(ret, mod.source[ret_line-1])
            require(ret.function == function and ret.area == row.area and ret.opcode == 'ret' and
                    ret.operand == '' and ret.data == b'\x22' and
                    ret.address == row.address + len(row.data), 'Changed immediate return')
            require(not any(i in mod.instructions for i in range(line, ret_line-1)), 'Intervening instruction')
            require(ret.address not in entries, 'Side entry into removed return')
            affected.add(ret.address)
        affected.add(row.address)
        affected.update(_body(index, symbols, helper, entries, folded or {}))
        result.append(dict(module=name, function=function, helper=helper, line=line, ret_line=ret_line))
    return result, affected


def apply(modules, symbols, entries):
    edits, _ = _check(modules, symbols, entries, False)
    for edit in edits:
        mod = modules[edit['module']]
        line, ret_line = edit['line']-1, edit['ret_line']-1
        row = mod.instructions[line]
        mod.source[line] = re.sub(r'(?i)\blcall\b', 'ljmp', mod.source[line], count=1)
        mod.instructions[line] = replace(row, opcode='ljmp', data=b'\x02'+row.data[1:])
        mod.source[ret_line] = REMOVED
        del mod.instructions[ret_line]
    return edits


def verify(modules, symbols, entries, edits, folded=None):
    expected, affected = _check(modules, symbols, entries, True, folded)
    require(edits == expected, 'Changed tail-call manifest')
    return affected
