"""Offline assembly from a trusted dev artifact and separate trusted CI evidence."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from .files import _rename_directory_noreplace
from .package_verify import _plain, verify_package

MANIFEST = 'manifest.sha256.json'
REQUIRED = {'ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe'}


def assemble(dev, binaries, evidence, output):
    dev, binaries, evidence, output = (Path(os.path.abspath(p)) for p in (dev, binaries, evidence, output))
    for root in (dev, binaries, evidence.parent, output.parent):
        for parent in (root, *root.parents):
            _plain(parent, True)
    if output.exists() or output.is_symlink() or output.is_relative_to(dev):
        raise ValueError('Alege un folder nou în afara pachetului')
    verify_package(dev, strict=True)
    data = json.loads((dev/MANIFEST).read_text(encoding='utf-8-sig'))
    if data.get('ffmpeg_included') is not False:
        raise ValueError('Este necesar pachetul de dezvoltare fără FFmpeg')
    if _plain(evidence).st_size > 1024*1024:
        raise ValueError('Raport prea mare')
    raw = evidence.read_bytes()
    report = json.loads(raw.decode('utf-8-sig'))
    if report.get('schema') != 1 or report.get('scope') != 'private development runtime evidence only':
        raise ValueError('Raport de proveniență invalid')
    rows = report['files']
    if not 3 <= len(rows) <= 259:
        raise ValueError('Inventar runtime invalid')
    names = set()
    for row in rows:
        name = row['path']
        if name not in REQUIRED and not re.fullmatch(r'[A-Za-z0-9_+-][A-Za-z0-9_.+-]*\.dll',name,re.I):
            raise ValueError('Componentă nepermisă')
        if re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]',name.split('.')[0],re.I):
            raise ValueError('Nume rezervat')
        if name.casefold() in names or not re.fullmatch('[a-f0-9]{64}',row['sha256']):
            raise ValueError('Inventar duplicat sau hash invalid')
        names.add(name.casefold())
        if _plain(binaries/name).st_size != row['bytes'] or not row['bytes']:
            raise ValueError('Dimensiune diferită de raport')
    if not REQUIRED <= names:
        raise ValueError('Lipsesc executabile obligatorii')
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.mt-private-') as tmp:
        stage = Path(tmp)/'MediaToolkit'
        shutil.copytree(dev, stage, symlinks=True)
        verify_package(stage, strict=True)
        tools = stage/'tools'
        tools.mkdir(exist_ok=True)
        for row in rows:
            name = row['path']
            with (binaries/name).open('rb') as src, (tools/name).open('xb') as dst:
                shutil.copyfileobj(src,dst,1024*1024)
            data['files'].append(dict(row, path='tools/'+name))
        with (tools/'runtime-provenance.json').open('xb') as stream:
            stream.write(raw)
        data['files'].append(dict(path='tools/runtime-provenance.json', bytes=len(raw),
                                  sha256=hashlib.sha256(raw).hexdigest()))
        data['ffmpeg_included'] = True
        data['private_assembly'] = True
        (stage/MANIFEST).write_text(json.dumps(data,indent=2),encoding='utf-8')
        count = verify_package(stage, strict=True)
        _rename_directory_noreplace(stage,output)
        return count
