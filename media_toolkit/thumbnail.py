"""Windows Shell thumbnail-only probe isolated in a killable child process."""
from dataclasses import dataclass
from pathlib import Path
import csv
import json
import os
import subprocess
import sys
import tempfile
from time import monotonic,sleep

from .catalog import Catalog
from .converter import direct_directory,disk_guard,FORMATS
from .engine import ffmpeg,MediaError,stop_process
from .files import available,identity,Journal,publish_file
from .jobs import Cancelled
from .media_health import diagnose,verified_video,quarantine,stream_summary


@dataclass(frozen=True)
class Thumbnail:
    status:str
    detail:str


def native_thumbnail(path):
    if os.name!='nt':return Thumbnail('unavailable','Windows Shell este disponibil doar pe Windows')
    import ctypes as c
    from ctypes import wintypes as w
    import uuid
    class GUID(c.Structure):
        _fields_=[('a',c.c_uint32),('b',c.c_uint16),('d',c.c_uint16),('e',c.c_ubyte*8)]
    class SIZE(c.Structure):_fields_=[('cx',c.c_long),('cy',c.c_long)]
    iid=GUID.from_buffer_copy(uuid.UUID('bcc18b79-ba16-442f-80c4-8a59c30c463b').bytes_le)
    ole=c.WinDLL('ole32');shell=c.WinDLL('shell32');gdi=c.WinDLL('gdi32')
    ole.CoInitializeEx.argtypes=[c.c_void_p,w.DWORD];ole.CoInitializeEx.restype=c.c_long
    ole.CoUninitialize.argtypes=[];ole.CoUninitialize.restype=None
    shell.SHCreateItemFromParsingName.argtypes=[w.LPCWSTR,c.c_void_p,c.POINTER(GUID),c.POINTER(c.c_void_p)]
    shell.SHCreateItemFromParsingName.restype=c.c_long
    gdi.DeleteObject.argtypes=[c.c_void_p];gdi.DeleteObject.restype=w.BOOL
    hr=ole.CoInitializeEx(None,2)
    if hr<0:return Thumbnail('unavailable',f'COM HRESULT {hr & 0xffffffff:08x}')
    factory=c.c_void_p();bitmap=c.c_void_p()
    try:
        hr=shell.SHCreateItemFromParsingName(str(Path(path).absolute()),None,c.byref(iid),c.byref(factory))
        if hr<0 or not factory.value:return Thumbnail('unavailable',f'Shell item HRESULT {hr & 0xffffffff:08x}')
        table=c.cast(factory,c.POINTER(c.POINTER(c.c_void_p))).contents
        getimage=c.WINFUNCTYPE(c.c_long,c.c_void_p,SIZE,c.c_int,c.POINTER(c.c_void_p))(table[3])
        # SIIGBF_THUMBNAILONLY (0x8): never fall back to a generic file icon.
        hr=getimage(factory,SIZE(256,256),0x8,c.byref(bitmap))
        if hr>=0 and bitmap.value:return Thumbnail('available','Windows Shell a returnat un bitmap thumbnail-only')
        return Thumbnail('not-returned',f'Thumbnail-only HRESULT {hr & 0xffffffff:08x}')
    finally:
        if bitmap.value:gdi.DeleteObject(bitmap)
        if factory.value:
            table=c.cast(factory,c.POINTER(c.POINTER(c.c_void_p))).contents
            c.WINFUNCTYPE(c.c_ulong,c.c_void_p)(table[2])(factory)
        ole.CoUninitialize()


def child_probe(source,output):
    try:r=native_thumbnail(source)
    except Exception as e:r=Thumbnail('unavailable',str(e)[:500])
    with Path(output).open('x',encoding='utf-8') as stream:
        json.dump({'status':r.status,'detail':r.detail},stream)


def probe_thumbnail(path,ctx,timeout=15):
    if os.name!='nt':return Thumbnail('unavailable','Necesită Windows Shell')
    path=Path(path).absolute();ctx.check()
    with tempfile.TemporaryDirectory(prefix='mt-shell-') as tmp:
        result=Path(tmp)/'result.json'
        entry=[] if getattr(sys,'frozen',False) else [str(Path(__file__).parent.parent/'launch.py')]
        p=subprocess.Popen([sys.executable,*entry,'--thumbnail-probe',str(path),str(result)],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            start=monotonic()
            while p.poll() is None:
                ctx.check()
                if monotonic()-start>timeout:return Thumbnail('unavailable','Timeout furnizor miniatură')
                sleep(.08)
            if p.returncode or not result.is_file():return Thumbnail('unavailable','Proces Shell fără răspuns valid')
            r=json.loads(result.read_text(encoding='utf-8'))
            if r.get('status') not in ('available','not-returned','unavailable'):return Thumbnail('unavailable','Răspuns Shell necunoscut')
            return Thumbnail(r['status'],str(r['detail'])[:500])
        except (OSError,ValueError,KeyError) as e:return Thumbnail('unavailable',str(e)[:500])
        finally:stop_process(p)


@dataclass
class Fix:
    source:Path
    status:str
    original:Path
    output:Path|None
    detail:str


def fix_one(source,destination,state,ctx,*,allow_recode=False,allow_mkv=False,root=None,expected=None):
    source=Path(source).absolute();root=Path(root or source.parent).absolute();before=identity(source)
    if expected is not None and before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
    ctx.progress(0,None,f'{source.name} · verific miniatura în Windows',force=True)
    original_probe=probe_thumbnail(source,ctx)
    if original_probe.status=='available':return Fix(source,'already-visible',source,None,original_probe.detail)
    if original_probe.status=='unavailable':return Fix(source,'uncertain-shell',source,None,original_probe.detail)
    ctx.progress(0,None,f'{source.name} · verific integritatea video și audio',force=True)
    check=diagnose(source,ctx)
    if identity(source)!=before:raise MediaError('Sursă schimbată')
    if check.status=='corrupt':
        try:original=quarantine(source,root,state,before,ctx)
        except (OSError,ValueError,RuntimeError) as e:return Fix(source,'corrupt-held',source,None,check.detail+' | '+str(e))
        return Fix(source,'corrupt',original,None,check.detail)
    if check.status!='healthy':return Fix(source,'uncertain-media',source,None,check.detail)
    destination=direct_directory(destination);fixed=direct_directory(destination/'Fixate');guard=disk_guard(fixed)
    ext=source.suffix.lower().lstrip('.');ext=ext if ext in FORMATS else 'mkv'
    attempts=[('remux',ext,['-map','0','-c','copy',*(['-movflags','+faststart'] if ext in ('mp4','mov') else [])])]
    if allow_mkv and ext!='mkv':
        # This PC has a working MKV handler but fails to extract MP4 thumbnails.
        first=ext=='mp4' and '8004b200' in original_probe.detail.lower()
        attempts.insert(0 if first else 1,('mkv','mkv',['-map','0','-c','copy']))
    if allow_recode:attempts.append(('recode','mp4',['-map','0:V:0','-map','0:a?','-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',
        '-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2','-fps_mode','passthrough','-c:a','aac','-b:a','160k',
        '-threads',str(ctx.profile.threads),'-movflags','+faststart']))
    notes=[original_probe.detail]
    with tempfile.TemporaryDirectory(prefix='.mt-thumbnail-',dir=fixed) as temp:
        for i,(mode,ext,args) in enumerate(attempts):
            stage=Path(temp)/f'proba-{mode}.{ext}'
            try:
                ctx.progress(0,None,f'{source.name} · {mode} → {ext.upper()} · copie temporară',force=True)
                ffmpeg(['-xerror','-i',source,*args,stage],ctx,guard=guard)
                verified=identity(stage)
                candidate=probe_thumbnail(stage,ctx)
                if candidate.status!='available':
                    notes.append(f'{mode}: {candidate.detail}');continue
                ctx.progress(0,None,f'{source.name} · miniatură găsită, verific copia integral',force=True)
                if identity(stage)!=verified:raise MediaError('Copie schimbată')
                verified_video(stage,ctx,check.meta,copied=mode in ('remux','mkv'))
                if mode in ('remux','mkv') and stream_summary(source,ctx)!=stream_summary(stage,ctx):raise MediaError('Fluxurile remux diferă')
                if identity(source)!=before or identity(stage)!=verified:raise MediaError('Sursă sau rezultat schimbat')
                out=available(fixed/(source.stem+'_Fixed.'+ext));ctx.check();publish_file(stage,out)
                final=probe_thumbnail(out,ctx)
                if identity(out)!=verified or identity(source)!=before:
                    return Fix(source,'candidate-only',source,out,'Sursă sau rezultat schimbat în timpul verificării Shell')
                if final.status!='available':return Fix(source,'candidate-only',source,out,'Miniatură finală neconfirmată; original păstrat')
                if mode=='mkv':
                    return Fix(source,'fixed-mkv',source,out,'Miniatură MKV confirmată. Original păstrat pe loc.')
                originals=direct_directory(destination/'Originale')
                if source.parent==originals:return Fix(source,'fixed-'+mode,source,out,final.detail)
                original=available(originals/source.name)
                try:
                    with Journal(Path(state)/'journal.sqlite3') as journal:
                        if identity(out)!=verified:raise ValueError('Rezultat schimbat înaintea mutării')
                        journal.move(source,original,ctx,kind='thumbnail-original',expected=before)
                except (OSError,ValueError,RuntimeError) as e:return Fix(source,'candidate-only',source,out,'Miniatură confirmată; mutare original neconfirmată: '+str(e))
                return Fix(source,'fixed-'+mode,original,out,final.detail)
            except (OSError,ValueError,MediaError) as e:notes.append(mode+': '+str(e)[:300])
    return Fix(source,'unfixed',source,None,' | '.join(notes))


def fix_thumbnails(source,destination,state,ctx,allow_recode=False,allow_mkv=False):
    source=Path(source).absolute();state=direct_directory(state)
    if not source.is_file() and not source.is_dir():raise ValueError('Sursă invalidă')
    fd,report=tempfile.mkstemp(prefix='thumbnails-',suffix='.csv',dir=state)
    counts={}
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['sursă','stare','original','rezultat','detalii'])
        def one(path,root,expected=None):
            try:
                result=fix_one(path,destination,state,ctx,allow_recode=allow_recode,allow_mkv=allow_mkv,root=root,expected=expected)
                counts[result.status]=counts.get(result.status,0)+1
                writer.writerow([result.source,result.status,result.original,result.output or '',result.detail])
            except Cancelled:writer.writerow([path,'anulat','','','Verifică rezultatele și jurnalul']);stream.flush();raise
            except (OSError,ValueError,RuntimeError,MediaError) as e:
                counts['error']=counts.get('error',0)+1;writer.writerow([path,'error','','',str(e)[:1000]])
            stream.flush()
        if source.is_file():one(source,source.parent)
        else:
            with Catalog(state) as index:
                total=index.scan(source,ctx,False,'video')
                for i,row in enumerate(index.rows('video'),1):one(row[1],source,row[2:4]);ctx.progress(i,total,str(counts))
    labels={'fixed-mkv':'MKV în Fixate (original păstrat)','fixed-remux':'Reparate fără recodare',
            'fixed-recode':'Recodate','already-visible':'Deja vizibile','unfixed':'Windows nu a confirmat miniatura, original păstrat',
            'uncertain-shell':'Windows indisponibil','candidate-only':'Copie de verificat','error':'Erori'}
    return '; '.join(f'{labels.get(k,k)}: {v}' for k,v in sorted(counts.items()))+f'. Raport: {report}'
