#!/usr/bin/env python3
"""Exact linked Vial settings packet API, real EEPROM cache and effective input timing.

Successful changes use a clean page already containing the desired bytes.
Changed pages exercise flush failure because the generic CPU lacks flash I/O.
"""
import argparse
import binascii
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'util'))
spec=importlib.util.spec_from_file_location('tapping',ROOT/'tests/ak820_tapping/emitted.py')
tapping=importlib.util.module_from_spec(spec);spec.loader.exec_module(tapping)
emitted=tapping.linked
BUFFER=0x2400

def record(grave=0,combo=40,tapping_term=200,tap_delay=0,caps_delay=80,autoshift=175,
           autoshift_flags=0,caps_word_language=0,oneshot_timeout=5000,leader=300,version=4):
    if version != 4:
        # Preserve the old 24-byte form, followed by untouched page bytes.
        header={1:b'QS\x01\x0b\x3f',2:b'QS\x02\x0f\x7f',3:b'QS\x03\x11\xff'}[version]
        tail = bytes(6) if version == 1 else (bytes([autoshift_flags,caps_word_language]) +
                    oneshot_timeout.to_bytes(2,'little') + (leader.to_bytes(2,'little') if version == 3 else bytes(2)))
        raw=bytearray(header+bytes([grave]))
        for value in (combo,tapping_term,tap_delay,caps_delay,autoshift):raw+=value.to_bytes(2,'little')
        raw+=tail
        raw+=binascii.crc_hqx(raw,0xffff).to_bytes(2,'little')
        return list(raw+bytes(28))
    import ak820_extension_settings as codec
    values=codec.decode_settings(codec.settings_record(version=4,default_leader=leader),version=4)
    values.update(dict(zip(('1','2','7','18','19','4','3','ak820_22','6','ak820_23'),
                           (grave,combo,tapping_term,tap_delay,caps_delay,autoshift,
                            autoshift_flags,caps_word_language,oneshot_timeout,leader))))
    return list(codec.settings_record(values,version=4))

def setup(fw,name,**values):
    t=tapping.Trace(fw,name)
    t.settings_record=record(**values)
    if values.get('version',4)!=4:t.settings_record=record(caps_word_language=1)
    t.commands += [emitted.memory('rom',0xd700+0x780,record(**values))]+fw.call('_ak820_settings_init')
    return t

def observe(t,label,address,expected,space='xram'):
    if address==BUFFER:address=t.fw.address('_raw_buffer')+1
    label += '@'
    alias='_settings_fixture_'+label;t.fw.symbols[alias]=address;t.fw.symbol_spaces[alias]=space
    t.commands+=t.fw.dump(label,space,address,len(expected));t.expected.append((label,alias,list(expected)))

def api(t,operation,qsid=0,data=None,expected=0,label='api',prefix=None):
    fw=t.fw
    opcode={'query':9,'get':10,'set':11,'reset':12}[operation]
    if prefix is None: prefix=0xfd if qsid in (22,23) and operation in ('get','set') else 0xfe
    packet=[prefix,opcode,qsid&255,qsid>>8]+[0xa5]*28
    if data is not None:packet[4:4+len(data)]=data
    t.commands+=fw.write('_raw_buffer',packet)
    t.commands+=fw.write('_raw_hid_receive_PARM_2',[32])
    t.commands+=fw.call('_raw_hid_receive',fw.address('_raw_buffer'))
    if operation!='query':
        reply=packet[:];reply[0]=expected&255
        key = ('ak820_'+str(qsid)) if prefix == 0xfd else str(qsid)
        import ak820_extension_settings as codec
        if operation=='get' and expected==0:
            values=codec.decode_settings(bytes(t.settings_record),version=4)
            wire=codec.field_value(key,values[key],version=4)
            reply[1:1+len(wire)]=wire
        if operation=='reset' and expected==0:
            old=t.settings_record
            t.settings_record=record(caps_word_language=old[17],leader=old[20] | old[21]<<8)
        if operation=='set' and expected==0:
            values=codec.decode_settings(bytes(t.settings_record),version=4)
            width=len(codec.field_value(key,values[key],version=4))
            values[key]=int.from_bytes(bytes(data[:width]),'little')
            t.settings_record=list(codec.settings_record(values,version=4))
        observe(t,label+'-full-packet',fw.address('_raw_buffer'),reply)



def compiled_grave_escape(fw):
    """Bind the option to this image and require its linked handler to agree."""
    report=json.loads((fw.build/'build-report.json').read_text())
    for filename in ('ajazz_ak820_vial.ihx','ajazz_ak820_vial.map'):
        rows=[row for row in report['artifacts'] if Path(row['path']).name==filename]
        digest=hashlib.sha256((fw.build/filename).read_bytes()).hexdigest()
        if len(rows)!=1 or rows[0]['sha256']!=digest:
            raise ValueError('Grave Escape configuration is not bound to linked artifact: '+filename)
    option=report['configuration']['make_options']['AK820_GRAVE_ESCAPE']
    if option not in ('yes','no'):
        raise ValueError('Invalid compiled Grave Escape option')
    enabled=option=='yes'
    if enabled!=('_process_grave_esc' in fw.symbols):
        raise ValueError('Configured Grave Escape differs from linked handler')
    return enabled

def cases(fw):
    results=[]
    has_grave_escape=compiled_grave_escape(fw)
    t=setup(fw,'settings-packet-width-range-query')
    has_autoshift='_ak820_autoshift_process' in fw.symbols
    has_oneshot='_ak820_oneshot_process' in fw.symbols
    ids=[1,2]+([3,4] if has_autoshift else [])+([5,6] if has_oneshot else [])+[7]+(list(range(9,18)) if '_mousekey_task' in fw.symbols else [])+list(range(18,28))
    has_leader='_ak820_leader_process' in fw.symbols
    # Exercise the public OEM conversion against the exact linked image, then
    # initialize the actual C implementation with the generated record.
    packer=tapping.packer
    ihx_path=fw.build/'ajazz_ak820_vial.ihx'
    map_path=fw.build/'ajazz_ak820_vial.map'
    code=packer.read_ihex(ihx_path)
    nvm,_migration=packer.initial_nvm_for_target(
        packer.empty_nvm(),target_build_id=packer.EXTENSION_BUILD_ID,
        code=code,map_bytes=map_path.read_bytes())
    marker_address=fw.address('_ak820_leader_default_marker')
    marker=bytes(fw.code[marker_address+i] for i in range(6))
    if marker[:4]!=b'AKL\x01':raise ValueError('Invalid linked Leader default marker')
    leader=int.from_bytes(marker[4:6],'little')
    generated=list(nvm[0x780:0x7b4])
    if generated!=record(caps_word_language=1,leader=leader):
        raise ValueError('OEM conversion settings differ from linked defaults')
    converted=tapping.Trace(fw,'settings-oem-conversion-linked-init')
    converted.settings_record=generated
    converted.commands += [emitted.memory('rom',0xd700+0x780,generated)]+fw.call('_ak820_settings_init')
    observe(converted,'no-schema-fault',fw.address('_storage_failed'),[0],fw.symbol_space('_storage_failed'))
    for qsid,value,width in [(1,0,1),(2,40,2),(7,200,2),(18,0,2),(19,80,2),(22,1,1)]+([(3,0,1),(4,175,2)] if has_autoshift else [])+([(6,5000,2)] if has_oneshot else [])+([(23,leader,2)] if has_leader else []):
        api(converted,'get',qsid,label=f'converted-get-{qsid}')
        observe(converted,f'converted-value-{qsid}',BUFFER,list(value.to_bytes(width,'little')))
    results.append(converted.run())
    api(t,'query',0,label='query')
    expected=sum(([v,0] for v in ids),[])[:32]; expected += [255]*(32-len(expected))
    observe(t,'query-values',fw.address('_raw_buffer'),expected)
    fields=[(1,0,1),(2,40,2),(7,200,2),(18,0,2),(19,80,2),(22,0,1)]
    if has_autoshift:fields += [(3,0,1),(4,175,2)]
    if has_oneshot:fields += [(6,5000,2)]
    for qsid,value,width in fields:
        api(t,'get',qsid,label=f'get-{qsid}')
        observe(t,f'value-{qsid}',BUFFER,list(value.to_bytes(width,'little')))
    unsupported=(0,8,0x101,0xffff)
    if has_leader:
        api(t,'get',23,label='get-23');observe(t,'value-23',BUFFER,[300&255,300>>8])
    # Every advertised selector returns its entire wire-width value and an
    # unchanged form save succeeds without dirtying the settings page.
    import ak820_extension_settings as codec
    defaults=codec.decode_settings(bytes(t.settings_record),version=4)
    for qsid in ids:
        wire=codec.field_value(str(qsid),defaults[str(qsid)],version=4)
        api(t,'get',qsid,label=f'public-full-width-{qsid}',prefix=0xfe)
        api(t,'set',qsid,list(wire),label=f'public-unchanged-{qsid}',prefix=0xfe)
    for qsid in (22,23):
        if qsid == 23 and not has_leader: continue
        wire=codec.field_value('ak820_'+str(qsid),defaults['ak820_'+str(qsid)],version=4)
        api(t,'get',qsid,label=f'private-full-width-{qsid}',prefix=0xfd)
        api(t,'set',qsid,list(wire),label=f'private-unchanged-{qsid}',prefix=0xfd)
    for qsid in unsupported:
        api(t,'get',qsid,expected=-1,label=f'get-unsupported-{qsid}')
        api(t,'set',qsid,[40,0],expected=-1,label=f'set-unsupported-{qsid}')
    if not has_leader:
        api(t,'get',23,expected=-1,label='private-leader-unsupported',prefix=0xfd)
        api(t,'set',23,[1,0],expected=-1,label='private-leader-set-unsupported',prefix=0xfd)
    for qsid in (3,4,5,6,*range(9,18)):
        if qsid not in ids:
            api(t,'get',qsid,expected=-1,label=f'feature-get-unsupported-{qsid}',prefix=0xfe)
            api(t,'set',qsid,[1,0],expected=-1,label=f'feature-set-unsupported-{qsid}',prefix=0xfe)
    # Direct imports and high-byte aliases must not cross the namespaces.
    for prefix,qsid in ((0xfd,1),(0xfd,2),
                        (0xfd,0x116),(0xfe,0x101),(0xfd,0xffff)):
        api(t,'get',qsid,expected=-1,label=f'namespace-get-{prefix}-{qsid}',prefix=prefix)
        api(t,'set',qsid,[1,0],expected=-1,label=f'namespace-set-{prefix}-{qsid}',prefix=prefix)
    for qsid in (*range(28),0x100,0xffff):
        api(t,'query',qsid,label=f'query-after-{qsid}')
        wanted=sum(([v,0] for v in ids if v>qsid),[])[:32]
        observe(t,f'query-after-{qsid}-full-packet',fw.address('_raw_buffer'),wanted+[255]*(32-len(wanted)))
    for qsid,data in [(1,[16]),(2,[17,39]),(3,[128]),(4,[233,3]),(6,[97,234]),(7,[17,39]),(18,[233,3]),(19,[233,3]),(22,[2])]:
        api(t,'set',qsid,data,expected=-1,label=f'invalid-{qsid}')
    for qsid,data in ((5,[51]),(20,[101]),(21,[0,4,0,0]),(21,[0,0,1,0]),
                      (22,[2]),(23,[2]),(24,[2]),(25,[17,39]),(26,[2]),(27,[17,39])):
        if qsid not in ids: continue
        api(t,'set',qsid,data,expected=-1,label=f'public-invalid-{qsid}-{bytes(data).hex()}',prefix=0xfe)
    observe(t,'no-dirty-page',fw.address('_page_dirty'),[0],fw.symbol_space('_page_dirty'));results.append(t.run())
    # Seed one successful page containing distinct public and private values.
    t=setup(fw,'settings-namespace-independent',caps_word_language=1,leader=551)
    values=codec.decode_settings(bytes(t.settings_record),version=4)
    for qsid in (22,23):
        values[str(qsid)]=1
        page=list(codec.settings_record(values,version=4))+[0x5a]*12
        t.commands += [emitted.memory('rom',0xd700+0x780,page)]
        t.commands += fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x780//64)+fw.write('_page_valid',[1])
        api(t,'set',qsid,[1],label=f'set-public-{qsid}',prefix=0xfe)
    for prefix in (0xfe,0xfd):
        for qsid in (22,23):
            if prefix==0xfd and qsid==23 and not has_leader: continue
            api(t,'get',qsid,label=f'independent-{prefix}-{qsid}',prefix=prefix)
    t.check_memory('namespace-page','_page_data',0,page)
    results.append(t.run())
    t=setup(fw,'settings-private-commands-no-query-or-reset',combo=60,leader=551)
    for operation in (9,12):
        packet=[0xfd,operation,0,0]+[0xa5]*28
        t.commands+=fw.write('_raw_buffer',packet)+fw.write('_raw_hid_receive_PARM_2',[32])
        t.commands+=fw.call('_raw_hid_receive',fw.address('_raw_buffer'))
        observe(t,f'unhandled-{operation}',fw.address('_raw_buffer'),[255]+packet[1:])
    api(t,'get',2,label='no-private-reset')
    if has_leader:api(t,'get',23,label='leader-still-private')
    observe(t,'no-fault',fw.address('_storage_failed'),[0],fw.symbol_space('_storage_failed'))
    results.append(t.run())
    # Check the board-level command classifier and endpoint on a latched fault.
    # A Get can report the validated RAM value. A Set must never send an ACK.
    for prefix,qsid,field in ((0xfe,2,[60,0]),(0xfd,22,[1])):
        for op in (10,11):
            t=setup(fw,f'settings-usb-fault-{prefix}-{op}',combo=60,caps_word_language=1)
            packet=[prefix,op,qsid,0]+[0]*28
            t.commands+=fw.write('_storage_failed',[1])+fw.write('_raw_state',[2])+fw.write('_raw_buffer',packet)
            t.commands+=[emitted.memory('xram',0x10c0,[0xa5]*32),emitted.memory('xram',0x2203,[0x12])]
            t.commands+=fw.call('_ak820_usb_raw_task')
            reply=[0]+field+packet[1+len(field):] if op==10 else [0xa5]*32
            observe(t,'endpoint-after-fault',0x10c0,reply)
            observe(t,'fault-retained',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
            api(t,'get',qsid,label='live-unchanged')
            results.append(t.run())
    t=setup(fw,'settings-packet-guards-and-reset',combo=60)
    for size in (0,1,3,31,33,255):
        packet=[0xfe,11,2,0,70,0]+[0xa5]*26
        t.commands+=fw.write('_raw_buffer',packet)+fw.write('_vial_handle_cmd_PARM_2',[size])
        t.commands+=fw.call('_vial_handle_cmd',fw.address('_raw_buffer'))
        observe(t,f'reject-length-{size}',fw.address('_raw_buffer'),packet)
    packet=[0xfe,11,2,0,70,0]+[0xa5]*26
    t.commands+=[emitted.memory('xram',BUFFER,packet)]
    t.commands+=fw.write('_vial_handle_cmd_PARM_2',[32])+fw.call('_vial_handle_cmd',BUFFER)
    observe(t,'reject-foreign-buffer',fw.address('_raw_buffer'),packet)
    t.commands+=fw.dump('foreign-packet@','xram',BUFFER,32)
    alias='_settings_fixture_foreign-packet@';fw.symbols[alias]=BUFFER;fw.symbol_spaces[alias]='xram'
    t.expected.append(('foreign-packet@',alias,packet))
    # Exercise cancellation and publication without assuming a successful
    # flash operation. The cache and simulated ROM already have the target.
    page=record(caps_word_language=0)+[0x5a]*12
    t.commands += [emitted.memory('rom',0xd700+0x780,page)]
    t.commands+=fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x780//64)+fw.write('_page_valid',[1])+fw.write('_batch_depth',[1])
    api(t,'reset',label='reset-packet')
    t.check_memory('reset-cached-record','_page_data',0,record(caps_word_language=0)+[0x5a]*12)
    api(t,'get',2,label='reset-value');observe(t,'reset-combo',BUFFER,[40,0])
    results.append(t.run())
    t=setup(fw,'settings-classic-reset-retains-private-session',combo=60,leader=517)
    t.map((0,0),0x7e01);t.map((0,1),0x7c73);t.map((0,2),0x2f)
    t.event((0,0),1,100);t.event((0,0),0,110)  # RU session, EN stored
    page=record(leader=517)+[0x5a]*12
    t.commands += [emitted.memory('rom',0xd700+0x780,page)]
    t.commands+=fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x780//64)+fw.write('_page_valid',[1])
    api(t,'reset',label='classic-only')
    api(t,'get',22,label='saved-english')
    if has_leader:api(t,'get',23,label='saved-leader')
    api(t,'get',2,label='default-combo')
    t.event((0,1),1,120);t.event((0,1),0,130);t.event((0,2),1,140)
    t.check('session-still-russian',tapping.packet(2,0x2f));t.event((0,2),0,150)
    results.append(t.run())
    for version in (1,2,3):
        t=setup(fw,f'settings-reject-v{version}',version=version,combo=60)
        observe(t,'older-schema-fault',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
        api(t,'get',2,label='default-value');observe(t,'default-combo',BUFFER,[40,0])
        api(t,'set',2,[60,0],expected=-1,label='refuse-migration')
        observe(t,'unchanged-record',0xd700+0x780,record(version=version,combo=60),'rom')
        observe(t,'no-dirty-page',fw.address('_page_dirty'),[0],fw.symbol_space('_page_dirty'))
        results.append(t.run())
    t=setup(fw,'settings-outer-batch-flush-failure')
    t.map((0,0),4);t.event((0,0),1,100);t.check('active-before-fault',tapping.packet(0,4))
    t.commands+=fw.write('_batch_depth',[1])+[emitted.memory('sfr',0x86,[0])]
    api(t,'set',2,[60,0],expected=-1,label='batch-flush-fault')
    observe(t,'failure-before-reply',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
    t.check('input-cancelled-before-failed-write',tapping.packet())
    observe(t,'outer-batch-retained',fw.address('_batch_depth'),[1],fw.symbol_space('_batch_depth'))
    api(t,'get',2,label='old-runtime');observe(t,'unchanged-value',BUFFER,[40,0])
    observe(t,'unchanged-ROM',0xd700+0x780,record(),'rom')
    results.append(t.run())
    t=setup(fw,'settings-noop-and-batched-transaction')
    t.map((0,0),4);t.event((0,0),1,100)
    api(t,'set',2,[40,0],label='unchanged')
    t.check('noop-retains-owner',tapping.packet(0,4))
    page=record(combo=60)+[0x5a]*12
    t.commands += [emitted.memory('rom',0xd700+0x780,page)]
    t.commands+=fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x780//64)+fw.write('_page_valid',[1])+fw.write('_batch_depth',[1])
    api(t,'set',2,[60,0],label='batch-set')
    t.check('changed-cancels-owner',tapping.packet())
    t.check_memory('cached-record','_page_data',0,record(combo=60)+[0x5a]*12)
    observe(t,'clean-cache',fw.address('_page_dirty'),[0],fw.symbol_space('_page_dirty'))
    api(t,'get',2,label='get-changed');observe(t,'changed-value',BUFFER,[60,0])
    t.event((0,0),1,110);t.check('held-source-blocked',tapping.packet())
    t.event((0,0),0,120);t.event((0,0),1,130);t.check('fresh-source',tapping.packet(0,4))
    results.append(t.run())
    t=setup(fw,'settings-malformed-reboot')
    bad=record(combo=60);bad[6]^=1
    t.settings_record=record(caps_word_language=1)
    t.commands += [emitted.memory('rom',0xd700+0x780,bad)]+fw.call('_ak820_settings_init')
    observe(t,'schema-fault',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
    api(t,'get',2,label='fault-default-get');observe(t,'fault-default-value',BUFFER,[40,0])
    api(t,'set',2,[60,0],expected=-1,label='fault-refuses-write');results.append(t.run())
    for name,offset,value,reseal in (('crc',50,1,False),('reserved',31,1,True),
                                     ('flags',24,16,True),('magic',30,4,True)):
        t=setup(fw,'settings-invalid-v4-'+name)
        bad=record();bad[offset]=value
        if reseal: bad[50:52]=binascii.crc_hqx(bytes(bad[:50]),0xffff).to_bytes(2,'little')
        t.settings_record=record(caps_word_language=1)
        t.commands += [emitted.memory('rom',0xd700+0x780,bad)]+fw.call('_ak820_settings_init')
        observe(t,'schema-fault',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
        api(t,'get',2,label='fault-default');api(t,'set',2,[60,0],expected=-1,label='fault-refuses-write')
        observe(t,'unchanged-invalid-record',0xd700+0x780,bad,'rom')
        results.append(t.run())
    t=setup(fw,'settings-real-flash-not-ready')
    # Generic C52 provides no ready flash controller. Production NVM must
    # reject, latch a fault and keep the old runtime value, never claim success.
    t.commands += [emitted.memory('sfr',0x86,[0])]
    api(t,'set',2,[60,0],expected=-1,label='not-ready')
    observe(t,'write-fault',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
    api(t,'get',2,label='old-runtime');observe(t,'old-runtime-value',BUFFER,[40,0]);results.append(t.run())
    for flags,usage in ((0,0x35),(8,0x29)):
        name='settings-grave-escape-consumer-' if has_grave_escape else 'settings-grave-escape-disabled-'
        t=setup(fw,name+str(flags),grave=flags)
        api(t,'get',1,label='grave-setting-readable')
        observe(t,'grave-setting-value',BUFFER,[flags])
        t.map((0,0),0x7c16);t.map((0,1),0xe1)
        t.event((0,1),1,100);t.event((0,0),1,110)
        t.check('grave-or-escape' if has_grave_escape else 'disabled-key-retains-shift',
                tapping.packet(2,usage) if has_grave_escape else tapping.packet(2))
        t.event((0,0),0,120);t.event((0,1),0,130);t.check('grave-release',tapping.packet());results.append(t.run())
    # Each override must change the result only when its modifier is present.
    # Shift supplies the normal Grave condition for Alt and Ctrl.
    modifier_cases=(
        ('alt-left',1,(0xe1,0xe2)),('alt-right',1,(0xe1,0xe6)),
        ('ctrl-left',2,(0xe1,0xe0)),('ctrl-right',2,(0xe1,0xe4)),
        ('gui-left',4,(0xe3,)),('gui-right',4,(0xe7,)),
        ('shift-left',8,(0xe1,)),('shift-right',8,(0xe5,)),
    )
    grave_cases=[]
    for name,flag,mods in modifier_cases:
        grave_cases.extend(((name+'-off',0,mods,0x35),
                            (name+'-on',flag,mods,0x29)))
    grave_cases.extend((
        ('alt-with-ctrl-override',2,(0xe1,0xe2),0x35),
        ('ctrl-with-alt-override',1,(0xe1,0xe0),0x35),
        ('gui-with-shift-override',8,(0xe3,),0x35),
        ('shift-with-gui-override',4,(0xe1,),0x35),
        ('alt-ctrl-one-match',1,(0xe1,0xe2,0xe0),0x29),
        ('gui-shift-one-match',4,(0xe3,0xe5),0x29),
        ('combined-flags-no-match',3,(0xe7,),0x35),
    ))
    for name,flags,mods,usage in grave_cases:
        t=setup(fw,'settings-grave-escape-'+name,grave=flags)
        api(t,'get',1,label='grave-setting-readable')
        observe(t,'grave-setting-value',BUFFER,[flags])
        t.map((0,0),0x7c16)
        mask=0
        for index,code in enumerate(mods,1):
            t.map((0,index),code);t.event((0,index),1,100+index)
            mask |= 1 << (code-0xe0)
        t.event((0,0),1,110)
        t.check('resolved-press',tapping.packet(mask,usage) if has_grave_escape else tapping.packet(mask))
        t.event((0,0),0,120);t.check('resolved-release',tapping.packet(mask))
        for index in range(len(mods),0,-1):t.event((0,index),0,130+index)
        t.check('modifiers-released',tapping.packet());results.append(t.run())
    # Exercise the actual consumers at both GUI endpoints and across a
    # 16-bit event-time wrap. A zero term expires on the very next event.
    def threshold(name, field, term, code, held, **values):
        start=65500
        t=setup(fw,f'settings-{name}-consumer-{term}',**{field:term},**values)
        if field=='combo':
            t.commands += [emitted.memory('rom',0xd700+0x658,[4,0,5,0,0,0,0,0,6,0])]+fw.call('_ak820_combo_reload')
        t.map((0,0),code);t.event((0,0),1,start)
        if term:t.tick((start+term-1)&65535);t.check('before-term',tapping.packet())
        t.tick((start+term)&65535);t.check('at-term',held)
        t.event((0,0),0,(start+term+1)&65535);t.check('released',tapping.packet())
        results.append(t.run())
    for term in (0,60,10000):
        threshold('tapping','tapping_term',term,0x2104,tapping.packet(1))
    if '_ak820_combo_reload' in fw.symbols:
        for term in (0,20,10000):
            threshold('combo','combo',term,4,tapping.packet(0,4))
    if has_autoshift:
        for term in (0,1000):
            threshold('autoshift','autoshift',term,4,tapping.packet(2,4),autoshift_flags=33)
        # Seed the simulator's cache and ROM with the target page: the generic
        # C52 cannot emulate a successful physical flash transaction.
        t=setup(fw,'settings-autoshift-qsid-selection-and-reset')
        t.map((0,0),4);t.event((0,0),1,100);t.check('default-immediate',tapping.packet(0,4));t.event((0,0),0,110)
        page=record(autoshift_flags=33)+[0x5a]*12
        t.commands += [emitted.memory('rom',0xd700+0x780,page)]
        t.commands += fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x780//64)+fw.write('_page_valid',[1])+fw.write('_batch_depth',[1])
        api(t,'set',3,[33],label='enable-qsid')
        observe(t,'enabled-applied',fw.address('_as_flags'),[33],fw.symbol_space('_as_flags'))
        t.commands += fw.call('_ak820_settings_init')
        observe(t,'enabled-after-init',fw.address('_as_flags'),[33],fw.symbol_space('_as_flags'))
        # An unchanged form save must not undo a volatile AS_OFF selection.
        t.commands += fw.call('_ak820_autoshift_configure',0)
        api(t,'set',3,[33],label='unchanged-session-selection')
        observe(t,'unchanged-preserves-session',fw.address('_as_flags'),[0],fw.symbol_space('_as_flags'))
        t.commands += fw.call('_ak820_autoshift_configure',33)
        api(t,'set',3,[128],expected=-1,label='invalid-qsid')
        observe(t,'invalid-keeps-selection',fw.address('_as_flags'),[33],fw.symbol_space('_as_flags'))
        t.event((0,0),1,200);t.check('enabled-defers',tapping.packet());t.tick(375);t.check('enabled-shifts',tapping.packet(2,4));t.event((0,0),0,380)
        page=record(caps_word_language=0)+[0x5a]*12
        t.commands += [emitted.memory('rom',0xd700+0x780,page)]
        t.commands += fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x780//64)+fw.write('_page_valid',[1])
        api(t,'reset',label='reset-selection')
        observe(t,'reset-disabled',fw.address('_as_flags'),[0],fw.symbol_space('_as_flags'))
        t.commands += fw.call('_ak820_settings_init')
        observe(t,'reset-after-init',fw.address('_as_flags'),[0],fw.symbol_space('_as_flags'))
        t.event((0,0),1,500);t.check('reset-immediate',tapping.packet(0,4));t.event((0,0),0,510)
        results.append(t.run())
        t=setup(fw,'settings-autoshift-qsid-write-failure',autoshift_flags=33)
        t.commands += [emitted.memory('sfr',0x86,[0])]
        api(t,'set',3,[0],expected=-1,label='failed-disable')
        observe(t,'failure-keeps-selection',fw.address('_as_flags'),[33],fw.symbol_space('_as_flags'))
        api(t,'reset',expected=-1,label='failed-reset')
        observe(t,'failed-reset-keeps-selection',fw.address('_as_flags'),[33],fw.symbol_space('_as_flags'))
        results.append(t.run())
        t=setup(fw,'settings-autoshift-consumer',autoshift=60,autoshift_flags=32)
        t.map((0,0),4);t.map((0,1),0x7c13)
        t.event((0,1),1,90);t.event((0,1),0,91)
        t.event((0,0),1,100);t.tick(159);t.check('as-early',tapping.packet())
        t.tick(160);t.check('as-new-threshold',tapping.packet(2,4))
        t.event((0,0),0,170);t.check('as-released',tapping.packet());results.append(t.run())
        # The compact physical path deliberately skips generated tap delays.
        samples=[]
        for delay in (0,1000):
            t=setup(fw,f'settings-autoshift-nonblocking-{delay}',autoshift_flags=1,tap_delay=delay)
            t.map((0,0),4);t.event((0,0),1,100);t.check('deferred',tapping.packet())
            t.event((0,0),0,140);t.check('released',tapping.packet())
            sample=t.run()
            sample['pass_'] &= sample['hid_send_trace']==[tapping.packet(0,4),tapping.packet()]
            samples.append(sample)
        for sample in samples:
            sample['pass_'] &= len(sample['event_clock_samples'])==2 and sample['event_clock_samples']==samples[0]['event_clock_samples']
        results.extend(samples)
        for flags,code,shifted in ((0,4,False),(33,4,True),(17,4,False),(9,0x1e,False),(5,0x2f,False)):
            t=setup(fw,f'settings-autoshift-category-{flags}-{code}',autoshift=60,autoshift_flags=flags)
            t.map((0,0),code);t.event((0,0),1,100)
            t.check('admission',tapping.packet() if shifted else tapping.packet(0,code))
            t.tick(160);t.check('held',tapping.packet(2 if shifted else 0,code))
            t.event((0,0),0,170);t.check('released',tapping.packet());results.append(t.run())
    for language in (0,1):
        for code in (0x2f,0x30,0x33,0x34,0x36,0x37,0x35):
            t=setup(fw,f'settings-caps-word-{language}-{code}',caps_word_language=language)
            t.map((0,0),0x7c73);t.map((0,1),code);t.map((0,2),4)
            t.event((0,0),1,90);t.event((0,0),0,91);t.event((0,1),1,100)
            t.check('ru-letter-or-en-punctuation',tapping.packet(2 if language else 0,code))
            t.event((0,1),0,101);t.event((0,2),1,102)
            t.check('word-continues-only-in-ru',tapping.packet(2 if language else 0,4));results.append(t.run())
    # Shift gestures activate the same language-specific Caps Word callback
    # as the dedicated toggle. Check every Russian letter position after both
    # activation paths, and verify English leaves those positions unshifted.
    for language in (0,1):
        for gesture in ('both-shifts','double-left-shift'):
            for index,code in enumerate((0x2f,0x30,0x33,0x34,0x36,0x37,0x35)):
                t=setup(fw,f'settings-caps-word-{gesture}-{language}-{code}',caps_word_language=language)
                t.map((0,0),0xe1);t.map((0,1),0xe5);t.map((0,2),code)
                t.map((0,3),4)
                if gesture=='both-shifts':
                    t.event((0,0),1,100);t.event((0,1),1,110)
                    t.check('activated-by-both-shifts',tapping.packet(0x22))
                    t.event((0,1),0,111);t.event((0,0),0,112)
                    code_time=120
                else:
                    # The second tap must be the same physical left Shift;
                    # row 1 remains mapped to right Shift for both-shifts.
                    t.event((0,0),1,100);t.event((0,0),0,110)
                    t.event((0,0),1,150);t.event((0,0),0,151)
                    code_time=152
                # An A proves both activation paths work in both languages
                # before testing the seven Russian physical letter positions.
                t.event((0,3),1,code_time)
                t.check('activated-language-start',tapping.packet(2,4))
                t.event((0,3),0,code_time+1)
                t.event((0,2),1,code_time+2)
                t.check('letter-position-'+str(index),tapping.packet(2 if language else 0,code))
                t.event((0,2),0,code_time+3)
                t.event((0,3),1,code_time+4)
                t.check('language-admission-after-letter',tapping.packet(2 if language else 0,4))
                t.event((0,3),0,code_time+5)
                results.append(t.run())
    if has_oneshot:
        for timeout,start in ((0,100),(60,100),(60,65500),(60000,100),(60000,0xfffffff0)):
            t=setup(fw,f'settings-oneshot-timeout-{timeout}-{start}',oneshot_timeout=timeout)
            t.map((0,0),0x52a1);t.map((0,1),4)
            def advance(elapsed):
                # The event field is 16-bit. The board clock advances independently.
                now = (start + elapsed) & 0xffffffff
                t.commands += fw.clock(now)
                return now & 65535
            deadline = timeout or 60000
            t.event((0,0),1,advance(0));t.event((0,0),0,advance(0))
            t.tick(advance(deadline-1));t.check('queued-before-deadline',tapping.packet(1))
            t.tick(advance(deadline));t.check('timeout-or-unlimited',tapping.packet(0 if timeout else 1))
            t.event((0,1),1,advance(deadline+1));t.check('next-key',tapping.packet(0 if timeout else 1,4))
            t.event((0,1),0,advance(deadline+2));t.check('released',tapping.packet());results.append(t.run())
        # A long macro can skip the entire final window of a 16-bit timer.
        for timeout in (0,60000):
            t=setup(fw,f'settings-oneshot-long-gap-{timeout}',oneshot_timeout=timeout)
            t.map((0,0),0x52a1);t.map((0,1),4)
            t.commands+=fw.clock(100)
            t.event((0,0),1,100);t.event((0,0),0,100);t.check('armed',tapping.packet(1))
            t.commands+=fw.clock(66124)
            t.event((0,1),1,66124 & 65535);t.check('next-key',tapping.packet(0 if timeout else 1,4))
            t.event((0,1),0,66125 & 65535);t.check('released',tapping.packet())
            results.append(t.run())
    # Check real tap_code helpers consume each delay by comparing instruction
    # clocks with otherwise identical ROM-seeded records. No hardware ms claim.
    timings=[]
    for caps in (False,True):
        samples=[]
        for delay in (0,3):
            values={'caps_delay':delay} if caps else {'tap_delay':delay}
            t=setup(fw,f'settings-helper-delay-{caps}-{delay}',**values)
            code=0x39 if caps else 4
            t.commands+=['timer add helper','timer set helper 0','timer start helper']+fw.call('_tap_code',code)+['timer stop helper','timer get helper']
            t.check('helper-released',tapping.packet());r=t.run()
            import re
            log=(fw.output/(t.name+'.log')).read_text()
            clocks=[int(n) for n in re.findall(r'timer #\d+\("helper"\).*?\((\d+) clks\)',log)]
            if len(clocks)!=1:raise ValueError('Missing linked tap_code timer sample')
            r['helper_clocks']=clocks[0];samples.append(r);results.append(r)
        ok=samples[1]['helper_clocks']>samples[0]['helper_clocks']
        for sample in samples:sample['pass_'] &= ok
        timings.append(dict(caps=caps,zero_clocks=samples[0]['helper_clocks'],three_ms_clocks=samples[1]['helper_clocks'],pass_=ok))
    # Exercise basic and extended Vial macros, including the different
    # Caps Lock path. Down/Up pairs must never acquire a Tap delay.
    for name,body,field in (
        ('basic',[1,1,4],'tap_delay'),
        ('caps',[1,1,0x39],'caps_delay'),
        ('extended-caps',[1,5,0x39,2],'tap_delay'),
        ('down-up',[1,2,4,1,3,4],None),
    ):
        samples=[]
        for tap,caps in ((0,0),(3,0),(0,3)):
            t=setup(fw,f'settings-macro-delay-{name}-{tap}-{caps}',tap_delay=tap,caps_delay=caps)
            t.macro(body);t.check('released',tapping.packet());sample=t.run()
            if len(sample['macro_clock_samples'])!=1:raise ValueError('Missing macro timing')
            samples.append(sample);results.append(sample)
        base=samples[0]['macro_clock_samples'][0]
        if not samples[0]['hid_send_trace']:raise ValueError('Missing macro output')
        for sample,control in zip(samples[1:],('tap_delay','caps_delay')):
            clocks=sample['macro_clock_samples'][0]
            sample['pass_'] &= sample['hid_send_trace']==samples[0]['hid_send_trace']
            sample['pass_'] &= clocks>base if field==control else clocks==base
    return results,timings

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for option in ('build-dir','s51','output-dir'):p.add_argument('--'+option,type=Path,required=True)
    a=p.parse_args();fw=emitted.Firmware(a.build_dir.resolve(),a.s51.resolve(),a.output_dir.resolve())
    fw.address('_ak820_settings_init')
    tests,timings=cases(fw)
    for t in tests:t['pass']=t.pop('pass_')
    report=dict(level='exact linked C52 Vial 32-byte packet API, EEPROM batched cache and real handler timing consumers',image_sha256=hashlib.sha256(fw.image.read_bytes()).hexdigest(),runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),tests=tests,helper_delay_comparisons=timings,limits='Successful setters use preseeded clean target pages. A changed page must fail its nested flush on C52. ROM fixtures model restart. No physical flash, USB, IRQ overlap or physical latency proof.',pass_=all(t['pass'] for t in tests))
    report['pass']=report.pop('pass_');(fw.output/'results.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'pass':report['pass'],'tests':len(tests),'failed':[t['name'] for t in tests if not t['pass']]},indent=2));return int(not report['pass'])
if __name__=='__main__':raise SystemExit(main())
