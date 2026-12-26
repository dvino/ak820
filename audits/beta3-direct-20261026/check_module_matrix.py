"""Check both documented module matrices against the current profile registry."""
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'qmk-8051-ak820/util'))
import ak820_profiles as profiles

names = profiles.RELEASE_PROFILES
enabled = {name: set(profiles.configuration(name)['optional_features']) for name in names}
modules = set().union(*enabled.values())
documents = {}
for relative in ('docs/MODULE-MATRIX.md', 'docs/ru/MODULE-MATRIX.md'):
    path = ROOT / relative
    table = [[cell.strip() for cell in line.strip('|').split('|')]
             for line in path.read_text(encoding='utf-8').splitlines() if line.startswith('| ')]
    if len(table) != len(modules) + 2 or table[0][2:] != list(names):
        raise ValueError('Module table size or profile order differs in ' + relative)
    rows = {}
    for cells in table[2:]:
        if len(cells) != len(names) + 2 or not re.fullmatch(r'\[.+\]\(.+\)', cells[0]):
            raise ValueError('Missing module guide or invalid row in ' + relative)
        match = re.fullmatch(r'`([a-z0-9-]+)`', cells[1])
        if not match or match[1] not in modules or match[1] in rows:
            raise ValueError('Unknown or duplicate module in ' + relative + ' ' + cells[1])
        module = match[1]
        rows[module] = cells[2:]
        if rows[module] != ['✓' if module in enabled[name] else '—' for name in names]:
            raise ValueError('Feature availability differs in ' + relative + ' ' + module)
    documents[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
result = {'passed': True, 'profiles': list(names), 'modules': sorted(modules),
          'document_sha256': documents, 'physical_device_commands': 0}
Path(__file__).with_name('module-matrix-check.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
