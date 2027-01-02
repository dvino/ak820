"""Check entry paths outside SDAS listings after exact-image runtime validation."""
import preserved
from link import IMAGE, load_json, require, sha, short

ROOTS = {'_main', '_ak820_timer_irq', '_USB_DeviceInterrupt', '_ak820_led_irq'}


def startup_rows(external):
    """The SDCC init call, RAM clear loops and an external startup stub."""
    rows = {}
    for start, code in (
        (0x3078, f'12{external:04x} e582 6003 023070'),
        (0x30ae, 'e4 78ff f6 d8fd 7800 e8 4400 600a 7940 75a004 e4 f3 09 d8fc '
                 '7820 e8 440b 600c 790c 900440 e4 f0 a3 d8fc d9fa'),
        (external, '758200 22'),
    ):
        for instruction in code.split():
            data = bytes.fromhex(instruction)
            require(start not in rows, 'Overlapping startup code')
            rows[start] = data
            start += len(data)
    return rows


def validate_paths(stack, boot, listed, data, symbols, protected):
    roots = stack['roots']
    require(set(roots) == ROOTS and all(v['bound'] is not None and not v['unresolved']
                                      for v in roots.values()), 'Incomplete runtime paths')
    require(not stack['proved_rom_pointer_thunks'] and not stack['proved_guarded_rom_callbacks'],
            'Indirect return needs an entry proof')
    for root, details in roots.items():
        reachable = set(details['reachable'])
        require(reachable <= listed, 'Unlisted instruction reachable from ' + root)
        if root != '_main':
            require(not (protected & reachable), 'Interrupt enters an edited sequence')
    # The separately validated CRT proof stops at the single call to main.
    # No startup path may touch a sequence, even its first instruction.
    early = set(boot['reachable'])
    require(not (protected & early), 'Startup enters an edited sequence')
    missing = early - listed
    expected = startup_rows(symbols['___sdcc_external_startup'])
    require(missing == set(expected), 'Unexpected unlisted startup path')
    for pc, raw in expected.items():
        require(all(data.get(pc + i) == value and pc + i not in protected
                    for i, value in enumerate(raw)), 'Unlisted startup instruction changed')
    return dict(startup_instructions=len(early), unlisted_runtime=0,
                unlisted_startup={f'{pc:04x}': raw.hex() for pc, raw in expected.items()})


def check(build, changed):
    """Use only the reports already bound to this link by measure.verify."""
    image = build / IMAGE
    code = short.ihx_bytes(image)
    modules = short.modules(build / 'dce', code)
    symbols = short.code_symbols(image.with_suffix('.map'))
    entries = preserved._entries(modules, symbols, code)
    stack, boot = [load_json(build / name) for name in ('runtime-stack.json', 'startup.json')]
    require(stack['identity'] == boot['identity'] and stack['identity']['ihx_sha256'] == sha(image)
            and stack['identity']['map_sha256'] == sha(image.with_suffix('.map')),
            'Unbound entry evidence')
    listed = set(preserved._index(modules))
    protected, sites = set(), []
    for name, function, callee, line, regs, middle in preserved.SITES:
        module = modules[name]
        call = module.instructions[line-1]
        preserved._call(module, call, function, callee, symbols)
        width = 0 if changed else 2 * len(regs)
        start = call.address - width
        end = call.address + len(call.data) + len(bytes.fromhex(middle)) + width
        if not changed:
            for i, reg in enumerate(regs):
                push = bytes((0xc0, int(reg)))
                pop = bytes((0xd0, int(reg)))
                require(all(code.get(start + 2*i + j) == push[j] and
                            code.get(end - 2*i - 2 + j) == pop[j] for j in (0, 1)),
                        'Control register pair changed')
        require(not entries.intersection(range(start + 1, end)) and
                not protected.intersection(range(start, end)), 'Side entry or overlapping calls')
        protected.update(range(start, end))
        sites.append(dict(module=name, line=line, start=start, end_exclusive=end))
    result = validate_paths(stack, boot, listed, code, symbols, protected)
    return dict(result, changed=changed, sites=sites, ihx=sha(image),
                stack_sha256=sha(build / 'runtime-stack.json'), startup_sha256=sha(build / 'startup.json'))
