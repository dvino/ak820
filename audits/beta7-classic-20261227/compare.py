#!/usr/bin/env python3
"""Compare two latency.json files; offline C52 costs, not physical latency."""
import argparse
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('baseline', type=Path)
p.add_argument('candidate', type=Path)
args = p.parse_args()
a, b = [json.loads(path.read_text()) for path in (args.baseline, args.candidate)]
for key in ('format', 'unit', 'scope', 'profile', 'auto_shift', 'simulator_sha256', 'runner_sha256', 'hardware_validated', 'physical_device_commands'):
    if a[key] != b[key]:
        raise ValueError(f'Incompatible {key}: {a[key]!r} vs {b[key]!r}')
if a['auto_shift'] != 'disabled-default' or a['hardware_validated'] or a['physical_device_commands']:
    raise ValueError('Expected disabled-by-default offline fixtures')
if (a['nvm_base'], b['nvm_base']) != (0xc700, 0xd700):
    raise ValueError('Expected beta.6 and beta.7 NVM fixtures')
print('C52 machine cycles; synthetic MMIO, no asynchronous IRQ or host scheduling')
print('baseline IHX', a['ihx_sha256'], 'map', a['map_sha256'], 'helper', a['helper_sha256'])
print('candidate IHX', b['ihx_sha256'], 'map', b['map_sha256'], 'helper', b['helper_sha256'])
print('path\tbaseline\tcandidate\tdelta\tpercent')
def compare(x, y, path):
    if isinstance(x, dict) and isinstance(y, dict):
        if x.keys() != y.keys():
            raise ValueError(f'Different paths: {path}')
        for k in sorted(x): compare(x[k], y[k], f'{path}.{k}')
    elif isinstance(x, list) and isinstance(y, list):
        if len(x) != len(y): raise ValueError(f'Different sample counts: {path}')
        for i, (v, w) in enumerate(zip(x, y)): compare(v, w, f'{path}[{i}]')
    elif type(x) is int and type(y) is int and x > 0 and y > 0:
        print(f'{path}\t{x}\t{y}\t{y-x:+d}\t{(y-x)*100/x:+.2f}%')
    else:
        raise ValueError(f'Unexpected samples: {path}')
for key in ('keys', 'encoder', 'factory_volume', 'loops', 'rgb_frame_loops', 'led_handler_rows', 'direct_led_handler_rows', 'busy_ep1', 'usb_ea_masked'):
    compare(a[key], b[key], key)
