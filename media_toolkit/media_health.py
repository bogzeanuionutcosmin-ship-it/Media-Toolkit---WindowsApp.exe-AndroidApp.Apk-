"""Conservative media health and verified, staged recovery helpers."""
from dataclasses import dataclass
from pathlib import Path
import math
import json
import re
import struct

from .converter import inspect
from .engine import ffmpeg,run_tool,MediaError
from .files import Journal,available,identity

CORRUPT=re.compile(r'packet corrupt|corrupt decoded frame|invalid nal unit size|corrupt input packet|corrupted macroblock',re.I)


def unreadable_media(error):
    """Content failure eligible for owner-requested review, not a corruption verdict."""
    if not isinstance(error,MediaError):return False
    msg=str(error).lower()
    if any(t in msg for t in ('timp maxim','timeout','permission','access denied','winerror',
        'no such file','no space','spațiu insuficient','input/output','instalează ffmpeg',
        'decoder not found','unknown decoder','decoding requested, but no decoder')):return False
    return any(t in msg for t in ('moov atom not found','invalid data found when processing input',
        'decode error rate','segment nedecodat','ebml header parsing failed',
        'invalid nal unit size','corrupted macroblock'))


@dataclass
class Diagnosis:
    status:str
    meta:dict|None
    detail:str


def mp4_structure(path):
    """Recognize an incomplete standalone ISO BMFF only from real box headers."""
    path=Path(path);size=path.stat().st_size;pos=0;seen=set();truncated=False
    with path.open('rb') as f:
        for _ in range(100000):
            if pos+8>size:break
            f.seek(pos);raw=f.read(8);length,kind=struct.unpack('>I4s',raw);header=8
            if length==1:
                extra=f.read(8)
                if len(extra)!=8:truncated=True;break
                length=struct.unpack('>Q',extra)[0];header=16
            elif length==0:length=size-pos
            if length<header:truncated=True;break
            if kind==b'ftyp':
                if length<header+8:return None
                brand=f.read(4)
                if brand not in (b'isom',b'iso2',b'mp41',b'mp42',b'qt  ',b'avc1',b'M4V ') and not brand.startswith(b'3gp'):
                    return None
            seen.add(kind)
            if pos+length>size:truncated=True;break
            pos+=length
            if pos==size:break
        else:return None
    if b'moov' not in seen and seen.intersection({b'meta',b'moof',b'styp'}):return None
    if b'ftyp' in seen and b'mdat' in seen:
        if b'moov' not in seen:return 'Container ISO BMFF fără moov (metadata/index lipsă)'
        if truncated:return 'Container ISO BMFF cu box trunchiat'
    return None


def strict_decode(path,ctx):
    ctx.progress(0,None,'Decodare completă pentru diagnostic',force=True)
    data=ffmpeg(['-xerror','-err_detect','explode','-nostats','-stats_period','30','-progress','pipe:1','-i',path,'-map','0:V:0','-map','0:a?','-fps_mode','passthrough','-f','null','-'],ctx)
    frames=re.findall(rb'(?:^|\n)frame=\s*(\d+)',data)
    if not frames or int(frames[-1])<=0:raise MediaError('Niciun cadru efectiv decodat')
    return int(frames[-1])


def diagnose(path,ctx):
    before=identity(path)
    if before[2]==0:return Diagnosis('corrupt',None,'Fișier gol')
    structure=mp4_structure(path) if Path(path).suffix.lower() in ('.mp4','.mov','.m4v','.3gp') else None
    try:meta=inspect(path,ctx)
    except MediaError as e:return Diagnosis('corrupt' if structure else 'uncertain',None,structure or str(e)[:700])
    try:meta['decoded_frames']=strict_decode(path,ctx)
    except MediaError as e:
        detail=str(e)[:1500]
        return Diagnosis('corrupt' if structure or CORRUPT.search(detail) else 'uncertain',meta,structure or detail)
    if identity(path)!=before:raise MediaError('Sursă schimbată în timpul diagnosticului')
    return Diagnosis('corrupt' if structure else 'healthy',meta,structure or 'Video/audio decodate integral fără eroare strictă')


def stream_summary(path,ctx):
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-show_entries','stream=codec_type,codec_name','-of','json','-i',path],ctx,timeout=30)
    return sorted((s.get('codec_type',''),s.get('codec_name','')) for s in json.loads(raw).get('streams',[]))

def verified_video(path,ctx,source=None,copied=False):
    meta=inspect(path,ctx)
    if not meta['duration'] or not math.isfinite(meta['duration']):raise MediaError('Durată rezultat necunoscută')
    meta['decoded_frames']=strict_decode(path,ctx)
    if source is not None:
        if source['duration'] is None:raise MediaError('Durată sursă necunoscută')
        tolerance=max(.35,min(2.,source['duration']*.01))
        if abs(meta['duration']-source['duration'])>tolerance:raise MediaError('Durata rezultatului diferă')
        if source.get('decoded_frames') is not None and meta['decoded_frames']!=source['decoded_frames']:raise MediaError('Numărul cadrelor decodate diferă')
        if len(meta['audio'])!=len(source['audio']):raise MediaError('Numărul pistelor audio diferă')
        if not copied and (abs(meta['display_w']-source['display_w'])>1 or abs(meta['display_h']-source['display_h'])>1):raise MediaError('Rezoluția rezultatului diferă')
        if copied:
            if meta['video']['codec_name']!=source['video']['codec_name'] or (meta['width'],meta['height'])!=(source['width'],source['height']):
                raise MediaError('Fluxul video copiat diferă')
            if [x['codec_name'] for x in meta['audio']]!=[x['codec_name'] for x in source['audio']]:
                raise MediaError('Fluxurile audio copiate diferă')
    return meta


def quarantine(path,root,state,before,ctx):
    path=Path(path).absolute();root=Path(root).absolute()
    if path.parent.name.casefold()=='corupte':return path
    if path.parent!=root:raise ValueError('Sursa nu aparține folderului direct')
    target=available(root/'Corupte'/path.name)
    with Journal(Path(state)/'journal.sqlite3') as journal:journal.move(path,target,ctx,kind='corrupt-confirmed',expected=before)
    return target


def structural_damage(path, before):
    """Only direct file evidence. A failed subprocess alone proves nothing."""
    if identity(path) != before:
        raise MediaError('Identitate sursă schimbată')
    if not before[2]:
        return 'Fișier gol'
    if Path(path).suffix.lower() in ('.mp4', '.mov', '.m4v', '.3gp'):
        return mp4_structure(path)
    return None


def route_damaged(path, before, state, ctx):
    path = Path(path).absolute()
    if state is None or path.parent.name.casefold() == 'corupte':
        return None
    if structural_damage(path, before):
        return quarantine(path, path.parent, state, before, ctx)
    return None
