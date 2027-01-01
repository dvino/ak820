#!/usr/bin/env python3
"""Build a conservative XSEG interference graph for one exact AK820 main image."""
from collections import defaultdict
import hashlib
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'audits/ak820-ralloc-20270101'))
sys.path.insert(0, str(ROOT / 'audits/ak820-asm-20270101'))
from rgb_usb import verify
from survey import short, require, load_json, sha
from experiment import QMK, IMAGE, config, canonical, runtime, xdata

PARENT = 'b783d63e1aa90b15598f4071be77895f7a3610fea2ce7768e575735118ed5c1d'
LIMIT = 0x1000
BASE = 0x440
# These have function-local SDCC names but must survive a return or are
# special locations required by the callback/guard contracts.
# The first two flash locals also align both 246-byte RGB frames without padding.
PRIVATE = ('_ak820_macro_write_end_', '_flash_operation_address_', '_flash_operation_before_',
           '_flash_operation_previous_ie_', '_bootloader_jump_saved_ie_', '_generate_tick_event_last_tick_', '_matrix_task_matrix_previous_', '_matrix_task_last_tick_',
           '_send_keyboard_report_last_report_', '_dynamic_keymap_macro_send_sending_',
           '_led_task_last_led_status_', '_get_u8_str_last_num_', '_get_u16_str_last_num_',
           '_process_rgb_action_', '_process_grave_esc_shifted_')
SYMBOL = re.compile(r'(?<!\w)_\w+')
PROTECTED = {'ak820_board.asm', 'ak820_timer.asm', 'protocol/ch555/usb_ak820.asm'}


def storage(tree):
    """Match every allocated byte to its module, symbol and assembler line."""
    result = {}
    for path in sorted(tree.rglob('*.rst')):
        name = path.relative_to(tree).with_suffix('.asm').as_posix()
        section = ''
        for line in path.read_text().splitlines():
            if match := re.search(r'\.area\s+(\w+)', line[34:]):
                section = match[1]
            if section not in ('XSEG', 'XISEG'):
                continue
            if match := re.fullmatch(r'      ([0-9A-F]{6})\s+(\d+)\s+(_\w+)::?\s*', line):
                pos, number, label = int(match[1], 16), int(match[2]), match[3]
            if match := re.match(r'      ([0-9A-F]{6})\s+(\d+)\s+\.ds\s+(\d+)', line):
                require(pos == int(match[1],16) and number+1 == int(match[2]) and pos not in result, 'Raw allocation')
                kind = 'initialized' if section == 'XISEG' else 'state'
                if section == 'XSEG':
                    if '_PARM_' in label:
                        kind = 'parameter'
                    elif re.search(r'_\d+_\d+$', label):
                        kind = 'local'
                result[pos] = dict(address=pos, size=int(match[3]), kind=kind, symbol=label, module=name, line=number)
    end = BASE
    lookup = {}
    for address, item in sorted(result.items()):
        require(address == end and item['size'] > 0, 'Non-contiguous XDATA')
        end += item['size']
        for byte in range(address, end):
            lookup[byte] = address
    require(end == BASE + 3005, 'Wrong parent XRAM')
    return result, lookup


def dispatch(build, units):
    """Use the stack checker's range proofs to decode every indirect target."""
    sys.path.insert(0,str(QMK/'tests/ak820_stack'))
    import analyze
    instructions, _, code, identity = analyze.load(build)
    analyzer = analyze.Analyzer(instructions, code, identity['compact_callback_spills'])
    rows = {r.address: (name + ':' + r.function, r) for name,u in units.items() for r in u.instructions.values()}
    tables = []
    for pc, (source, row) in sorted(rows.items()):
        if row.opcode != 'jmp':
            continue
        if source == 'ak820_board.asm:ak820_led_irq':
            at, count, decoder = pc-8, 16, analyzer.masked_bit_dispatch
        elif source == 'protocol/ch555/usb_ak820.asm:control_setup':
            at, count, decoder = pc-29, 13, analyzer.split_dispatch
        else:
            require(source=='quantum/vial.asm:vial_handle_cmd', 'Unrecognized jump')
            at, count, decoder = pc-19, (15 if len(tables)==2 else 10), analyzer.register_dispatch
        targets = decoder(at)
        require(targets and len(targets)==count and all(t in rows for t in targets), 'Unknown computed edge')
        tables.append(dict(pc=pc, function=source, guard=at, decoder=decoder.__name__,
                           targets=[[target,rows[target][0]] for target in targets]))
    require(len(tables)==4, 'Incomplete jump coverage')
    return tables


def unoutlined(build, objects, exceptions, refs):
    """Reject pointers passed in DPTR, even if a later outline hides the call.

    Restrict this to the inspected SDCC emission, before tail and helper
    sharing. Every direct reference must lead straight to a byte access.
    No branch, call, register copy from DPTR or other use may intervene.
    """
    raw = build/'dce-input'
    digest = hashlib.sha256(canonical(short.source_snapshot(raw))).hexdigest()
    require(digest=='bcb6dafd255d6e552711169d79c9f4413aecfb6dab701749cbedbbcb7f1a703a',
            'Review new pre-outline declarations and lifetimes')
    index = {r['symbol']:a for a,r in objects.items() if r['kind'] in ('local','parameter')}
    usage = defaultdict(list)
    for path in sorted(raw.rglob('*.asm')):
        module = path.relative_to(raw).as_posix()
        owner = ''
        lines = []
        for number,line in enumerate(path.read_text().splitlines(),1):
            if m:=re.match(r';\s*function\s+(\w+)\s*$',line):
                owner = module+':'+m[1]
            text = ''.join(line.partition(';')[0].split())
            if text and not text.startswith('.') and not text.endswith(':'):
                lines.append((number,owner,text))
        for i,(number,owner,text) in enumerate(lines):
            for symbol in SYMBOL.findall(text):
                if symbol not in index:
                    continue
                addr = index[symbol]
                usage[addr].append([owner,number,text])
                refs[addr].add(owner)
                if not re.fullmatch(r'movdptr,#\(?'+symbol+r'(?:\+0x[0-9a-fA-F]+)?\)?', text):
                    exceptions[addr].add('raw-address')
                    continue
                for _, other, ins in lines[i+1:i+16]:
                    if owner!=other:
                        exceptions[addr].add('uncertain-use')
                        break
                    if ins in ('movxa,@dptr','movx@dptr,a'):
                        if len(usage[addr])==1 and objects[addr]['kind']=='local' and ins!='movx@dptr,a':
                            exceptions[addr].add('initial-read')
                        break
                    if not re.fullmatch(r'(?:mov|add|subb|orl|xrl|anl|addc)a,(?:r[0-7]|b|#[^,]+)|clra|rlca|clrc|inca|pushar[0-7]|movc,_\w+',ins):
                        exceptions[addr].add('indirect-use')
                        break
                else:
                    exceptions[addr].add('uncertain-use')
    for addr,item in objects.items():
        key = item['symbol']
        if item['kind'] not in ('local','parameter'):
            continue
        if not usage[addr]:
            exceptions[addr].add('no-preimage')
        if item['kind']=='local':
            names = {r[0] for r in usage[addr]}
            if len(names)!=1 or not key.startswith('_'+next(iter(names)).split(':')[-1]+'_'):
                exceptions[addr].add('uncertain-local')
        item['preimage'] = usage[addr]


def calls(units, roots, tables):
    graph = defaultdict(set)
    pc, owners = {}, {}
    irq = set().union(*(set(v['reachable']) for k,v in roots.items() if k != '_main'))
    live = irq | set(roots['_main']['reachable'])
    for name, module in units.items():
        for i, row in module.instructions.items():
            address = row.address
            require(address not in pc, 'Overlapping instruction')
            pc[address] = row
            owners[address] = name + ':' + row.function
            graph[owners[address]]
    require(live <= pc.keys(), 'Unlisted machine code')
    indirect = []
    for address, row in pc.items():
        if row.area not in ('CSEG','AK820LOW'):
            continue
        source = owners[address]
        if row.opcode == 'jmp':
            indirect.append((address, source))
        edge = short.edge(row)
        if edge is not None:
            require(edge in owners or address not in live, 'Unknown direct edge')
            if edge in owners and owners[edge] != source:
                graph[source].add(owners[edge])
        if row.opcode not in ('ret','reti','jmp','sjmp','ljmp','ajmp'):
            following = address + len(row.data)
            require(following in owners or address not in live, 'Unknown fallthrough')
            if following in owners and owners[following] != source:
                graph[source].add(owners[following])
    require(sorted(indirect)==[(t['pc'],t['function']) for t in tables], 'Unknown indirect edge')
    for t in tables:
        graph[t['function']].update(owner for _,owner in t['targets'] if owner!=t['function'])
    reachable = {}
    for start in graph:
        pending, seen = [start], set()
        while pending:
            node = pending.pop()
            if node not in seen:
                seen.add(node)
                pending.extend(graph[node])
        reachable[start] = seen
    interrupts = {owners[addr] for addr in irq}
    for entry in ('ak820_board.asm:ak820_led_irq', 'ak820_timer.asm:ak820_timer_irq',
                  'protocol/ch555/usb_ak820.asm:USB_DeviceInterrupt'):
        interrupts.update(reachable[entry])
    require({owners[a] for a in live} <= reachable['quantum/main.asm:main'] | interrupts, 'Missing owner')
    return graph, reachable, interrupts


def inventory(generator, build):
    identity = verify(generator, build)[1]
    require(identity['ihx_sha256'] == PARENT and __debug__, 'Expected the reviewed main image')
    tree = build / 'dce'
    source = load_json(build / 'build-report.json')
    stack = load_json(build / 'runtime-stack.json')
    require(stack['identity']['listing_sha256'] ==
            {p.relative_to(build).as_posix():sha(p) for p in tree.rglob('*.rst')}, 'Changed listings')
    for folder, digest in (
        ('shortcalls-input', '5e059b904c5751121dba59bdbb681b38d2f1276cda4aea5a1038d132a427c47e'),
        ('dce', '48e987e83efe79f897015ff76fa411cf5fd10176ffeeb2049f01dcc6d060b4f0')):
        require(hashlib.sha256(canonical(short.source_snapshot(build/folder))).hexdigest()==digest,
                'Changed assembly in '+folder)
    plans = load_json(build/'short-calls.json')
    require(short.source_snapshot(build/'shortcalls-input') == plans['input_sources_sha256'], 'Changed input')
    require(not stack['proved_rom_pointer_thunks'] and not stack['proved_guarded_rom_callbacks'], 'Callbacks')
    units = short.modules(tree, short.ihx_bytes(build/IMAGE))
    tables = dispatch(build,units)
    graph, reach, interrupts = calls(units, stack['roots'], tables)
    objects, lookup = storage(tree)
    labels = defaultdict(list)
    for address, item in objects.items():
        labels[item['symbol']].append(address)
    by_name = {(r['module'],r['symbol']): address for address,r in objects.items()}
    require(xdata(tree) == xdata(build/'shortcalls-input') == by_name, 'Unexpected XDATA labels')
    refs, exceptions = defaultdict(set), defaultdict(set)
    barriers = set()
    constraints = []
    edited = {(r['module'],r['line']-1): r for r in source['edits'] if r['old'].startswith('90')}
    for name, unit in units.items():
        prior = None
        for line,row in sorted(unit.instructions.items()):
            owner = name + ':' + row.function
            for symbol in SYMBOL.findall(row.operand):
                if symbol not in labels:
                    continue
                addr = by_name.get((name,symbol))
                if addr is None:
                    require(len(labels[symbol]) == 1, 'Ambiguous external reference '+symbol)
                    addr = labels[symbol][0]
                refs[addr].add(owner)
                if row.area not in ('CSEG','AK820LOW'):
                    exceptions[addr].add('startup')
                if not row.operand.startswith('dptr,#') or row.opcode != 'mov':
                    exceptions[addr].add('address-taken')
            if (name, line) in edited:
                entry = edited[name,line]
                target = int(entry['old'][2:],16)
                require(row.address == entry['final_pc'] and row.data.hex() == entry['new']
                        and prior is not None and prior[0] == owner, 'Changed DPTR walk')
                anchor = prior[1]
                refs[lookup[target]].add(owner)
                for byte in range(min(anchor,target)+1,max(anchor,target)+1):
                    barriers.add(byte)
                constraints.append(dict(pc=row.address, origin=anchor, target=target,
                                        op=entry['new'], steps=steps))
                prior = (owner,target)
                steps = 0
            elif row.data[0] == 0x90:
                prior = (owner, int.from_bytes(row.data[1:], 'big'))
                steps = 0
            elif row.data == b'\xa3' and prior:
                steps += 1
        for index, line in enumerate(unit.source):
            text = line.partition(';')[0].strip()
            if not text or text.endswith(':') or text.startswith('.globl') or index in unit.instructions:
                continue
            for symbol in SYMBOL.findall(text):
                for addr in labels.get(symbol, []):
                    exceptions[addr].add('non-instruction')
    require(len(constraints) == 149, 'Missing DPTR walks')
    unoutlined(build,objects,exceptions,refs)
    guards = {int(addr) for addr in stack['private_guard_objects']}
    spills = {r['object'] for r in load_json(build/'parameter-spills.json')['selected']}
    classes = []
    for address,item in sorted(objects.items()):
        key, module = item['symbol'], item['module']
        owners = refs[address]
        reason = exceptions[address]
        if item['kind'] not in ('parameter','local'):
            reason.add(item['kind'])
        if key.startswith(PRIVATE) or address in guards:
            reason.add('persistent')
        if module in PROTECTED or interrupts & owners:
            reason.add('IRQ')
        if key in spills:
            reason.add('spill-contract')
        if len(labels[key]) > 1:
            reason.add('nonunique')
        if not owners <= reach['quantum/main.asm:main']:
            reason.add('outside-main')
        if not owners:
            reason.add('no-owner')
        if any(o.endswith(':') for o in owners):
            reason.add('helper')
        item.update(owners=sorted(owners), exclude=sorted(reason))
        if address not in barriers:
            classes.append([])
        classes[-1].append(address)
    return objects, classes, constraints, graph, reach, interrupts, tables
