#!/usr/bin/env python3
"""Assemble beta catalog assets from exact, independently approved bundles."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import io
import json
import re
import sys
import tempfile
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'qmk-8051-ak820'
sys.path.insert(0, str(SOURCE / 'util'))
sys.path.insert(0, str(ROOT / 'tools' / 'installer'))
import settings_backup as settings
import ak820
import ak820_profiles
import configure_firmware
import ak820_beta_transition_policy as transition_policy
import pack_ak820
import ak820_leader_marker
from build_ci_release import PUBLIC_FILES as CI_PUBLIC_FILES, release_profile_names
from build_windows_installer import guide_files
from ak820_release_manifest import HOST_FILES

RELEASE_TAG = 'v0.7.0-beta.1'
FORMAT = 'ak820-beta-release-catalog-1'
RELEASE_PROFILES = release_profile_names()

PYTHON_PACKAGE_FILES = tuple(sorted(HOST_FILES | {
    'AK820.cmd', 'AK820.sh', 'tools/installer/ak820.py',
    'tools/installer/settings_backup.py', 'tools/installer/settings_workflow.py',
    'tools/installer/i18n.py', 'tools/installer/profile-catalog.json',
    'tools/installer/settings-catalog.json', 'tools/installer/requirements.txt',
    'tools/installer/70-ak820.rules',
}))

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode() + b'\n'

def standalone_guide(source: Path) -> bytes:
    """Keep relative guide links valid when the copy lives at archive root."""
    text = source.read_text(encoding='utf-8')
    base = source.parent.relative_to(ROOT)
    def replace(match):
        target = match.group(2)
        if target.startswith(('#', '/', 'http:', 'https:', 'mailto:')):
            return match.group(0)
        path, separator, fragment = target.partition('#')
        import posixpath
        rebased = posixpath.normpath(base.as_posix() + '/' + path)
        if rebased == '..' or rebased.startswith('../'):
            raise ValueError('Standalone guide link escapes the archive')
        return match.group(1) + rebased + (separator + fragment if separator else '') + ')'
    return re.sub(r'(\[[^\]\n]*\]\()([^\s)]+)\)', replace, text).encode('utf-8')


def _safe_name(name: str) -> str:
    parts = name.split('/') if isinstance(name, str) else []
    if (not name or name.startswith('/') or '\\' in name or
            any(part in ('', '.', '..') for part in parts) or '/'.join(parts) != name):
        raise ValueError('Unsafe archive path: ' + repr(name))
    return name

def _checked_file(base: Path, name: str) -> Path:
    """Resolve one relative file while rejecting symlinks at every component."""
    _safe_name(name)
    base = Path(base).resolve(strict=True)
    path = base
    for part in name.split('/'):
        path = path / part
        if path.is_symlink():
            raise ValueError('Symlink in protected path: ' + name)
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(base) or not resolved.is_file():
        raise ValueError('Protected path escapes its root or is not a file: ' + name)
    return resolved

def _checked_bundle(bundle: Path) -> Path:
    """Require the bundle itself and its ancestors to be ordinary directories."""
    candidate = Path(bundle).absolute()
    try:
        relative = candidate.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError('Bundle must remain inside the repository root') from exc
    current = ROOT
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlink in bundle path: ' + str(current))
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(ROOT.resolve()) or not resolved.is_dir():
        raise ValueError('Bundle escapes the repository root or is not a directory')
    return resolved

def approved_files(context) -> dict[str, bytes]:
    """Bind all package bytes to the installer snapshot reviewed for this image."""
    bundle = _checked_bundle(context.bundle)
    snapshot = context.snapshot
    manifest = context.manifest
    if (snapshot is None or snapshot.approval_bytes is None or snapshot.manifest != manifest
            or set(snapshot.files) != set(manifest['files'])):
        raise ValueError('Missing or inconsistent approved snapshot: ' + context.profile)
    files = {**snapshot.files, 'installer-release.json': snapshot.manifest_bytes,
             'approved-release.json': snapshot.approval_bytes}
    for name, data in files.items():
        if _checked_file(bundle, name).read_bytes() != data:
            raise ValueError('Approved bundle file changed: ' + context.profile + '/' + name)
        if name in manifest['files'] and manifest['files'][name] != {'sha256': sha(data), 'size': len(data)}:
            raise ValueError('Approved bundle hash/size mismatch: ' + name)
    return files


def python_package_files(contexts, payload) -> dict[str, bytes]:
    """Use the same approved profile and guide bytes as the companion catalog."""
    files = {name: _checked_file(ROOT, name).read_bytes() for name in PYTHON_PACKAGE_FILES}
    files.update({name: payload[name] for name in (*guide_files(), 'INSTALL-en.md', 'INSTALL-ru.md')})
    for context in contexts:
        if any(files[name] != context.snapshot.host_files[name] for name in HOST_FILES):
            raise ValueError('Host code changed after release approval: ' + context.profile)
        for name in ('installer-release.json', *context.manifest['files'], 'approved-release.json'):
            files[f'releases/beta0701/{context.profile}/{name}'] = payload[f'profiles/{context.profile}/{name}']
    return files


def write_python_packages(stage: Path, files: dict[str, bytes]) -> dict[str, str]:
    """Write deterministic source-only Windows ZIP and Linux tar.gz packages."""
    windows = stage / 'AK820-Windows.zip'
    with zipfile.ZipFile(windows, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo('AK820-Python/' + _safe_name(name), (1980,1,1,0,0,0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    linux = stage / 'AK820-Linux-x86_64.tar.gz'
    with linux.open('wb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode='w', format=tarfile.PAX_FORMAT) as archive:
                for name, data in sorted(files.items()):
                    info = tarfile.TarInfo('AK820-Python/' + _safe_name(name))
                    info.size = len(data)
                    info.mode = 0o755 if name == 'AK820.sh' else 0o644
                    info.mtime = 0
                    archive.addfile(info, io.BytesIO(data))
    checksums = {}
    for name in (windows.name, linux.name):
        digest = sha((stage / name).read_bytes())
        (stage / (name + '.sha256')).write_text(f'{digest}  {name}\n', encoding='ascii')
        checksums[name] = digest
    return checksums

def _identity_from_bundle(context) -> tuple[dict, dict]:
    manifest = context.manifest
    files = manifest.get('files')
    if not isinstance(files, dict) or set(files) != set(CI_PUBLIC_FILES) - {'installer-release.json'}:
        raise ValueError('Approved profile bundle has an unexpected public dependency set: ' + context.profile)
    report_bytes = context.snapshot.files['reports/build-report.json']
    report = json.loads(report_bytes)
    configuration = report.get('configuration')
    expected_configuration = ak820_profiles.configuration(context.profile)
    if report.get('keyboard') != 'ajazz/ak820' or report.get('keymap') != 'vial':
        raise ValueError('Bundle is not the AK820 Vial target: ' + context.profile)
    if configuration != expected_configuration:
        raise ValueError('Bundle build configuration differs from selected profile: ' + context.profile)
    if configuration['nvm_schema'] != pack_ak820.EXTENSION_BUILD_ID:
        raise ValueError('Beta.1 requires the exact schema 04 build configuration: ' + context.profile)
    sources = report.get('sources')
    if not isinstance(sources, list):
        raise ValueError('Build report lacks source identity: ' + context.profile)
    identity = {
        'profile': context.profile,
        'configuration_sha256': sha(configure_firmware.canonical(configuration)),
        'ihx_sha256': files['firmware/application.ihx']['sha256'],
        'map_sha256': files['firmware/application.map']['sha256'],
        'mem_sha256': files['firmware/application.mem']['sha256'],
        'build_report_sha256': files['reports/build-report.json']['sha256'],
        'source_manifest_sha256': sha(configure_firmware.canonical(sources)),
        'compiler_sha256': report.get('compiler_sha256'),
        'nvm_schema': configuration['nvm_schema'],
    }
    if (not identity['compiler_sha256'] or report.get('build_id') != identity['nvm_schema']
            or report.get('hardware_validated') is not False):
        raise ValueError('Build report does not identify an exact release image: ' + context.profile)
    return identity, configuration


def validate_profile_links(payload: dict[str, bytes], contexts,
                           settings_catalog: dict, capability_catalog: dict,
                           module_descriptions: dict | bytes | None = None) -> None:
    """Bind every published matrix/capability row to its exact approved bundle."""
    import firmware_matrix
    import build_capability_catalog as capability_builder
    names = tuple(context.profile for context in contexts)
    if names != RELEASE_PROFILES or len(set(names)) != len(RELEASE_PROFILES):
        raise ValueError('Approved contexts must be exactly the unique release profiles in catalog order')
    matrix = json.loads(payload['firmware-matrix.json'])
    settings_catalog = settings_catalog if isinstance(settings_catalog, dict) else json.loads(settings_catalog)
    capability_catalog = capability_catalog if isinstance(capability_catalog, dict) else json.loads(capability_catalog)
    if module_descriptions is not None:
        validate_module_descriptions(module_descriptions)
    rows = matrix.get('profiles')
    settings_rows = settings_catalog.get('profiles')
    images = capability_catalog.get('images')
    if (not isinstance(rows, list) or tuple(row.get('profile') for row in rows) != RELEASE_PROFILES
            or not isinstance(settings_rows, list)
            or tuple(row.get('profile') for row in settings_rows) != RELEASE_PROFILES
            or not isinstance(images, list) or len(images) != len(RELEASE_PROFILES)
            or any(not isinstance(row, dict) for row in images)
            or len({row.get('profile') for row in images}) != len(RELEASE_PROFILES)
            or {row.get('profile') for row in images} != set(RELEASE_PROFILES)):
        raise ValueError('Matrix/settings catalogs need ordered release profiles; capability catalog needs unique release profiles')
    settings_rows = {row['profile']: row for row in settings_rows}
    matrix_rows = {row['profile']: row for row in rows}
    image_rows = {row['profile']: row for row in images}
    transition_policy.validate_catalog_scope(settings_catalog)
    settings._catalog_images(settings_catalog)
    for context in contexts:
        profile = context.profile
        expected_identity, configuration = _identity_from_bundle(context)
        row, static = matrix_rows[profile], settings_rows[profile]
        expected_features = firmware_matrix.default_row(profile)
        settings_identity = static.get('settings_identity')
        if (not isinstance(settings_identity, dict)
                or row.get('configuration') != configuration or row.get('identity') != expected_identity
                or row.get('optional_features') != expected_features['optional_features']
                or row.get('capabilities') != expected_features['capabilities']
                or row.get('settings_identity') != settings_identity
                or settings_identity.get('ihx_sha256') != expected_identity['ihx_sha256']
                or settings_identity.get('nvm_schema') != configuration['nvm_schema']
                or static.get('configuration') != configuration):
            raise ValueError('Matrix or settings identity differs from approved image: ' + profile)
        image = image_rows[profile]
        files = context.snapshot.files
        code = pack_ak820.parse_ihex_bytes(files['firmware/application.ihx'])
        if settings_identity.get('settings_record_version') == 3:
            marker = ak820_leader_marker.extract_linked(files['firmware/application.map'].decode('ascii'), code)
            if marker != settings_identity.get('leader_default'):
                raise ValueError('Leader default differs from approved image: ' + profile)
        sources = json.loads(files['reports/build-report.json'])['sources']
        limits = capability_builder.fixed_limits_from_sources(sources)
        expected = {
            'build_identity': expected_identity,
            'settings_schema': configuration['nvm_schema'],
            'code_identity': capability_builder.code_identity(code),
            'features': sorted(configuration['base_features'] + configuration['optional_features']),
            'fixed_limits': limits,
            'runtime_qmk_settings': configuration['runtime_qmk_settings'],
            'runtime_ak820_settings': configuration.get('runtime_ak820_settings', []),
            'timing_ms': configuration['timing_ms'],
            'module_storage': capability_builder.module_contract(configuration, limits,
                leader_default=settings_identity.get('leader_default')),
            'compatible_transitions': [],
        }
        if canonical({key: image.get(key) for key in expected}) != canonical(expected):
            raise ValueError('Capability image differs from approved profile: ' + profile)
        for suffix in ('ihx', 'map', 'mem'):
            path = f'profiles/{profile}/firmware/application.{suffix}'
            if path not in payload or sha(payload[path]) != expected_identity[suffix + '_sha256']:
                raise ValueError('Catalog profile firmware does not match approved image: ' + profile + '.' + suffix)


def validate_module_descriptions(value: dict | bytes) -> None:
    """Require module descriptions to cover the exact registry without dropping prose."""
    if isinstance(value, bytes):
        value = json.loads(value)
    import ak820_profiles
    descriptions = value.get('features')
    profiles = value.get('profiles')
    if (not isinstance(value, dict) or not isinstance(descriptions, list)
            or not isinstance(profiles, list) or len(profiles) != len(RELEASE_PROFILES)
            or any(not isinstance(row, dict) for row in profiles)):
        raise ValueError('Module descriptions must define the release profiles and a feature list')
    profile_ids = [row.get('id', row.get('profile')) for row in profiles]
    if len(set(profile_ids)) != len(RELEASE_PROFILES) or set(profile_ids) != set(RELEASE_PROFILES):
        raise ValueError('Module descriptions must define every release profile exactly once')
    feature_ids = [row.get('id') for row in descriptions if isinstance(row, dict)]
    expected_feature_ids = set()
    for profile in RELEASE_PROFILES:
        configuration = ak820_profiles.configuration(profile)
        features = sorted(configuration['base_features'] + configuration['optional_features'])
        row = profiles[profile_ids.index(profile)]
        if (row.get('profile', profile) != profile
                or row.get('configuration') != configuration
                or row.get('features') != features
                or row.get('optional_features') != configuration['optional_features']
                or row.get('default', profile == 'main') != (profile == 'main')):
            raise ValueError('Module description profile configuration/features differ from registry: ' + profile)
        expected_feature_ids.update(features)
    if (len(feature_ids) != len(set(feature_ids)) or not all(isinstance(name, str) for name in feature_ids)
            or not expected_feature_ids <= set(feature_ids)):
        raise ValueError('Module descriptions omit or duplicate a registered feature')

def build(bundles_root: Path, output: Path, tag: str) -> dict:
    if tag != RELEASE_TAG:
        raise ValueError('Expected the exact package tag ' + RELEASE_TAG)
    archive_name = 'AK820-Beta0701-Catalog.zip'
    contexts = ak820.release_contexts(approved=True)
    profile_ids = [context.profile for context in contexts]
    if tuple(profile_ids) != RELEASE_PROFILES or len(set(profile_ids)) != len(RELEASE_PROFILES):
        raise ValueError('Approved contexts differ from the exact ordered release catalog')
    bundles_root = Path(bundles_root).resolve(strict=True)
    for context in contexts:
        if not context.bundle.resolve(strict=True).is_relative_to(bundles_root):
            raise ValueError('Approved profile bundle is outside the supplied bundles root')
    payload = {name: (ROOT / 'web' / name).read_bytes() for name in
               ('firmware-matrix.json', 'module-descriptions.json', 'capability-catalog.json')}
    payload['profile-catalog.json'] = (ROOT / 'tools/installer/profile-catalog.json').read_bytes()
    payload['settings-catalog.json'] = (ROOT / 'tools/installer/settings-catalog.json').read_bytes()
    matrix = json.loads(payload['firmware-matrix.json'])
    by_profile = {item.get('profile'): item for item in matrix.get('profiles', [])
                  if isinstance(item, dict)}
    if tuple(row.get('profile') for row in matrix.get('profiles', [])) != RELEASE_PROFILES:
        raise ValueError('Firmware matrix must contain exactly the release profiles in catalog order')
    settings_catalog = json.loads(payload['settings-catalog.json'])
    capability_catalog = json.loads(payload['capability-catalog.json'])
    for context in contexts:
        row = by_profile[context.profile]
        identity, configuration = _identity_from_bundle(context)
        if row.get('identity') != identity or row.get('configuration') != configuration:
            raise ValueError('Web matrix identity differs from approved bundle: ' + context.profile)
        row['release_approved'] = True
        row['installable'] = True
        for name, data in approved_files(context).items():
            payload[f'profiles/{context.profile}/{name}'] = data
    payload['firmware-matrix.json'] = canonical(matrix)
    for name in guide_files():
        payload[name] = _checked_file(ROOT, name).read_bytes()
    validate_profile_links(payload, contexts, settings_catalog, capability_catalog,
                           payload['module-descriptions.json'])
    caps = capability_catalog
    caps['release_approved'] = False
    caps['hardware_validated'] = False
    caps['flashing_authorized'] = False
    caps['settings_writes_authorized'] = False
    caps['status'] = 'beta-catalog; physical operations require fresh consent'
    for image in caps.get('images', []):
        image['release_approved'] = image.get('profile') in profile_ids
        image['flashing_authorized'] = False
        image['settings_writes_authorized'] = False
        image['hardware_validated'] = False
    payload['capability-catalog.json'] = canonical(caps)
    for lang, source in (('en', ROOT / 'docs/INSTALL.md'), ('ru', ROOT / 'docs/ru/INSTALL.md')):
        payload['INSTALL-' + lang + '.md'] = standalone_guide(source)
    files = {name: {'sha256': sha(data), 'size': len(data)} for name, data in sorted(payload.items())}
    descriptor = {'format': FORMAT, 'tag': tag, 'status': 'beta', 'default_profile': 'main',
                  'installable_profiles': profile_ids, 'catalog_profiles': [r['profile'] for r in matrix['profiles']],
                  'update_policy': {'update_protocol': 'ak820-wired-1', 'settings_backward_compatible': False},
                  'hardware_validated': False, 'flashing_authorized': False,
                  'settings_writes_authorized': False, 'assets': files}
    payload['release-catalog.json'] = canonical(descriptor)
    manifest = {'format': 'ak820-beta-release-manifest-1', 'tag': tag, 'files': {
        name: {'sha256': sha(data), 'size': len(data)} for name, data in sorted(payload.items())}}
    payload['release-manifest.json'] = canonical(manifest)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink(): raise ValueError('Output must be a new directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.' + output.name + '.stage-', dir=output.parent) as tmp:
        stage = Path(tmp) / 'assets'; stage.mkdir()
        for name, data in payload.items():
            dest = stage / _safe_name(name); dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(data)
        python_files = python_package_files(contexts, payload)
        package_hashes = write_python_packages(stage, python_files)
        archive = stage / archive_name
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for name in sorted(payload):
                info = zipfile.ZipInfo(name, (1980,1,1,0,0,0)); info.compress_type = zipfile.ZIP_DEFLATED; info.external_attr = 0o100644 << 16
                zf.writestr(info, payload[name])
        digest = sha(archive.read_bytes())
        (stage / (archive_name + '.sha256')).write_text(digest + '  ' + archive_name + '\n')
        checksum_names = sorted(set(payload) | {archive_name,
                                                'AK820-Windows.zip', 'AK820-Linux-x86_64.tar.gz'})
        (stage / 'SHA256SUMS').write_text(''.join(sha((stage / n).read_bytes()) + '  ' + n + '\n' for n in checksum_names))
        stage.rename(output)
    return {'output': str(output), 'tag': tag, 'profiles': len(profile_ids), 'installable_profiles': profile_ids, 'zip_sha256': digest, 'python_package_sha256': package_hashes}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundles-root', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--tag', required=True)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.bundles_root, args.output, args.tag), sort_keys=True))
    return 0

if __name__ == '__main__': raise SystemExit(main())
