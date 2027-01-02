#!/usr/bin/env python3
"""Authorize a verified beta.2 catalog payload."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'qmk-8051-ak820' / 'util'))
from ak820_profiles import RELEASE_PROFILES as PROFILES

TARGET_TAG = 'v0.7.0-beta.2'
ARCHIVE = 'AK820-Beta0702-Catalog.zip'
METADATA = ('release-catalog.json', 'capability-catalog.json', 'release-manifest.json', 'firmware-matrix.json')


def canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8') + b'\n'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_records(payload: dict[str, bytes]) -> dict[str, dict[str, object]]:
    return {name: {'sha256': sha(data), 'size': len(data)}
            for name, data in sorted(payload.items())}


def promote(directory: Path, tag: str = TARGET_TAG) -> str:
    if tag != TARGET_TAG:
        raise ValueError('Only the exact beta.2 catalog may authorize flashing')
    source_tag = tag
    archive_path = directory / ARCHIVE
    if archive_path.is_symlink() or not archive_path.is_file():
        raise ValueError('Missing regular source catalog archive')
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(name.startswith('/') or '\\' in name
                                                or '..' in Path(name).parts for name in names):
            raise ValueError('Catalog archive contains duplicate or unsafe paths')
        payload = {name: archive.read(name) for name in names}

    descriptor = json.loads(payload['release-catalog.json'])
    matrix = json.loads(payload['firmware-matrix.json'])
    capabilities = json.loads(payload['capability-catalog.json'])
    manifest = json.loads(payload['release-manifest.json'])
    for name in METADATA:
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != payload[name]:
            raise ValueError('Standalone metadata differs from its catalog archive: ' + name)
    if descriptor.get('tag') != source_tag or descriptor.get('format') != 'ak820-beta-release-catalog-1':
        raise ValueError('Source catalog tag or format differs')
    if (descriptor.get('update_policy') != {'update_protocol': 'ak820-wired-1', 'settings_backward_compatible': False}
            or descriptor['update_policy']['settings_backward_compatible'] is not False):
        raise ValueError('Source catalog update protocol differs')
    if descriptor.get('assets') != file_records({name: data for name, data in payload.items()
                                                  if name not in ('release-catalog.json',
                                                                  'release-manifest.json')}):
        raise ValueError('Source release catalog file identities do not match the archive')
    if (manifest.get('tag') != source_tag
            or manifest.get('files') != file_records({name: data for name, data in payload.items()
                                                        if name != 'release-manifest.json'})):
        raise ValueError('Source release manifest does not match the archive')
    if (descriptor.get('flashing_authorized') is not False
            or descriptor.get('settings_writes_authorized') is not False
            or descriptor.get('hardware_validated') is not False
            or descriptor.get('release_approved', False) is True
            or capabilities.get('release_approved') is not False
            or capabilities.get('flashing_authorized') is not False
            or capabilities.get('settings_writes_authorized') is not False
            or capabilities.get('hardware_validated') is not False):
        raise ValueError('Source catalog is not the expected read-only release')
    rows = matrix.get('profiles')
    if not isinstance(rows, list) or [row.get('profile') for row in rows] != list(PROFILES):
        raise ValueError('Firmware matrix is not the exact ordered release profile set')
    profile_identities = []
    for row in rows:
        profile = row['profile']
        identity = row.get('settings_identity')
        if not isinstance(identity, dict):
            raise ValueError('Missing exact image identity: ' + profile)
        if (row.get('configuration', {}).get('nvm_schema') != 0x082004
                or identity.get('nvm_schema') != 0x082004):
            raise ValueError('Beta.2 requires schema 04: ' + profile)
        ihx = payload.get(f'profiles/{profile}/firmware/application.ihx')
        if ihx is None or sha(ihx) != identity.get('ihx_sha256'):
            raise ValueError('IHX does not match matrix identity: ' + profile)
        for key in ('ihx_sha256', 'code_sha256'):
            if not isinstance(identity.get(key), str) or not re.fullmatch(r'[0-9a-f]{64}', identity[key]):
                raise ValueError('Invalid exact image digest: ' + profile + '/' + key)
        profile_identities.append({'profile': profile,
                                   'ihx_sha256': identity['ihx_sha256'],
                                   'code_sha256': identity['code_sha256']})
    if descriptor.get('installable_profiles') != list(PROFILES):
        raise ValueError('Release catalog profile set differs from the matrix')
    images = capabilities.get('images')
    if (not isinstance(images, list) or len(images) != len(PROFILES)
            or any(not isinstance(image, dict) for image in images)):
        raise ValueError('Capability catalog profile set differs from the matrix')
    image_rows = {image.get('profile'): image for image in images}
    if len(image_rows) != len(PROFILES) or set(image_rows) != set(PROFILES):
        raise ValueError('Capability catalog profile set differs from the matrix')
    images = [image_rows[profile] for profile in PROFILES]
    capabilities['images'] = images
    if any(image.get('flashing_authorized') is not False
           or image.get('settings_writes_authorized') is not False
           or image.get('hardware_validated') is not False for image in images):
        raise ValueError('Source image capabilities are not read-only')

    capabilities['release_approved'] = True
    capabilities['flashing_authorized'] = True
    capabilities['hardware_validated'] = False
    capabilities['settings_writes_authorized'] = False
    capabilities['status'] = 'beta-catalog; installation requires fresh in-app confirmation'
    for image in images:
        image['release_approved'] = True
        image['flashing_authorized'] = True
        image['hardware_validated'] = False
        image['settings_writes_authorized'] = False
    payload['capability-catalog.json'] = canonical(capabilities)

    descriptor.update({
        'tag': tag,
        'release_approved': True,
        'flashing_authorized': True,
        'flashing_authorized_images': profile_identities,
        'hardware_validated': False,
        'settings_writes_authorized': False,
    })
    descriptor['assets'] = file_records({name: data for name, data in payload.items()
                                         if name not in ('release-catalog.json',
                                                         'release-manifest.json')})
    payload['release-catalog.json'] = canonical(descriptor)

    manifest['tag'] = tag
    manifest['files'] = file_records({name: data for name, data in payload.items()
                                      if name != 'release-manifest.json'})
    payload['release-manifest.json'] = canonical(manifest)

    for name in ('release-catalog.json', 'capability-catalog.json',
                 'release-manifest.json'):
        if (directory / name).is_symlink():
            raise ValueError('Refusing symlinked catalog metadata: ' + name)
        (directory / name).write_bytes(payload[name])
    with tempfile.NamedTemporaryFile(dir=directory, prefix='.beta41-', suffix='.zip',
                                     delete=False) as staged:
        staged_path = Path(staged.name)
    try:
        with zipfile.ZipFile(staged_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as output:
            for name in sorted(payload):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                output.writestr(info, payload[name])
        staged_path.replace(archive_path)
    finally:
        staged_path.unlink(missing_ok=True)
    return sha(archive_path.read_bytes())


def stage_public(directory: Path, bundle: Path, output: Path, tag: str) -> None:
    """Publish only the checked firmware, its three companion catalogs and sums."""
    if bundle.is_symlink() or not bundle.is_file() or bundle.name != 'firmware-bundle.zip':
        raise ValueError('Expected the CI firmware bundle')
    public = {name: (directory / name).read_bytes() for name in
              ('firmware-matrix.json', 'capability-catalog.json', 'release-catalog.json')}
    catalog = json.loads(public['release-catalog.json'])
    if (tag != TARGET_TAG or catalog.get('tag') != tag or catalog.get('default_profile') != 'main'
            or catalog.get('installable_profiles') != ['main'] or catalog.get('release_approved') is not True
            or catalog.get('flashing_authorized') is not True or catalog.get('hardware_validated') is not False
            or catalog.get('settings_writes_authorized') is not False):
        raise ValueError('The public release requires the approved Main catalog')
    assets = catalog['assets']
    for name in ('firmware-matrix.json', 'capability-catalog.json'):
        if (directory / name).is_symlink() or file_records({name: public[name]})[name] != assets.get(name):
            raise ValueError('Standalone firmware metadata does not match approval: ' + name)
    expected = {name: row for name, row in assets.items() if name.startswith('profiles/')}
    public[bundle.name] = bundle.read_bytes()
    with zipfile.ZipFile(io.BytesIO(public[bundle.name])) as archive:
        members = archive.namelist()
        if (len(members) != len(expected) or set(members) != set(expected)
                or 'profiles/main/firmware/application.ihx' not in members
                or any(not name.startswith('profiles/main/') for name in members)):
            raise ValueError('Unexpected public firmware file set')
        for entry in archive.infolist():
            row = expected[entry.filename]
            if entry.file_size != row['size'] or sha(archive.read(entry)) != row['sha256']:
                raise ValueError('Firmware bundle differs from the approved catalog: ' + entry.filename)
    checksums = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(public.items()))
    if output.exists() or output.is_symlink():
        raise ValueError('Public firmware output must be new')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / 'published'
        staging.mkdir()
        for name, data in public.items():
            (staging / name).write_bytes(data)
        (staging / 'SHA256SUMS').write_bytes(checksums.encode('ascii'))
        staging.rename(output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog-dir', required=True, type=Path)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    # Both the rehearsal and the tag job start with the same unapproved inputs.
    # Keep their checksums valid even if staging the public files fails.
    with tempfile.TemporaryDirectory() as tmp:
        working = Path(tmp)
        for name in (ARCHIVE, *METADATA):
            source = args.catalog_dir / name
            if source.is_symlink() or not source.is_file():
                raise ValueError('Expected a regular catalog input: ' + name)
            shutil.copyfile(source, working / name, follow_symlinks=False)
        digest = promote(working, args.tag)
        stage_public(working, args.bundle, args.output, args.tag)
    print(json.dumps({'tag': args.tag, 'archive_sha256': digest}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
