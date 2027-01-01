#!/usr/bin/env python3
"""Offline linked C52 Combo/action/Vial ABI checks; never opens USB or builds."""
import argparse, hashlib, importlib.util, json, struct
from pathlib import Path
spec=importlib.util.spec_from_file_location('tapping',Path(__file__).parents[1]/'ak820_tapping/emitted.py')
tapping=importlib.util.module_from_spec(spec);spec.loader.exec_module(tapping)
linked=tapping.linked
BASE=0xd700+0x658

def vial_counts(fw):
    """Use the configured image identity; retain the legacy image contract."""
    path=fw.build/'configuration-report.json'
    if not path.exists():
        config = json.loads((fw.build/'build-report.json').read_text())['configuration']
        if config['nvm_schema'] == 0x082004:
            options = config['make_options']
            return [8 if options['AK820_COMPACT_TAP_DANCE']=='yes' else 0, 8,
                    8 if options['AK820_COMPACT_KEY_OVERRIDE']=='yes' else 0]
        return [0,8,0]
    report=json.loads(path.read_text())
    if report.get('format')!='ak820-configured-build-1':
        raise ValueError('Unsupported configured build report')
    config=report['configuration'];identity=report['identity']
    canonical=(json.dumps(config,sort_keys=True,indent=2)+'\n').encode()
    if hashlib.sha256(canonical).hexdigest()!=identity['configuration_sha256']:
        raise ValueError('Configuration hash differs')
    for name,key in [('ajazz_ak820_vial.ihx','ihx_sha256'),('ajazz_ak820_vial.map','map_sha256'),('build-report.json','build_report_sha256')]:
        if hashlib.sha256((fw.build/name).read_bytes()).hexdigest()!=identity[key]:
            raise ValueError('Configured image identity differs: '+name)
    if config!=json.loads((fw.build/'build-report.json').read_text())['configuration']:
        raise ValueError('Configuration differs from compiled build report')
    options=config['make_options']
    names=('AK820_COMPACT_TAP_DANCE','AK820_COMPACT_KEY_OVERRIDE')
    schema=config['nvm_schema']
    if schema==0x082002:
        flags=[options.get(name,'no') for name in names]
        if flags!=['no','no']:raise ValueError('Legacy schema cannot enable optional Vial entries')
    elif schema in (0x082003, 0x082004):
        if any(name not in options for name in names):raise ValueError('Missing optional Vial feature configuration')
        flags=[options[name] for name in names]
    else:raise ValueError('Unsupported configured NVM schema')
    if any(flag not in ('yes','no') for flag in flags):
        raise ValueError('Invalid optional Vial feature configuration')
    return [8 if flags[0]=='yes' else 0,8,8 if flags[1]=='yes' else 0]

def entry(a=4,b=5,out=6,c=0,d=0):return list(struct.pack('<5H',a,b,c,d,out))
def setup(fw,name,out=6,nkro=False,b=5):
    t=tapping.Trace(fw,name)
    t.commands += [linked.memory('rom',BASE,entry(b=b,out=out))]+fw.call('_ak820_combo_reload')
    for p,c in [((0,0),4),((0,1),5),((0,2),7)]:t.map(p,c)
    if nkro:
        t.width=32;t.commands=[c.replace(f'{t.report_address+7:#x} 16;',f'{t.report_address+31:#x} 16;') for c in t.commands]
        t.commands+=fw.write('_keymap_config',[128,0])+fw.write('_keyboard_protocol',[1])
    return t

def report(nkro=False,mod=0,*keys):
    if not nkro:return tapping.packet(mod,*keys)
    data=[6,mod]+[0]*30
    for k in keys:data[2+k//8]|=1<<(k%8)
    return data

def finish(t,trace=None):
    r=t.run()
    if trace is not None:r['expected_hid_send_trace']=trace;r['pass_'] &= r['hid_send_trace']==trace
    return r

def dispatch(t,op,index=0,data=(),label='reply',expected=None):
    fw=t.fw;buf=[0xfe,0x0d,op,index]+list(data);buf += [0]*(32-len(buf))
    t.commands += fw.write('_raw_buffer',buf)+fw.write('_vial_handle_cmd_PARM_2',[32])+fw.call('_vial_handle_cmd',fw.address('_raw_buffer'))
    if expected is not None:t.check_memory(label,'_raw_buffer',0,expected)

def cases(fw):
    tests=[]
    options=json.loads((fw.build/'build-report.json').read_text())['configuration']['make_options']
    for nkro in ((False,True) if options.get('AK820_NKRO')=='yes' else (False,)):
        for order in ((0,1),(1,0)):
            for release in ((0,1),(1,0)):
                p=lambda mod=0,*k:report(nkro,mod,*k)
                t=setup(fw,f'chord-{int(nkro)}-{order[0]}-{release[0]}',nkro=nkro)
                t.event((0,order[0]),1,100);t.check('pending',[0]*32 if nkro else p());t.event((0,order[1]),1,139);t.check('active',p(0,6))
                if nkro and t.report_symbol!='_actual_keyboard_report':
                    t.check_memory('unprojected-owner-report-id','_actual_keyboard_report',0,[0])
                t.event((0,release[0]),0,140);t.check('first-release',p(0,6));t.event((0,release[1]),0,141);t.check('last-release',p())
                tests.append(finish(t,[p(0,6),p()]))
    for start in (100,65520):
        t=setup(fw,f'timeout-wrap-{start}');t.event((0,0),1,start);t.tick((start+39)&65535);t.check('39-pending',report());t.tick((start+40)&65535);t.check('40-flushed',report(False,0,4));t.event((0,0),0,(start+41)&65535);t.check('released',report());tests.append(finish(t,[report(False,0,4),report()]))
    t=setup(fw,'second-at-40-does-not-match');t.event((0,0),1,100);t.event((0,1),1,140);t.check('first-flushed',report(False,0,4));t.tick(180);t.check('both-ordinary',report(False,0,4,5));t.event((0,0),0,181);t.event((0,1),0,182);t.check('released',report());tests.append(finish(t))
    for kind,code,pos in [('basic',7,(0,2)),('modifier',0xe1,(0,2)),('modtap',0x2107,(0,2)),('encoder',7,(253,0))]:
        t=setup(fw,'flush-before-'+kind);t.map(pos,code) if pos[0]<16 else t.commands.append(linked.memory('rom',0xdd40,[0,7]))
        t.event((0,0),1,100);t.event(pos,1,101)
        if kind=='modtap':t.tick(301);expected=[report(False,0,4),report(False,1,4)]
        else:expected=[report(False,0,4),report(False,2,4) if kind=='modifier' else report(False,0,4,7)]
        t.event(pos,0,302);t.event((0,0),0,303);t.check('released',report());r=finish(t);r['expected_hid_prefix']=expected;r['pass_'] &= r['hid_send_trace'][:len(expected)]==expected;tests.append(r)
    for output in (0xe1,0x0206):
        t=setup(fw,f'output-{output:04x}',out=output);t.event((0,0),1,100);t.event((0,1),1,101);t.check('active',report(False,2,*([6] if output==0x0206 else [])));t.event((0,0),0,102);t.event((0,1),0,103);t.check('released',report());tests.append(finish(t))
    t=setup(fw,'physical-output-owner');t.map((0,2),6);t.event((0,2),1,90);t.event((0,0),1,100);t.event((0,1),1,101);t.event((0,0),0,102);t.check('physical-survives',report(False,0,6));t.event((0,1),0,103);t.event((0,2),0,104);t.check('last-owner',report());tests.append(finish(t))
    t=setup(fw,'repeat-output-owner');t.map((0,2),0x7c79);t.event((0,0),1,100);t.event((0,1),1,101);t.event((0,2),1,102);t.event((0,0),0,103);t.check('repeat-survives',report(False,0,6));t.event((0,1),0,104);t.event((0,2),0,105);t.check('repeat-release',report());tests.append(finish(t))
    t=setup(fw,'caps-word-ordinary-output');t.commands+=fw.call('_caps_word_on');t.event((0,0),1,100);t.event((0,1),1,101);t.check('shifted-output',report(False,2,6));t.event((0,0),0,102);t.event((0,1),0,103);t.check('caps-word-weak-shift',report(False,2));t.commands+=fw.call('_clear_keyboard');t.check('cleared',report());tests.append(finish(t))
    for nkro in ((False,True) if options.get('AK820_NKRO')=='yes' else (False,)):
        for order in ((0,1),(1,0)):
            for release in ((0,1),(1,0)):
                p=lambda mod=0,*k:report(nkro,mod,*k)
                t=setup(fw,f'caps-word-combo-toggle-{int(nkro)}-{order[0]}-{release[0]}',out=0x7c73,b=22,nkro=nkro)
                t.map((0,1),22)
                t.map((0,2),4)
                t.event((0,order[0]),1,100);t.check('first-source-suppressed',[0]*32 if nkro else p())
                t.event((0,order[1]),1,101);t.check('toggle-on-no-key-leak',[0]*32 if nkro else p())
                t.event((0,release[0]),0,102);t.check('first-release-no-key-leak',[0]*32 if nkro else p())
                t.event((0,release[1]),0,103);t.check('released-no-key-leak',[0]*32 if nkro else p())
                t.event((0,2),1,104);t.tick(144);t.check('caps-word-on-shifts-a',p(2,4));t.event((0,2),0,145)
                t.map((0,2),22);t.event((0,2),1,146);t.tick(186);t.check('caps-word-on-shifts-s',p(2,22));t.event((0,2),0,187)
                t.event((0,order[0]),1,200);t.event((0,order[1]),1,201);t.check('toggle-off-no-key-leak',p())
                t.event((0,release[0]),0,202);t.event((0,release[1]),0,203)
                t.map((0,2),4);t.event((0,2),1,210);t.tick(250);t.check('caps-word-off-does-not-shift-a',p(0,4));t.event((0,2),0,251);t.check('released',p())
                tests.append(finish(t))
    for active in (False,True):
        t=setup(fw,'clear-'+str(active));t.event((0,0),1,100)
        if active:t.event((0,1),1,101)
        t.commands+=fw.call('_clear_keyboard');t.tick(200);t.event((0,0),1,201);t.check('blocked-held',report());t.event((0,0),0,202)
        if active:t.event((0,1),0,203)
        t.event((0,0),1,210);t.event((0,1),1,211);t.check('fresh',report(False,0,6));t.event((0,0),0,212);t.event((0,1),0,213);t.check('fresh-release',report());tests.append(finish(t))
    for code, mods in ((0x5221, 0), (0x5022, 2)):
        t=setup(fw, f'combo-layer-{code:04x}', out=code)
        t.map((0,2), 9, 1)
        t.event((0,0),1,100); t.event((0,1),1,110); t.check('active', report(False,mods),2)
        t.event((0,1),0,120); t.check('still-held', report(False,mods),2)
        t.event((0,2),1,130); t.check('layer-key', report(False,mods,9),2)
        t.event((0,0),0,140); t.check('released-layer', report(False,0,9),0)
        t.event((0,2),0,150); t.check('clean',report(),0)
        tests.append(finish(t))
    t=setup(fw,'vial-count-get-native-bounds');dispatch(t,0,expected=vial_counts(fw)+([8]+[0]*27+[3] if '_ak820_physical_input' in fw.symbols else [0]*28+[1]),label='counts');dispatch(t,3,expected=[0]+entry(),label='native');dispatch(t,3,7,expected=[0]*11,label='last-empty');dispatch(t,3,8,expected=[255]+[0]*10,label='out-of-range');tests.append(finish(t))
    t=setup(fw,'vial-invalid-set-keeps-live-table');t.event((0,0),1,100)
    dispatch(t,4,data=entry(a=4,b=4),expected=[255],label='invalid')
    dispatch(t,4,8,entry(),expected=[255],label='bounds')
    t.event((0,1),1,101);t.check('pending-preserved',report(False,0,6));t.event((0,0),0,102);t.event((0,1),0,103);tests.append(finish(t))
    # Seed only simulated ROM. An identical setter compares CODE directly without
    # changing bytes: the production flush stays clean and executes no IAP.
    t=tapping.Trace(fw,'vial-identical-set-reloads-without-iap')
    t.commands += [linked.memory('rom',BASE,entry())]
    t.map((0,0),4);t.map((0,1),5)
    dispatch(t,4,data=entry(),expected=[0],label='success')
    t.commands += fw.call('_ak820_nvm_diagnostic',fw.address('_raw_buffer'))
    t.check_memory('clean-cache','_raw_buffer',0,[0,0,0,0,0,0,0])
    t.event((0,0),1,100);t.event((0,1),1,101);t.check('reloaded-table',report(False,0,6));t.event((0,0),0,102);t.event((0,1),0,103);t.check('released',report());tests.append(finish(t))
    # Simulate a fresh boot with a changed durable ROM fixture. CRT startup
    # clears runtime RAM, while the simulator retains the seeded ROM bytes.
    t=tapping.Trace(fw,'vial-get-changed-row-after-simulated-reboot')
    changed=entry(a=4,b=5,c=6,out=9)
    t.commands += [linked.memory('rom',BASE,changed),
                   f"run {fw.address('__sdcc_gsinit_startup'):#x} {fw.address('_main'):#x}"]
    t.commands += fw.call('_ak820_combo_reload')
    dispatch(t,3,expected=[0]+changed,label='changed-row')
    tests.append(finish(t))
    t=setup(fw,'invalid-input-empty');t.commands+=[linked.memory('rom',BASE,entry(d=2))]+fw.call('_ak820_combo_reload');dispatch(t,3,expected=[0]*11,label='empty');t.event((0,0),1,100);t.check('ordinary',report(False,0,4));t.event((0,0),0,101);tests.append(finish(t))
    t=setup(fw,'mouse-button-overlap',out=0xd1)
    t.map((0,2),0xd1)
    t.event((0,0),1,100); t.event((0,1),1,110)
    t.check_memory('chord-down','_buttons',0,[1])
    t.event((0,2),1,120); t.event((0,0),0,130); t.event((0,1),0,140)
    t.check_memory('independent-button','_buttons',0,[1])
    t.event((0,2),0,150); t.check_memory('empty','_buttons',0,[0])
    tests.append(finish(t))
    return tests

def match_register_cases(fw):
    """Exercise the local naked routine under its production bank-zero ABI."""
    import re
    listing = (fw.build / 'dce/ak820_combo.rst').read_text()
    found = re.findall(r'^\s*([0-9A-F]{6})\s+\d+\s+_match:', listing, re.M)
    if len(found) != 1 or int(found[0], 16) != fw.address('_match'):
        raise ValueError('Ambiguous linked Combo match symbol')
    address = fw.address('_match')
    # Bind the complete relocated local routine to the actual linked image.
    start = listing.index('_match:')
    end = listing.index('_settle:', start)
    instructions = re.findall(r'^\s*([0-9A-F]{6})\s+((?:[0-9A-F]{2}\s+)+)\[', listing[start:end], re.M)
    observed = {int(pos,16)+i: byte for pos, raw in instructions
                for i, byte in enumerate(bytes.fromhex(raw))}
    if len(observed) < 100 or min(observed) != address or any(fw.code.get(pos) != byte for pos,byte in observed.items()):
        raise ValueError('Combo match listing does not match linked image')
    if bytes(fw.code.get(address+i, 0) for i in range(16)) != bytes(sum(([0xc0, i] for i in range(8)), [])):
        raise ValueError('Combo match does not preserve bank-zero registers')
    rows = bytearray(80)
    for index, row in {0:(4,5,0,0,8), 3:(4,5,6,0,9), 7:(4,5,6,7,10)}.items():
        struct.pack_into('<5H', rows, 10*index, *row)
    # initial/no hit, longer candidate, exact winner, mixed winner/longer,
    # and narrowing using possible rather than the valid mask.
    scenarios = [
        ('none',0,0x89,0,0,11,0,0,0),
        ('longer',0,0x89,0,0,4,0x89,0,1),
        ('winner',1,0x01,0x01,0,5,0,2,1),
        ('mixed',1,0x89,0x89,0,5,0x88,2,1),
        ('narrow',2,0x89,0x08,2,6,0,3,1),
    ]
    for name,held,valid,possible,prefix,key,want_possible,want_prefix,carry in scenarios:
        t=tapping.Trace(fw,'match-registers-'+name)
        t.commands += [linked.memory('rom',BASE,rows)]
        for symbol, value in [('_held',held),('_valid',valid),('_possible',possible),('_prefix',prefix)]:
            t.commands += fw.write(symbol,[value])
        # Only bank zero is reserved for ordinary function calls. SDCC
        # places unrelated data, including _held, in other unused banks.
        sentinels=[0x31 + i*7 for i in range(8)]
        t.commands += [linked.memory('iram',0,sentinels), linked.memory('sfr',0xd0,[0])]
        t.commands += fw.call('_match',key)
        fw.symbols['_combo_register_fixture']=0;fw.symbol_spaces['_combo_register_fixture']='iram'
        fw.symbols['_combo_psw_fixture']=0xd0;fw.symbol_spaces['_combo_psw_fixture']='sfr'
        t.check_memory('bank-zero','_combo_register_fixture',0,sentinels)
        t.check_memory('psw','_combo_psw_fixture',0,[0])
        t.check_memory('possible','_possible',0,[want_possible])
        t.check_memory('prefix','_prefix',0,[want_prefix])
        result=t.run()
        psw=next(c for c in result['checks'] if c['label']=='psw')
        psw['mask']=0x98;psw['expected']=[carry << 7]
        psw['masked_actual']=[psw['actual'][0] & psw['mask']]
        result['pass_']=all((c['masked_actual']==c['expected']) if 'masked_actual' in c else (c['actual']==c['expected']) for c in result['checks'])
        yield result

def chord_cases(fw):
    """Native four-word input slots, prefix choice and final-owner release."""
    import itertools
    points = ((0, 0), (1, 2), (6, 2), (14, 4))
    codes = (4, 5, 6, 7)

    def scenario(name, rows):
        t = tapping.Trace(fw, name)
        table = bytearray(80)
        for index, row in rows.items():
            struct.pack_into('<5H', table, 10 * index, *row)
        t.commands += [linked.memory('rom', BASE, list(table))] + fw.call('_ak820_combo_reload')
        for pos, code in zip(points, codes):
            t.map(pos, code)
        return t

    # Group 24 release orders in one simulator session per press order.
    # The complete report stream detects any leaked member key or early up.
    orders = list(itertools.permutations(range(4)))
    for i, order in enumerate(orders):
        rows = {0: (4, 5, 0, 0, 8), 3: (6, 0, 4, 5, 9), 7: (*codes, 0x020a)}
        t = scenario(f'four-input-order-{i:02}', rows)
        for j, release in enumerate(orders):
            start = 100 * (j + 1)
            for k, key in enumerate(order):
                t.event(points[key], 1, start + k)
            t.check(f'active-{j}', report(False, 2, 10))
            for k, key in enumerate(release):
                if k == 3:
                    t.check(f'last-held-{j}', report(False, 2, 10))
                t.event(points[key], 0, start + 5 + k)
            t.check(f'empty-{j}', report())
        # Register Shift before the key and retire it after the key, as
        # required for a modified output, without any intermediate member.
        sequence = [report(False, 2), report(False, 2, 10), report(False, 2), report()]
        yield finish(t, sequence * len(orders))

    rows = {0: (4, 5, 0, 0, 8), 1: (5, 4, 0, 0, 12), 7: (*codes, 10)}
    for reason in ('timeout', 'release', 'mismatch'):
        t = scenario('prefix-' + reason, rows)
        t.event(points[1], 1, 100)
        t.event(points[0], 1, 101)
        t.check('short-pending', report())
        if reason == 'timeout':
            t.tick(140)
        elif reason == 'release':
            t.event(points[1], 0, 102)
        else:
            t.map(points[2], 11)
            t.event(points[2], 1, 102)
            t.check('unmatched-delivered', report(False, 0, 8, 11))
            t.event(points[2], 0, 103)
        t.check('first-slot', report(False, 0, 8))
        if reason != 'release':
            t.event(points[1], 0, 141)
        t.event(points[0], 0, 142)
        t.check('empty', report())
        yield finish(t)

    t = scenario('prefix-flush-suffix', rows)
    for i in range(3):
        t.event(points[i], 1, 100 + i)
    t.tick(140)
    t.check('short-plus-suffix', report(False, 0, 8, 6))
    t.event(points[2], 0, 150)
    t.check('short-only', report(False, 0, 8))
    t.event(points[1], 0, 151)
    t.event(points[0], 0, 152)
    t.check('empty', report())
    yield finish(t)

    # Repeat is an unrelated event that forces settlement. The short winner
    # must precede the buffered suffix, and Repeat must observe that suffix.
    t = scenario('prefix-repeat-suffix-replay', {0:(4,5,0,0,8), 7:(4,5,6,7,10)})
    t.map(points[3], 0x7c79)
    for i in range(3):
        t.event(points[i], 1, 100+i)
    t.check('pending', report())
    t.event(points[3],1,103)
    t.check('settled', report(False,0,8,6))
    t.event(points[2],0,104)
    t.event(points[3],0,105)
    t.event(points[1],0,106)
    t.event(points[0],0,107)
    t.check('released', report())
    yield finish(t, [report(False,0,8), report(False,0,8,6), report(False,0,8), report()])

    t = scenario('partial-rows-inert', {0: (4, 0, 0, 0, 10), 1: (4, 5, 0, 0, 0)})
    t.event(points[0], 1, 100)
    t.check('ordinary', report(False, 0, 4))
    t.event(points[0], 0, 101)
    yield finish(t, [report(False, 0, 4), report()])

    t = scenario('native-triple-with-hole', {4: (0, 4, 6, 5, 9)})
    dispatch(t, 3, 4, expected=[0] + entry(0, 4, 9, 6, 5), label='triple')
    for i in range(3):
        t.event(points[i], 1, 100 + i)
    t.check('triple-down', report(False, 0, 9))
    for i in range(3):
        t.event(points[i], 0, 110 + i)
    yield finish(t, [report(False, 0, 9), report()])

    t = scenario('four-replay-in-order', {7: (*codes, 10)})
    for i in (2, 1, 0):
        t.event(points[i], 1, 65530 - i)
    t.tick(32)
    t.check('ordinary-order', report(False, 0, 6, 5, 4))
    for i in range(3):
        t.event(points[i], 0, 40 + i)
    t.check('empty', report())
    yield finish(t)

    t = scenario('four-partial-clear', rows)
    for i in range(3):
        t.event(points[i], 1, 100 + i)
    t.commands += fw.call('_clear_keyboard')
    for i in range(3):
        t.event(points[i], 0, 110 + i)
    t.tick(150)
    t.check('no-ghost', report())
    for i in range(4):
        t.event(points[i], 1, 200 + i)
    t.check('fresh', report(False, 0, 10))
    for i in range(4):
        t.event(points[i], 0, 210 + i)
    t.check('empty', report())
    yield finish(t)


def extended_inputs(fw):
    # Every additional usage can be either member. Neither key may reach
    # the system, media, keyboard or mouse reports on a successful match.
    for code in (*range(0xa5, 0xc3), *range(0xcd, 0xe0)):
        t = tapping.Trace(fw, f'extended-member-{code:02x}')
        t.capture_extra()
        t.commands += [linked.memory('rom', BASE, entry(b=code))] + fw.call('_ak820_combo_reload')
        t.map((0, 0), 4)
        t.map((0, 1), code)
        dispatch(t, 3, expected=[0] + entry(b=code), label='get')
        for first in (0, 1):
            start = 100 + first * 100
            t.event((0, first), 1, start)
            t.event((0, 1-first), 1, start+1)
            t.check('active-'+str(first), report(False, 0, 6))
            for symbol in ('_buttons', '_directions', '_acceleration'):
                t.check_memory(symbol[1:] + str(first), symbol, 0, [0])
            t.event((0, first), 0, start+2)
            t.check('held-'+str(first), report(False, 0, 6))
            t.event((0, 1-first), 0, start+3)
            t.check('up-'+str(first), report())
        result = finish(t, [report(False, 0, 6), report()] * 2)
        result['pass_'] &= not result['extra_callback_trace']
        yield result

    # Timeout and a nonmember must replay the original usage exactly once.
    for code, rid, usage in ((0xa5, 3, 0x81), (0xa9, 4, 0xe9), (0xd1, 0, 0)):
        for mismatch in (False, True):
            t = tapping.Trace(fw, f'extended-replay-{code:02x}-{int(mismatch)}')
            t.capture_extra()
            t.commands += [linked.memory('rom', BASE, entry(b=code))] + fw.call('_ak820_combo_reload')
            t.map((0, 0), code)
            t.map((0, 1), 7)
            t.event((0, 0), 1, 100)
            if mismatch:
                t.event((0, 1), 1, 110)
            else:
                t.tick(140)
            if not rid:
                t.check_memory('down', '_buttons', 0, [1])
            t.event((0, 0), 0, 150)
            if mismatch:
                t.event((0, 1), 0, 155)
            t.check_memory('released', '_buttons', 0, [0])
            result = finish(t, [report(False, 0, 7), report()] if mismatch else [])
            result['pass_'] &= result['extra_callback_trace'] == ([[rid, usage, 0], [rid, 0, 0]] if rid else [])
            yield result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('build-dir','s51','output-dir'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();fw=linked.Firmware(a.build_dir.resolve(),a.s51.resolve(),a.output_dir.resolve())
    if any(0x2600<=address<0x2703 or address>=0xd700 for address in fw.code):raise ValueError('Image overlaps simulator fixture')
    tests=cases(fw) + list(extended_inputs(fw)) + list(chord_cases(fw)) + list(match_register_cases(fw))
    for t in tests:t['pass']=t.pop('pass_')
    digest=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    result=dict(level='linked SDCC 8051 C52 production action/report and Vial dispatch',image_sha256=digest(fw.image),runner_sha256=digest(__file__),tapping_support_sha256=digest(tapping.__file__),firmware_support_sha256=digest(linked.__file__),linked_map_sha256=digest(fw.build/'ajazz_ak820_vial.map'),simulator_sha256=digest(a.s51),initial_sp=fw.initial_sp,stack_capacity=fw.stack_capacity,tests=tests,limits='Simulated ROM NVM fixtures and USB-ready state. No physical USB, IAP writes, persistence, power-loss, IRQ overlap or physical timing proof. Identical-record valid setter exercises clean cache and reload without IAP; changed writes covered by separate host fixture.',passed=all(t['pass'] for t in tests))
    result['pass']=result.pop('passed');(fw.output/'results.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(passed=result['pass'],tests=len(tests),failed=[t['name'] for t in tests if not t['pass']],peak_sp=max(t['peak_sp'] for t in tests)),indent=2));return 0 if result['pass'] else 1
if __name__=='__main__':raise SystemExit(main())
