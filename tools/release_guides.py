"""Guide and board-photo inputs to the reviewed firmware policy."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'qmk-8051-ak820' / 'util'))
import ak820_profiles

GUIDES = (
    'FEATURES', 'CONFIGURATION', 'INSTALL', 'MANUAL', 'COMBOS', 'SETTINGS-BACKUP', 'DIRECT',
    'BUILD-PROFILES', 'MODULE-MATRIX', 'STATUS', 'COMPACT-MOUSE-KEYS', 'COMPACT_AUTOSHIFT',
    'TAP-HOLD', 'GUI-CONTROL', 'COMPACT-DYNAMIC-MACROS', 'COMPACT-LEADER',
    'INDICATORS', 'MAC-PC', 'COMPACT-TAP-DANCE', 'COMPACT-KEY-OVERRIDES',
    'QMK-SETTINGS', 'MODULE-STORAGE', 'BUILD', 'CI', 'TESTING',
)

PUBLIC_GUIDES = (
    'README.md', 'docs/ru/README.md',
    *(f'docs/{lang}profiles/{name}.md' for lang in ('', 'ru/')
      for name in ('README', *ak820_profiles.RELEASE_PROFILES)),
    *(f'docs/{lang}{name}.md' for lang in ('', 'ru/') for name in GUIDES),
    'web/docs/OS-INDICATOR-PROTOCOL.md',
    'web/docs/ru/OS-INDICATOR-PROTOCOL.md',
)

PUBLIC_ASSETS = (
    'docs/images/banner.webp', 'docs/images/pcb.webp',
    'docs/images/controller.webp', 'docs/images/pcb-markings.webp',
)


def guide_files():
    """Return the fixed guide and README image allowlists after strict checks."""
    for name in (*PUBLIC_GUIDES, *PUBLIC_ASSETS):
        path = Path(name)
        allowed_root = (path.parts[0] == 'docs' or name == 'README.md' or name in (
            'web/docs/OS-INDICATOR-PROTOCOL.md',
            'web/docs/ru/OS-INDICATOR-PROTOCOL.md',
        ))
        if path.is_absolute() or '..' in path.parts or not allowed_root:
            raise ValueError('Unsafe public guide path: ' + name)
        source = ROOT / path
        current = ROOT
        has_symlink = False
        for part in path.parts:
            current = current / part
            has_symlink |= current.is_symlink()
        if has_symlink or not source.is_file():
            raise ValueError('Missing or unsafe public guide: ' + name)
        if name in PUBLIC_GUIDES:
            try:
                source.read_text(encoding='utf-8')
            except UnicodeError as error:
                raise ValueError('Invalid UTF-8 public guide: ' + name) from error
        elif source.suffix.lower() != '.webp':
            raise ValueError('Invalid public guide asset type: ' + name)
    return [*PUBLIC_GUIDES, *PUBLIC_ASSETS]
