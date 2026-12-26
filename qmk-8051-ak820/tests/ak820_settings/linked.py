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
           autoshift_flags=0,caps_word_language=0,oneshot_timeout=0,leader=300,version=3):
    if version==1:
        header=b'QS\x01\x0b\x3f';tail=bytes(6)
    elif version==2:
        header=b'QS\x02\x0f\x7f';tail=(bytes([autoshift_flags,caps_word_language])+
                                        oneshot_timeout.to_bytes(2,'little')+bytes(2))
    else:
        header=b'QS\x03\x11\xff';tail=(bytes([autoshift_flags,caps_word_language])+
                                        oneshot_timeout.to_bytes(2,'little')+leader.to_bytes(2,'little'))
    result=bytearray(header+bytes([grave]))
    for value in (combo,tapping_term,tap_delay,caps_delay,autoshift):result+=value.to_bytes(2,'little')
    result+=tail
    result+=binascii.crc_hqx(result,0xffff).to_bytes(2,'little')
    assert len(result)==24
    return list(result)

def setup(fw,name,**values):
    t=tapping.Trace(fw,name)
    t.settings_record=record(**values)
    if values.get('version',3)!=3:t.settings_record=record(caps_word_language=1)
    t.commands += [emitted.memory('rom',0xc700+0x6a8,record(**values))]+fw.call('_ak820_settings_init')
    return t

def observe(t,label,address,expected,space='xram'):
    if address==BUFFER:address=t.fw.address('_raw_buffer')+1
    label += '@'
    alias='_settings_fixture_'+label;t.fw.symbols[alias]=address;t.fw.symbol_spaces[alias]=space
    t.commands+=t.fw.dump(label,space,address,len(expected));t.expected.append((label,alias,list(expected)))

def api(t,operation,qsid=0,data=None,expected=0,label='api'):
    fw=t.fw
    opcode={'query':9,'get':10,'set':11,'reset':12}[operation]
    packet=[0xfe,opcode,qsid&255,qsid>>8]+[0xa5]*28
    if data is not None:packet[4:4+len(data)]=data
    t.commands+=fw.write('_raw_buffer',packet)
    t.commands+=fw.write('_vial_handle_cmd_PARM_2',[32])
    t.commands+=fw.call('_vial_handle_cmd',fw.address('_raw_buffer'))
    if operation!='query':
        # The transport changes only status plus the width bytes of a Get.
        reply=packet[:];reply[0]=expected&255
        if operation=='get' and expected==0:
            positions={1:5,2:6,3:16,4:14,6:18,7:8,18:10,19:12,22:17,23:20}
            pos=positions[qsid];width=1 if qsid in (1,3,22) else 2
            reply[1:1+width]=t.settings_record[pos:pos+width]
        if operation=='reset' and expected==0:t.settings_record=record(caps_word_language=1)
        if operation=='set' and expected==0:
            positions={1:5,2:6,3:16,4:14,6:18,7:8,18:10,19:12,22:17,23:20}
            pos=positions[qsid];width=1 if qsid in (1,3,22) else 2
            t.settings_record[pos:pos+width]=data[:width]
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
    ids=[1,2]+([3,4] if has_autoshift else [])+([6] if has_oneshot else [])+[7,18,19,22]
    has_leader='_ak820_leader_process' in fw.symbols
    if has_leader:ids += [23]
    # Exercise the public OEM conversion against the exact linked image, then
    # initialize the actual C implementation with the generated record.
    packer=tapping.packer
    ihx_path=fw.build/'ajazz_ak820_vial.ihx'
    map_path=fw.build/'ajazz_ak820_vial.map'
    code=packer.read_ihex(ihx_path)
    nvm,_migration=packer.nvm_for_target(
        packer.empty_nvm(),packer.BUILD_ID,target_build_id=packer.EXTENSION_BUILD_ID,
        code=code,map_bytes=map_path.read_bytes())
    marker_address=fw.address('_ak820_leader_default_marker')
    marker=bytes(fw.code[marker_address+i] for i in range(6))
    if marker[:4]!=b'AKL\x01':raise ValueError('Invalid linked Leader default marker')
    leader=int.from_bytes(marker[4:6],'little')
    generated=list(nvm[0x6a8:0x6c0])
    if generated!=record(caps_word_language=1,leader=leader):
        raise ValueError('OEM conversion settings differ from linked defaults')
    converted=tapping.Trace(fw,'settings-oem-conversion-linked-init')
    converted.settings_record=generated
    converted.commands += [emitted.memory('rom',0xc700+0x6a8,generated)]+fw.call('_ak820_settings_init')
    observe(converted,'no-schema-fault',fw.address('_storage_failed'),[0],fw.symbol_space('_storage_failed'))
    for qsid,value,width in [(1,0,1),(2,40,2),(7,200,2),(18,0,2),(19,80,2),(22,1,1)]+([(3,0,1),(4,175,2)] if has_autoshift else [])+([(6,0,2)] if has_oneshot else [])+([(23,leader,2)] if has_leader else []):
        api(converted,'get',qsid,label=f'converted-get-{qsid}')
        observe(converted,f'converted-value-{qsid}',BUFFER,list(value.to_bytes(width,'little')))
    results.append(converted.run())
    api(t,'query',0,label='query')
    expected=sum(([v,0] for v in ids),[])+[255]*(32-len(ids)*2)
    observe(t,'query-values',fw.address('_raw_buffer'),expected)
    fields=[(1,0,1),(2,40,2),(7,200,2),(18,0,2),(19,80,2),(22,0,1)]
    if has_autoshift:fields += [(3,0,1),(4,175,2)]
    if has_oneshot:fields += [(6,0,2)]
    for qsid,value,width in fields:
        api(t,'get',qsid,label=f'get-{qsid}')
        observe(t,f'value-{qsid}',BUFFER,list(value.to_bytes(width,'little')))
    unsupported=(0,5,8,21,0x101,0xffff)+(23,)if not has_leader else(0,5,8,21,0x101,0xffff)
    if has_leader:
        api(t,'get',23,label='get-23');observe(t,'value-23',BUFFER,[300&255,300>>8])
    for qsid in unsupported:
        api(t,'get',qsid,expected=-1,label=f'get-unsupported-{qsid}')
        api(t,'set',qsid,[40,0],expected=-1,label=f'set-unsupported-{qsid}')
    for qsid in (1,2,21,22,0x100,0xffff):
        api(t,'query',qsid,label=f'query-after-{qsid}')
        wanted=sum(([v,0] for v in ids if v>qsid),[])
        observe(t,f'query-after-{qsid}-full-packet',fw.address('_raw_buffer'),wanted+[255]*(32-len(wanted)))
    for qsid,data in [(1,[16]),(2,[0,0]),(3,[2]),(6,[49,117]),(7,[233,3]),(18,[101,0]),(19,[101,0]),(22,[2])]:
        api(t,'set',qsid,data,expected=-1,label=f'invalid-{qsid}')
    observe(t,'no-dirty-page',fw.address('_page_dirty'),[0],fw.symbol_space('_page_dirty'));results.append(t.run())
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
    page=[0x5a]*40+record(caps_word_language=1)
    t.commands += [emitted.memory('rom',0xc700+0x680,page)]
    t.commands+=fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x6a8//64)+fw.write('_page_valid',[1])+fw.write('_batch_depth',[1])
    api(t,'reset',label='reset-packet')
    t.check_memory('reset-cached-record','_page_data',0,[0x5a]*40+record(caps_word_language=1))
    api(t,'get',2,label='reset-value');observe(t,'reset-combo',BUFFER,[40,0])
    results.append(t.run())
    for version in (1,2):
        t=setup(fw,f'settings-reject-v{version}',version=version,combo=60)
        observe(t,'older-schema-fault',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
        api(t,'get',2,label='default-value');observe(t,'default-combo',BUFFER,[40,0])
        api(t,'set',2,[60,0],expected=-1,label='refuse-migration')
        observe(t,'unchanged-record',0xc700+0x6a8,record(version=version,combo=60),'rom')
        observe(t,'no-dirty-page',fw.address('_page_dirty'),[0],fw.symbol_space('_page_dirty'))
        results.append(t.run())
    t=setup(fw,'settings-outer-batch-flush-failure')
    t.commands+=fw.write('_batch_depth',[1])+[emitted.memory('sfr',0x86,[0])]
    api(t,'set',2,[60,0],expected=-1,label='batch-flush-fault')
    observe(t,'failure-before-reply',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
    observe(t,'outer-batch-retained',fw.address('_batch_depth'),[1],fw.symbol_space('_batch_depth'))
    api(t,'get',2,label='old-runtime');observe(t,'unchanged-value',BUFFER,[40,0])
    observe(t,'unchanged-ROM',0xc700+0x6a8,record(),'rom')
    results.append(t.run())
    t=setup(fw,'settings-noop-and-batched-transaction')
    t.map((0,0),4);t.event((0,0),1,100)
    api(t,'set',2,[40,0],label='unchanged')
    t.check('noop-retains-owner',tapping.packet(0,4))
    page=[0x5a]*40+record(combo=60)
    t.commands += [emitted.memory('rom',0xc700+0x680,page)]
    t.commands+=fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x6a8//64)+fw.write('_page_valid',[1])+fw.write('_batch_depth',[1])
    api(t,'set',2,[60,0],label='batch-set')
    t.check('changed-cancels-owner',tapping.packet())
    t.check_memory('cached-record','_page_data',0,[0x5a]*40+record(combo=60))
    observe(t,'clean-cache',fw.address('_page_dirty'),[0],fw.symbol_space('_page_dirty'))
    api(t,'get',2,label='get-changed');observe(t,'changed-value',BUFFER,[60,0])
    t.event((0,0),1,110);t.check('held-source-blocked',tapping.packet())
    t.event((0,0),0,120);t.event((0,0),1,130);t.check('fresh-source',tapping.packet(0,4))
    results.append(t.run())
    t=setup(fw,'settings-malformed-reboot')
    bad=record(combo=60);bad[6]^=1
    t.settings_record=record(caps_word_language=1)
    t.commands += [emitted.memory('rom',0xc700+0x6a8,bad)]+fw.call('_ak820_settings_init')
    observe(t,'schema-fault',fw.address('_storage_failed'),[1],fw.symbol_space('_storage_failed'))
    api(t,'get',2,label='fault-default-get');observe(t,'fault-default-value',BUFFER,[40,0])
    api(t,'set',2,[60,0],expected=-1,label='fault-refuses-write');results.append(t.run())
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
    t=setup(fw,'settings-tapping-consumer',tapping_term=60)
    t.map((0,0),0x2104);t.event((0,0),1,100);t.tick(159);t.check('early',tapping.packet())
    t.tick(160);t.check('new-threshold',tapping.packet(1));t.event((0,0),0,170);t.check('released',tapping.packet());results.append(t.run())
    if '_ak820_combo_reload' in fw.symbols:
        t=setup(fw,'settings-combo-consumer',combo=20)
        t.commands += [emitted.memory('rom',0xc700+0x658,[4,0,5,0,0x20,8,1,0,6,0])]+fw.call('_ak820_combo_reload')
        t.map((0,0),4);t.event((0,0),1,100);t.tick(119);t.check('combo-waiting',tapping.packet())
        t.tick(120);t.check('combo-flush-at-setting',tapping.packet(0,4));t.event((0,0),0,130);t.check('combo-released',tapping.packet());results.append(t.run())
    if has_autoshift:
        # Seed the simulator's cache and ROM with the target page: the generic
        # C52 cannot emulate a successful physical flash transaction.
        t=setup(fw,'settings-autoshift-qsid-selection-and-reset')
        t.map((0,0),4);t.event((0,0),1,100);t.check('default-immediate',tapping.packet(0,4));t.event((0,0),0,110)
        page=[0x5a]*40+record(autoshift_flags=1)
        t.commands += [emitted.memory('rom',0xc700+0x680,page)]
        t.commands += fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x6a8//64)+fw.write('_page_valid',[1])+fw.write('_batch_depth',[1])
        api(t,'set',3,[1],label='enable-qsid')
        observe(t,'enabled-applied',fw.address('_as_flags'),[1],fw.symbol_space('_as_flags'))
        t.commands += fw.call('_ak820_settings_init')
        observe(t,'enabled-after-init',fw.address('_as_flags'),[1],fw.symbol_space('_as_flags'))
        api(t,'set',3,[2],expected=-1,label='invalid-qsid')
        observe(t,'invalid-keeps-selection',fw.address('_as_flags'),[1],fw.symbol_space('_as_flags'))
        t.event((0,0),1,200);t.check('enabled-defers',tapping.packet());t.tick(375);t.check('enabled-shifts',tapping.packet(2,4));t.event((0,0),0,380)
        page=[0x5a]*40+record(caps_word_language=1)
        t.commands += [emitted.memory('rom',0xc700+0x680,page)]
        t.commands += fw.write('_page_data',page)+fw.write_scalar('_cached_page',0x6a8//64)+fw.write('_page_valid',[1])
        api(t,'reset',label='reset-selection')
        observe(t,'reset-disabled',fw.address('_as_flags'),[0],fw.symbol_space('_as_flags'))
        t.commands += fw.call('_ak820_settings_init')
        observe(t,'reset-after-init',fw.address('_as_flags'),[0],fw.symbol_space('_as_flags'))
        t.event((0,0),1,500);t.check('reset-immediate',tapping.packet(0,4));t.event((0,0),0,510)
        results.append(t.run())
        t=setup(fw,'settings-autoshift-qsid-write-failure',autoshift_flags=1)
        t.commands += [emitted.memory('sfr',0x86,[0])]
        api(t,'set',3,[0],expected=-1,label='failed-disable')
        observe(t,'failure-keeps-selection',fw.address('_as_flags'),[1],fw.symbol_space('_as_flags'))
        api(t,'reset',expected=-1,label='failed-reset')
        observe(t,'failed-reset-keeps-selection',fw.address('_as_flags'),[1],fw.symbol_space('_as_flags'))
        results.append(t.run())
        t=setup(fw,'settings-autoshift-consumer',autoshift=60)
        t.map((0,0),4);t.map((0,1),0x7c13)
        t.event((0,1),1,90);t.event((0,1),0,91)
        t.event((0,0),1,100);t.tick(159);t.check('as-early',tapping.packet())
        t.tick(160);t.check('as-new-threshold',tapping.packet(2,4))
        t.event((0,0),0,170);t.check('as-released',tapping.packet());results.append(t.run())
        for flags,code,shifted in ((0,4,False),(1,4,True),(17,4,False),(9,0x1e,False),(5,0x2f,False)):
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
        for timeout,start in ((0,100),(60,100),(60,65500)):
            t=setup(fw,f'settings-oneshot-timeout-{timeout}-{start}',oneshot_timeout=timeout)
            t.map((0,0),0x52a1);t.map((0,1),4)
            t.commands+=fw.clock(start)
            t.event((0,0),1,start);t.event((0,0),0,start)
            t.tick((start+59)&65535);t.check('queued-before-deadline',tapping.packet(1))
            t.tick((start+60)&65535);t.check('timeout-or-unlimited',tapping.packet(0 if timeout else 1))
            t.event((0,1),1,(start+61)&65535);t.check('next-key',tapping.packet(0 if timeout else 1,4))
            t.event((0,1),0,(start+62)&65535);t.check('released',tapping.packet());results.append(t.run())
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
