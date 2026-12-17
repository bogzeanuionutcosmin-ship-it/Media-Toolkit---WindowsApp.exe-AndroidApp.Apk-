"""Stage the pinned upstream Windows CLI and its corresponding source notices."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import zipfile

SOURCE_COMMIT = '80844ce6412488331c51c1a831cb6ca0ee073dde'
SOURCE_ZIP_SHA256 = 'd9e60cf3c14dbcf7939bce1a964e6717f4154401702f28fb10794a2c98e997f7'
LICENSE_SHA256 = 'd9310978058cc0def11befd94c85e484350322c746ed4dec3f3e03b04e60d295'
ARTIFACT_SHA256 = 'ce3e5846581290d3b4071d330664658921c866baabcb498af88b602fd0b70a69'
RELEASE_ASSET_SHA256 = '4d6af7944f524d868dba3600ceee02fee5398e9369acce8cf68a2b83de6fd422'
RUNTIME_FILES = {
    'untrunc.exe': '431d76b82481bacaac1256017c54c70704fdd28a02d9bc5928d537a8b59fc64d',
    'AVCODEC-57.DLL': '63d6aaa8ade3cc0449f4aadff105b3622f0d6a7215681dbf3bd707223878c1da',
    'AVFORMAT-57.DLL': '55b8871102a54728b76e61d18bd2739d32cd650605fca27b3304bbe0437e3eec',
    'AVUTIL-55.DLL': 'c11b92d817529d53006eb67e09fafe15feb3870d700209570d2c63e49ec3cc9f',
    'LIBGCC_S_SEH-1.DLL': '3776dae2a0a196651bc9a5f3e79cfdebcf7a63c7ac522a9b2f9b1604996e1e1b',
    'LIBSTDC++-6.DLL': 'd5f362b6956185e24af7c710ae9ed794af92ffa325e50a165c26a1a31f35d694',
    'LIBWINPTHREAD-1.DLL': '1725ef0f43addfe0a9448371d7d805f2d6117137ca55e89dd939c5618e2acd23',
    'SWRESAMPLE-2.DLL': 'e391db3e9efe7fde5b329fa27f3d1797ab4fd266c3911a5482b3425cd04deda4',
}
COPYING_NAME = 'COPYING'
LICENSE_TARGET = 'licenses/Untrunc-COPYING.txt'
SOURCE_TARGET = f'licenses/source-code/untrunc-{SOURCE_COMMIT}.zip'
PROVENANCE_TARGET = 'tools/untrunc-provenance.json'
ARTIFACT_URL = ('https://github.com/anthwlock/untrunc/actions/runs/46935813556'
                '/artifacts/15637625007')
RELEASE_URL = 'https://github.com/anthwlock/untrunc/releases'
SOURCE_URL = f'https://github.com/anthwlock/untrunc/archive/{SOURCE_COMMIT}.zip'


def _plain(path, directory=False):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & 0x400 or
            not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError(f'Cale Untrunc redirecționată sau tip invalid: {path}')
    return info


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_source_archive(path, license_bytes):
    if _sha256(path) != SOURCE_ZIP_SHA256:
        raise ValueError('Hash-ul arhivei sursă Untrunc nu corespunde commitului fixat')
    expected_root = f'untrunc-{SOURCE_COMMIT}'
    found_copying = False
    with zipfile.ZipFile(path) as archive:
        if not 1 <= len(archive.infolist()) <= 500:
            raise ValueError('Inventar neașteptat în sursa Untrunc')
        for item in archive.infolist():
            name = item.filename
            if '\\' in name or ':' in name or name.startswith('/'):
                raise ValueError('Cale invalidă în arhiva sursă Untrunc')
            parts = PurePosixPath(name).parts
            if not parts or parts[0] != expected_root or any(part in ('', '.', '..') for part in parts):
                raise ValueError('Cale în afara rădăcinii fixate în arhiva sursă Untrunc')
            if item.file_size > 8 * 1024 * 1024:
                raise ValueError('Fișier prea mare în arhiva sursă Untrunc')
            if len(parts) == 2 and parts[1] == COPYING_NAME and not item.is_dir():
                found_copying = archive.read(item) == license_bytes
    if not found_copying:
        raise ValueError('Licența din sursa corespunzătoare lipsește sau diferă')


def stage_untrunc(binary_dir, tools_dir, source_zip, license_file):
    """Copy only the verified CLI runtime, its license, and pinned source archive."""
    binary_dir, tools_dir, source_zip, license_file = (
        Path(os.path.abspath(p)) for p in (binary_dir, tools_dir, source_zip, license_file)
    )
    _plain(binary_dir, True)
    _plain(tools_dir, True)
    _plain(source_zip)
    _plain(license_file)
    license_bytes = license_file.read_bytes()
    if not license_bytes or hashlib.sha256(license_bytes).hexdigest() != LICENSE_SHA256:
        raise ValueError('Hash-ul notificării GPL Untrunc nu corespunde')
    _validate_source_archive(source_zip, license_bytes)

    verified = []
    for name, expected in RUNTIME_FILES.items():
        source = binary_dir / name
        _plain(source)
        digest = _sha256(source)
        if digest != expected:
            raise ValueError(f'Hash Untrunc diferit: {name}')
        verified.append((name, source, _plain(source).st_size, digest))

    files_dir = tools_dir.parent / 'licenses'
    source_dir = files_dir / 'source-code'
    files_existed = files_dir.exists()
    if files_existed:
        _plain(files_dir, True)
    source_existed = source_dir.exists()
    if source_existed:
        _plain(source_dir, True)
    targets = [tools_dir/name for name, *_ in verified]
    targets += [tools_dir/'untrunc-provenance.json', files_dir/'Untrunc-COPYING.txt',
                source_dir/f'untrunc-{SOURCE_COMMIT}.zip']
    if any(path.exists() or path.is_symlink() for path in targets):
        raise FileExistsError('O componentă Untrunc există deja în pachet')

    provenance = {
        'schema': 1,
        'component': 'anthwlock/untrunc Windows x64 CLI',
        'scope': 'private local package',
        'license': 'GPL-2.0-only',
        'source_commit': SOURCE_COMMIT,
        'source_url': SOURCE_URL,
        'source_archive_sha256': SOURCE_ZIP_SHA256,
        'license_sha256': LICENSE_SHA256,
        'official_release_url': RELEASE_URL,
        'official_workflow_artifact_url': ARTIFACT_URL,
        'workflow_artifact_sha256': ARTIFACT_SHA256,
        'matching_release_asset_sha256': RELEASE_ASSET_SHA256,
        'runtime': [
            {'path': f'tools/{name}', 'bytes': size, 'sha256': digest}
            for name, _, size, digest in verified
        ],
        'gui_executable_included': False,
        'notes': 'Runtime CLI uses the bundled FFmpeg 3.3.4 DLL set from the upstream Windows build.',
    }
    provenance_bytes = (json.dumps(provenance, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
    created = []
    try:
        files_dir.mkdir(exist_ok=True)
        source_dir.mkdir(exist_ok=True)
        for name, source, size, digest in verified:
            target = tools_dir/name
            with source.open('rb') as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            created.append(target)
            if target.stat().st_size != size or _sha256(target) != digest:
                raise ValueError(f'Copiere Untrunc neverificată: {name}')
        for source, target, expected in (
            (license_file, files_dir/'Untrunc-COPYING.txt', LICENSE_SHA256),
            (source_zip, source_dir/f'untrunc-{SOURCE_COMMIT}.zip', SOURCE_ZIP_SHA256),
        ):
            with source.open('rb') as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            created.append(target)
            if _sha256(target) != expected:
                raise ValueError(f'Copiere Untrunc neverificată: {target.name}')
        provenance_path = tools_dir/'untrunc-provenance.json'
        with provenance_path.open('xb') as stream:
            stream.write(provenance_bytes)
        created.append(provenance_path)
        return len(created)
    except Exception:
        for path in reversed(created):
            try:
                if path.is_file() and not path.is_symlink():
                    path.unlink()
            except OSError:
                pass
        if not source_existed:
            try:source_dir.rmdir()
            except OSError:pass
        if not files_existed:
            try:files_dir.rmdir()
            except OSError:pass
        raise


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary_dir')
    parser.add_argument('tools_dir')
    parser.add_argument('source_zip')
    parser.add_argument('license_file')
    args = parser.parse_args()
    print(f'Untrunc staged: {stage_untrunc(args.binary_dir,args.tools_dir,args.source_zip,args.license_file)} files')
