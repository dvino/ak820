#!/usr/bin/env python3
"""Promote the exact released beta.7 firmware, changing only public documentation and release metadata."""
from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import io
import json
import posixpath
import re
import stat
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

SOURCE_TAG = 'v0.6.0-beta.7'
TARGET_TAG = 'v0.6.0'
SOURCE_COMMIT = 'd75403b13830e0f1ebcf192796b8735d31d31c98'
CATALOG = 'AK820-Beta7-Catalog.zip'  # Existing consumer asset name is part of the update protocol.
WINDOWS = 'AK820-Windows.zip'
LINUX = 'AK820-Linux-x86_64.tar.gz'
STABLE_CATALOG_SHA = '0f4fc4bb84f9e4964063a8280d398ac70d14cd6a312f149e8e26b05270f11db8'
IHX_SHA = 'f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786'
CODE_SHA = '4e023a36d3497eef22a4be20c8324516212b5cd4ca625c29adad6341fe9e31dc'
CAPABILITY_CODE_SHA = '469ff79efe4b4b1f3683837abf4cde7b8759dbe7e225e664332c5a73e0ff8267'

# Exact checksums of the previously qualified, published and physically tested release.
SOURCE_SUMS = """71d168438ba45526e5adf4f80f1cc667532eab34563e8dfc76367bcf8f2817f4  AK820-Beta7-Catalog.zip
dd8ed498ee2bde0196dcdbe65047419ffb84732cd31e459654170941128343e2  AK820-Beta7-Catalog.zip.sha256
5fd6c6e5b9639f78fab42c73913e33e399493cc7be2d9194fd494574218d636b  AK820-Linux-x86_64.tar.gz
3e82a08d3bd334eccc905f2ce963ffc2cfe22ecd8abfe05ba7779d036fad78f8  AK820-Linux-x86_64.tar.gz.sha256
84022422a95a7025a15bd25dec001cb5f3c43e92f0f3cd304dcdd8e74d06a0d5  AK820-Windows.zip
c23a3d61fa3b3829ae960b9cd62323d25c0a374c46c645e7480567e7a3091369  AK820-Windows.zip.sha256
7d10ecfd11ef51e70203f5b153c18327543cbd6071f4a51425e27f4ecc3077b0  INSTALL-en.md
e69b6ea1438031714a073c58c7c9792526d9b1da3f8ed2c6a036a0b977b8d00e  INSTALL-ru.md
3edcb3a6737a5fd9176f7ab0d55fb0f452e705aaca23ff6d33f1736b9ae1acb9  capability-catalog.json
f1fc98596deeb942c621a84b7494b386f4fc4fa71849c8443d009f7752a2386e  firmware-bundle.zip
791ebe517613b530afc058ccd98aa63f99eaf21c04391a3f4369421b8fcb3a35  firmware-bundle.zip.sha256
7d000661a7daef0ec742bd62f40382acfdeb850d405e8979badc41d8511c67ab  firmware-matrix.json
300637d3a50ece1acf2db38ef7e71853fec6a675811e1dd09d0a29a79ee6e23c  module-descriptions.json
3d1ea0708a040d203256c000006446a9e08b38bf96ae5267be9ba23da1fd85bc  release-catalog.json
51f6349b3d971edc71e57bec2cc497705967507f04a473e0fade340a2b3066a8  release-manifest.json
"""
SOURCE_HASHES = {name: digest for digest, name in
                 (line.split('  ') for line in SOURCE_SUMS.splitlines())}
DOCS = (
    'README.md', 'docs/ru/README.md',
    'docs/INSTALL.md', 'docs/ru/INSTALL.md',
    'docs/STATUS.md', 'docs/ru/STATUS.md',
    'docs/CONFIGURATION.md', 'docs/ru/CONFIGURATION.md',
    'docs/SETTINGS-BACKUP.md', 'docs/ru/SETTINGS-BACKUP.md',
)
SOURCE_CHANGES = frozenset(DOCS + (
    'docs/INDEX.md', 'docs/ru/INDEX.md', 'docs/ROADMAP.md', 'docs/ru/ROADMAP.md',
    'web/README.md', 'web/docs/ru/README.md',
    'ci/stable-0.6.0-release-notes.md',
    'ci/promote_stable_060.py',
    '.github/workflows/promote-stable-060.yml',
))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def recs(payload: dict[str, bytes]) -> dict[str, dict]:
    return {name: {'sha256': sha(data), 'size': len(data)}
            for name, data in sorted(payload.items())}


def json_bytes(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8') + b'\n'


def safe(name: str) -> bool:
    return (bool(name) and not name.startswith('/') and '\\' not in name
            and all(part not in ('', '.', '..') for part in name.split('/'))
            and PurePosixPath(name).as_posix() == name)


def unpack_zip(data: bytes) -> tuple[dict[str, bytes], list[zipfile.ZipInfo]]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        names = [entry.filename for entry in infos]
        require(len(set(names)) == len(names), 'Duplicate ZIP entries')
        require(all(safe(n) for n in names), 'Unsafe ZIP path')
        require(all(not e.is_dir() and not stat.S_ISLNK(e.external_attr >> 16)
                    and not e.flag_bits & 1 for e in infos), 'Unsupported ZIP entry kind')
        return {name: archive.read(name) for name in names}, infos


def pack_zip(payload: dict[str, bytes], infos: list[zipfile.ZipInfo]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        for info in infos:
            archive.writestr(copy.copy(info), payload[info.filename],
                             compress_type=info.compress_type, compresslevel=9)
    result = out.getvalue()
    checked, new_infos = unpack_zip(result)
    require(checked == payload, 'ZIP changed while repacking')
    require([(e.filename, e.external_attr, e.date_time) for e in infos] ==
            [(e.filename, e.external_attr, e.date_time) for e in new_infos],
            'ZIP attributes changed')
    return result


def unpack_tar(data: bytes) -> tuple[dict[str, bytes], list[tarfile.TarInfo]]:
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        entries = archive.getmembers()
        names = [entry.name for entry in entries]
        require(len(set(names)) == len(names) and all(safe(n) for n in names),
                'Duplicate or unsafe TAR path')
        require(all(e.isfile() for e in entries), 'Unsupported TAR entry kind')
        return {e.name: archive.extractfile(e).read() for e in entries}, entries


def pack_tar(payload: dict[str, bytes], entries: list[tarfile.TarInfo]) -> bytes:
    out = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=out, mtime=0,
                       compresslevel=9) as compressed:
        with tarfile.open(fileobj=compressed, mode='w',
                          format=tarfile.PAX_FORMAT) as archive:
            for entry in entries:
                updated = copy.copy(entry)
                data = payload[entry.name]
                updated.size = len(data)
                archive.addfile(updated, io.BytesIO(data))
    result = out.getvalue()
    checked, new_entries = unpack_tar(result)
    require(checked == payload, 'TAR changed while repacking')
    require([(e.name, e.mode, e.mtime, e.uid, e.gid) for e in entries] ==
            [(e.name, e.mode, e.mtime, e.uid, e.gid) for e in new_entries],
            'TAR attributes changed')
    return result


def standalone_guide(source: bytes, path: str) -> bytes:
    def rebase(match):
        target = match.group(2)
        if target.startswith(('#', '/', 'http:', 'https:', 'mailto:')):
            return match.group(0)
        name, sep, fragment = target.partition('#')
        rebased = posixpath.normpath(posixpath.dirname(path) + '/' + name)
        require(not rebased.startswith('../') and rebased != '..',
                'Standalone guide link escapes archive')
        return match.group(1) + rebased + (sep + fragment if sep else '') + ')'
    return re.sub(r'(\[[^\]\n]*\]\()([^\s)]+)\)', rebase,
                  source.decode('utf-8')).encode('utf-8')


def verify_source(source: dict[str, bytes]) -> None:
    require(set(source) == set(SOURCE_HASHES) | {'SHA256SUMS'},
            'Unexpected input assets')
    require(source['SHA256SUMS'].decode('ascii') == SOURCE_SUMS,
            'Published source checksum file changed')
    for name, digest in SOURCE_HASHES.items():
        require(sha(source[name]) == digest, 'Source asset digest mismatch: ' + name)
    for archive in (CATALOG, WINDOWS, LINUX, 'firmware-bundle.zip'):
        require(source[archive + '.sha256'].decode('ascii').split() ==
                [sha(source[archive]), archive], 'Archive checksum mismatch: ' + archive)


def replace_docs(payload: dict[str, bytes], docs: dict[str, bytes],
                 originals: dict[str, bytes], prefix: str = '') -> dict[str, bytes]:
    require(set(docs) == set(originals), 'Unexpected documentation paths')
    for path in docs:
        require(payload.get(prefix + path) == originals[path],
                'Unexpected source document: ' + prefix + path)
    result = payload.copy()
    result.update({prefix + name: data for name, data in docs.items()})
    return result


def promote(source: dict[str, bytes], docs: dict[str, bytes]) -> dict[str, bytes]:
    verify_source(source)
    require(set(docs) == set(DOCS), 'Incomplete or unexpected documentation')
    require(all(b.decode('utf-8') for b in docs.values()), 'Invalid document')
    payload, catalog_infos = unpack_zip(source[CATALOG])
    # Published standalone files and archive copies must be identical.
    for path in ('release-catalog.json', 'release-manifest.json',
                 'firmware-matrix.json', 'capability-catalog.json',
                 'module-descriptions.json', 'INSTALL-en.md', 'INSTALL-ru.md'):
        require(payload.get(path) == source[path], 'Catalog copy mismatch: ' + path)
    old_desc = json.loads(payload['release-catalog.json'])
    old_manifest = json.loads(payload['release-manifest.json'])
    require(old_desc['tag'] == old_manifest['tag'] == SOURCE_TAG,
            'Wrong source release tag')
    require(old_desc['assets'] == recs({k: v for k, v in payload.items()
                                       if k not in ('release-catalog.json',
                                                    'release-manifest.json')}),
            'Catalog asset records mismatch')
    require(old_manifest['files'] == recs({k: v for k, v in payload.items()
                                           if k != 'release-manifest.json'}),
            'Catalog manifest records mismatch')
    authorized = [{'profile': 'main', 'ihx_sha256': IHX_SHA, 'code_sha256': CODE_SHA}]
    require(old_desc['flashing_authorized_images'] == authorized
            and old_desc['release_approved'] is True
            and old_desc['flashing_authorized'] is True
            and old_desc['settings_writes_authorized'] is False,
            'Published approval does not identify the tested image')
    matrix = json.loads(payload['firmware-matrix.json'])['profiles']
    require(len(matrix) == 1 and matrix[0]['profile'] == 'main'
            and matrix[0]['settings_identity']['ihx_sha256'] == IHX_SHA
            and matrix[0]['settings_identity']['code_sha256'] == CODE_SHA,
            'Firmware matrix does not identify the tested image')
    capabilities = json.loads(payload['capability-catalog.json'])['images']
    require(len(capabilities) == 1 and capabilities[0]['profile'] == 'main'
            and capabilities[0]['code_identity']['sha256'] == CAPABILITY_CODE_SHA,
            'Capability catalog does not identify the tested image')
    require(sha(payload['profiles/main/firmware/application.ihx']) == IHX_SHA,
            'Firmware bytes differ from the tested image')

    replacement = docs.copy()
    replacement['INSTALL-en.md'] = standalone_guide(docs['docs/INSTALL.md'], 'docs/INSTALL.md')
    replacement['INSTALL-ru.md'] = standalone_guide(docs['docs/ru/INSTALL.md'], 'docs/ru/INSTALL.md')
    for name, path in (('INSTALL-en.md', 'docs/INSTALL.md'),
                       ('INSTALL-ru.md', 'docs/ru/INSTALL.md')):
        require(standalone_guide(payload[path], path) == payload[name],
                'Source standalone guide mismatch: ' + name)
    originals = {name: payload[name] for name in replacement}

    stable = replace_docs(payload, replacement, originals)
    desc = copy.deepcopy(old_desc)
    desc.update(tag=TARGET_TAG, status='stable')
    desc['assets'] = recs({k: v for k, v in stable.items()
                           if k not in ('release-catalog.json', 'release-manifest.json')})
    stable['release-catalog.json'] = json_bytes(desc)
    require(sha(stable['release-catalog.json']) == STABLE_CATALOG_SHA,
            'Stable catalog differs from the companion contract')
    manifest = copy.deepcopy(old_manifest)
    manifest['tag'] = TARGET_TAG
    manifest['files'] = recs({k: v for k, v in stable.items()
                              if k != 'release-manifest.json'})
    stable['release-manifest.json'] = json_bytes(manifest)
    allowed = set(replacement) | {'release-catalog.json', 'release-manifest.json'}
    require(set(payload) == set(stable) and
            all(stable[k] == v for k, v in payload.items() if k not in allowed),
            'Non-document catalog data changed')

    result = source.copy()
    result[CATALOG] = pack_zip(stable, catalog_infos)
    for path in ('release-catalog.json', 'release-manifest.json',
                 'INSTALL-en.md', 'INSTALL-ru.md'):
        result[path] = stable[path]
    for name, unpack, pack in ((WINDOWS, unpack_zip, pack_zip),
                               (LINUX, unpack_tar, pack_tar)):
        old_package, infos = unpack(source[name])
        new_package = replace_docs(old_package, replacement, originals, 'AK820-Python/')
        require(set(old_package) == set(new_package) and
                all(new_package[k] == v for k, v in old_package.items()
                    if k not in {'AK820-Python/' + d for d in replacement}),
                'Non-document installer data changed: ' + name)
        result[name] = pack(new_package, infos)
    for archive in (CATALOG, WINDOWS, LINUX):
        result[archive + '.sha256'] = (sha(result[archive]) + '  ' + archive + '\n').encode('ascii')
    result['SHA256SUMS'] = ''.join(sha(result[n]) + '  ' + n + '\n'
                                 for n in sorted(result) if n != 'SHA256SUMS').encode('ascii')
    for name in ('firmware-bundle.zip', 'firmware-bundle.zip.sha256',
                 'firmware-matrix.json', 'capability-catalog.json', 'module-descriptions.json'):
        require(result[name] == source[name], 'Machine-facing release asset changed: ' + name)
    require(set(result) == set(source), 'Unexpected release asset set')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--root', default=Path(__file__).resolve().parents[1], type=Path)
    args = parser.parse_args()
    require(args.source.is_dir() and not args.source.is_symlink(),
            'Source must be a regular directory')
    require(all(p.is_file() and not p.is_symlink() for p in args.source.iterdir()),
            'Source contains an unsafe entry')
    source = {p.name: p.read_bytes() for p in args.source.iterdir()}
    docs = {}
    for name in DOCS:
        path = args.root / name
        require(path.is_file() and not path.is_symlink(),
                'Invalid document path: ' + name)
        docs[name] = path.read_bytes()
    result = promote(source, docs)
    args.output.mkdir()
    for name, data in result.items():
        (args.output / name).write_bytes(data)
    print('Promoted exact beta.7 Main image to v0.6.0 without changing its code.')
    print('Stable catalog SHA-256:', sha(result['release-catalog.json']))


if __name__ == '__main__':
    main()
