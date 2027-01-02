"""Main 8051 firmware inserted into verified SDCC assembly before relaxation.

Each source names one module and the SHA-256 of both its input and output.
An @replace pair gives the one-based starting line and the number of input
lines replaced. This permits additions without changing unrelated sections,
the original call graph inputs or interrupt handlers.
"""
from hashlib import sha256
from pathlib import Path
import re

import ak820_shortcalls as short


HERE = Path(__file__).resolve().parent
MODULES = (
    'ak820_autoshift.asm',
    'ak820_board.asm',
    'ak820_combo.asm',
    'ak820_dynamic_macro.asm',
    'ak820_indicators.asm',
    'ak820_key_override.asm',
    'ak820_leader.asm',
    'ak820_macro.asm',
    'ak820_nvm.asm',
    'ak820_os_indicators.asm',
    'ak820_settings.asm',
    'ak820_tap_dance.asm',
    'ak820_tapping.asm',
    'ak820_vial_actions.asm',
    'keyboards/ajazz/ak820/ak820_rgb.asm',
    'protocol/ch555/usb_ak820.asm',
    'protocol/host.asm',
    'quantum/action.asm',
    'quantum/action_layer.asm',
    'quantum/action_util.asm',
    'quantum/caps_word.asm',
    'quantum/dynamic_keymap.asm',
    'quantum/keymap_introspection.asm',
    'quantum/process_keycode/process_caps_word.asm',
    'quantum/process_keycode/process_grave_esc.asm',
    'quantum/process_keycode/process_repeat_key.asm',
    'quantum/process_keycode/process_rgb.asm',
    'quantum/quantum.asm',
    'quantum/repeat_key.asm',
    'quantum/via.asm',
    'quantum/vial.asm',
    'quantum/vialrgb.asm',
)
SOURCES = tuple('main_8051/' + Path(module).stem + '.inc' for module in MODULES)

MAIN_INPUTS = (
    'ak820_main_layout.py', 'ak820_register_recipe.json', 'ak820_storage_recipe.json',
    'ak820_compact.py', 'ak820_compact_recipe.json', 'ak820_vial_actions.inc',
    'ak820_main_asm.py', 'ak820_frozen_order.py', 'ak820_frozen_order.json', *SOURCES,
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def project(module, original, source):
    rows = source.splitlines(keepends=True)
    require(len(rows) >= 5 and rows[0] == f'; @module {module}\n' and
            rows[1] == f'; @before {sha256(original).hexdigest()}\n',
            'Changed assembly input or wrong module: ' + module)
    lines = original.decode('utf-8').splitlines(keepends=True)
    out = []
    pos = 0
    count = 0
    for row in rows[3:]:
        if not row.startswith('; @'):
            require(count != 0, 'Unanchored assembly: ' + module)
            out.append(row)
            continue
        anchor = re.fullmatch(r'; @replace ([1-9]\d*) (0|[1-9]\d*)\n', row)
        require(anchor is not None, 'Invalid assembly range: ' + module)
        first = int(anchor[1]) - 1
        end = first + int(anchor[2])
        require(pos <= first <= end <= len(lines), 'Overlapping or invalid assembly range: ' + module)
        out.extend(lines[pos:first])
        pos = end
        count += 1
    out.extend(lines[pos:])
    result = ''.join(out).encode('utf-8')
    require(count and original != result and rows[2] == f'; @after {sha256(result).hexdigest()}\n',
            'Changed assembly output: ' + module)
    return result


def apply(source, target):
    """Apply the complete main source inventory to a fresh copy."""
    expected = {HERE / name for name in SOURCES}
    require(len(expected) == len(MODULES) and
            set((HERE / 'main_8051').iterdir()) == expected and
            all(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(HERE) for p in expected),
            'Changed main assembly inventory')
    short.write_tree(source, target, [])
    for module, name in zip(MODULES, SOURCES, strict=True):
        dst = target / module
        require(dst.is_file() and not dst.is_symlink() and dst.resolve().is_relative_to(target.resolve()),
                'Missing or unsafe assembly target: ' + module)
        result = project(module, dst.read_bytes(), (HERE / name).read_bytes().decode('utf-8'))
        dst.write_bytes(result)

def cache_check(slots=128, layers=6, base=0xd700, offset=0x40, pages=96):
    """Compare the RR/RR/XRL tag with division and remainder for every valid offset."""
    checked = 0
    for layer in range(1, layers):
        for slot in range(slots):
            logical = offset + 2 * (layer * slots + slot)
            high, low = divmod(base + logical, 256)
            require((logical & 63) < 63 and high == 0xdc + (low < 0x40) - (5 - layer),
                    'Key word crosses a page or has the wrong bank')
            require(high != 0, 'Invalid empty cache sentinel')
            for page in range(pages):
                rotated = (page >> 2) | ((page & 3) << 6)
                tag = ((rotated ^ (low & 0xc0)) + 0xd7) & 255
                require((tag == high) == (logical // 64 == page), 'Incorrect cache tag')
                checked += 1
    return checked


def verify(image, keyboard=None):
    """Bind the final link to the public board geometry, cache and parameter layout."""
    from ak820_shortcalls import ihx_bytes
    if keyboard is None:
        keyboard = HERE.parent / 'keyboards/ajazz/ak820'
    text = '\n'.join((keyboard / name).read_text()
                     for name in ('config.h', 'ak820_nvm.h', 'ak820_board.h'))
    symbols = image.with_suffix('.map').read_text()

    def define(name):
        hits = re.findall(rf'^#define[ \t]+{name}[ \t]+(.+)$', text, re.MULTILINE)
        require(len(hits) == 1, 'Expected one ' + name)
        return hits[0].strip()

    def address(label, owner, space='D:'):
        pattern = rf'^{space}[ \t]+([0-9A-Fa-f]+)[ \t]+_{label}[ \t]+{owner}[ \t]*$'
        hits = re.findall(pattern, symbols, re.MULTILINE)
        require(len(hits) == 1, 'Missing or duplicate symbol ' + label)
        return int(hits[0], 16)

    fields = dict(MATRIX_ROWS=16, MATRIX_COLS=8, DYNAMIC_KEYMAP_LAYER_COUNT=6,
                  DYNAMIC_KEYMAP_EEPROM_ADDR=0x40, AK820_NVM_BASE=0xd700,
                  AK820_NVM_SIZE=0x1800, AK820_FLASH_PAGE=64, RGB_MATRIX_LED_COUNT=82,
                  AK820_LED_DMA_ADDRESS=0x200, AK820_LED_DMA_BYTES=512)
    for name, value in fields.items():
        require(int(define(name).rstrip('Uu'), 0) == value, 'Changed board geometry ' + name)
    mapping = define('AK820_RGB_SLOT_MAP')
    require(mapping.startswith('{') and mapping.endswith('}'), 'Expected literal LED slot map')
    slots = [int(value.strip(), 0) for value in mapping[1:-1].split(',')]
    require(len(slots) == len(set(slots)) == 82 and min(slots) >= 0 and max(slots) < 128
            and not set(slots).intersection((0x11c//4, 0x13c//4)), 'Invalid LED slot or indicator overlap')
    code = ihx_bytes(image)
    start = address('ak820_rgb_slots', 'ak820_board', 'C:')
    require([code[start+i] for i in range(len(slots))] == slots, 'Linked LED slot map differs')
    require(address('ak820_led_dma', 'ak820_board', '') == 0x200, 'Moved LED DMA buffer')
    first = address('default_layer_state', 'action_layer')
    require(first + 1 == address('layer_state', 'action_layer'), 'Layer states are not adjacent')
    page = address('page_data', 'ak820_nvm')
    require(page + 64 == address('cached_page', 'ak820_nvm'), 'Changed NVM page layout')
    params = {}
    for symbol, owner, count in (('ak820_set_slot_rgb', 'ak820_board', 3),
                                 ('ak820_rgb_set_color', 'ak820_board', 3),
                                 ('ak820_rgb_set_color_all', 'ak820_board', 2),
                                 ('rgb_matrix_set_color_all', 'vialrgb', 2)):
        values = [address(f'{symbol}_PARM_{n}', owner) for n in range(2, 2+count)]
        require(values == list(range(values[0], values[0]+count)), 'Nonconsecutive parameters ' + symbol)
        params[symbol] = values
    def allocation(module, label, size):
        listing = (image.parent / 'dce' / (module + '.rst')).read_text(encoding='utf-8')
        rows = re.findall(rf'^[ \t]*([0-9A-F]{{6}})[ \t]+\d+[ \t]+_{re.escape(label)}::?\n'
                          rf'[ \t]*\1[ \t]+\d+[ \t]+\.ds[ \t]+{size}[ \t]*$', listing, re.MULTILINE)
        require(len(rows) == 1, 'Wrong XDATA allocation for ' + label)
        return int(rows[0], 16)

    # Owner and macro exchange code advance only the low address byte.
    td = allocation('ak820_tap_dance', 'td_slots', 32)
    require(td == 0x7c4, 'Moved or split Tap Dance array')
    event = allocation('quantum/action', 'action_exec_PARM_1', 6)
    record = allocation('quantum/action', 'action_exec_record_10001_726', 9)
    frame = allocation('quantum/vial', 'vial_keycode_event_dummy_event_30000_741', 15)
    require(event == address('action_exec_PARM_1', 'action') == 0xa36 and record == event + 6
            and frame == 0xcdd and frame == address('g_vial_magic_keycode_override', 'vial') + 2
            and all((base & 255) + 15 <= 256 for base in (event, frame)),
            'Invalid macro event or record layout')
    require(address('ak820_direct_state', 'vialrgb') == 0xf9a and
            allocation('quantum/vialrgb', 'direct_coverage', 1) == 0xf9b,
            'Direct state storage moved')
    require(allocation('quantum/vialrgb', 'ak820_sc_last', 1) == 0xf9c and
            allocation('quantum/action_util', 'weak_mods', 1) ==
            address('ak820_weak_state', 'action_util') == 0xfaf,
            'Space Cadet interruption or weak modifier storage moved')
    require(allocation('quantum/vialrgb', 'ak820_osm_slots', 45) == 0xf66 and
            allocation('quantum/vialrgb', 'ak820_tt_history', 7) == 0xf93,
            'Generated holds or synchronous One Shot scratch area moved')
    owners = {'ak820_osl_previous': 0xf60, 'ak820_combo_owner': 0xf62, 'ak820_osm_previous': 0xf63,
              'ak820_osm_slots': 0xf66, 'ak820_tt_history': 0xf93}
    for label, expected in owners.items():
        require(address(label, 'vialrgb') == expected, 'Changed action state layout ' + label)
    # Allocate the report length before the pool. Releasing a remapped
    # consumer or mouse key can send another report before this length's last use.
    length = address('send_keyboard_report_report_byt', 'vialrgb')
    require(length == 0xcec == frame + 15 and params['rgb_matrix_set_color_all'][0] == length + 1,
            'Keyboard report length aliases the temporary pool')
    return dict(report_length=length, td_slots=td, macro_frame=frame, owners=owners,
                default_layer_state=first, page_data=page, slots=slots, parameters=params,
                cache_comparisons=cache_check())
