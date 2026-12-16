"""Read-only integrity verification of the development bundle."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

MAX_MANIFEST = 4 * 1024 * 1024
MAX_FILES = 20000


def _plain(path, directory=False):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & 0x400 or
            not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError(f'Cale redirecționată sau tip invalid: {path}')
    return info


def _identity(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns


def _check_inventory(root,expected,directories):
    """Check all files and directories without following redirected entries.

    Bounded stack: only declared directory prefixes may be visited.
    The manifest itself is the one permitted undeclared file.
    """
    pending=[(root,'')]
    actual=set()
    seen_dirs=set()
    while pending:
        directory,prefix=pending.pop()
        _plain(directory,True)
        with os.scandir(directory) as entries:
            for entry in entries:
                rel=prefix+entry.name
                key=rel.casefold()
                path=Path(entry.path)
                info=path.lstat()
                if stat.S_ISDIR(info.st_mode):
                    _plain(path,True)
                    if key not in directories or key in seen_dirs:
                        raise ValueError(f'Director suplimentar sau duplicat: {rel}')
                    seen_dirs.add(key)
                    pending.append((path,rel+'/'))
                else:
                    _plain(path)
                    if key not in expected or key in actual:
                        raise ValueError(f'Fișier suplimentar sau duplicat: {rel}')
                    actual.add(key)
    if actual!=expected or seen_dirs!=directories:
        raise ValueError('Inventarul pachetului s-a schimbat în timpul verificării')


def verify_package(root,*,strict=False):
    """Return number of verified files; never execute them or alter the bundle.

    Strict mode also checks the actual inventory; neither mode authenticates
    an unsigned manifest or reserves the bundle against subsequent changes.
    """
    root = Path(root).absolute()
    for directory in (root,*root.parents):
        _plain(directory,True)
    manifest = root / 'manifest.sha256.json'
    manifest_before=_identity(_plain(manifest))
    with manifest.open('rb') as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise ValueError('Manifest prea mare')
    data = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(data, dict) or data.get('schema') != 1 or data.get('artifact') != 'development-not-release':
        raise ValueError('Manifest necunoscut')
    rows = data.get('files')
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_FILES:
        raise ValueError('Inventar invalid')
    seen = set();directories=set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Intrare invalidă')
        name, size, expected = row.get('path'), row.get('bytes'), row.get('sha256')
        if not isinstance(name, str) or not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected) or type(size) is not int or size < 0:
            raise ValueError('Metadate invalide')
        parts = name.split('/')
        if any(not p or p in ('.', '..') or p.endswith(('.', ' ')) or any(ord(c) < 32 or c in '\\:<>"|?*' for c in p) for p in parts):
            raise ValueError('Cale invalidă în manifest')
        if PurePosixPath(name).is_absolute() or name.casefold() in seen or name.casefold() == manifest.name.casefold():
            raise ValueError('Cale duplicată sau invalidă')
        # Windows device aliases are not ordinary package paths, even with
        # extensions. Reject them on every platform for portable manifests.
        if any(re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])',p.split('.')[0].rstrip(' '),re.I) for p in parts):
            raise ValueError('Nume de dispozitiv Windows în manifest')
        seen.add(name.casefold())
        if strict:
            for i in range(1,len(parts)):
                directories.add('/'.join(parts[:i]).casefold())
        path = root
        for part in parts[:-1]:
            path /= part
            _plain(path, True)
        path /= parts[-1]
        before = _plain(path)
        if before.st_size != size:
            raise ValueError(f'Dimensiune diferită: {name}')
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        after = _plain(path)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or digest.hexdigest() != expected:
            raise ValueError(f'Fișier modificat: {name}')
    if 'mediatoolkit.exe' not in seen:
        raise ValueError('Executabilul lipsește din manifest')
    if data.get('ffmpeg_included') is True:
        required = {'tools/ffmpeg.exe','tools/ffprobe.exe','tools/ffplay.exe'}
        if not required.issubset(seen):
            raise ValueError('Runtime FFmpeg incomplet în manifest')
    if strict:
        _check_inventory(root,seen|{manifest.name.casefold()},directories)
    if _identity(_plain(manifest))!=manifest_before:
        raise ValueError('Manifest schimbat în timpul verificării')
    return len(seen)
