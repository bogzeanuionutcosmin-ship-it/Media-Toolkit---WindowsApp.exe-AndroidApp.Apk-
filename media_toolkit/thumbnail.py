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
from .files import identity
from .jobs import Cancelled
from .media_health import diagnose,verified_video,stream_summary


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


def stream_hashes(path,ctx):
    hashes=ffmpeg(['-xerror','-i',path,'-map','0','-c','copy','-f','streamhash','-hash','sha256','pipe:1'],ctx)
    if not hashes.strip():raise MediaError('Lipsesc amprentele fluxurilor')
    return hashes


def replace_checked(source,stage,before,verified,ctx):
    # Keep a hard link outside the disposable stage until the final Shell probe.
    import uuid
    backup=source.with_name('.mt-original-'+uuid.uuid4().hex+'.bak')
    ctx.check()
    os.link(source,backup)
    try:
        if identity(backup)!=before or identity(source)!=before or identity(stage)!=verified:
            raise MediaError('Sursă sau rezultat schimbat')
        os.replace(stage,source)
    except BaseException:
        backup.unlink()
        raise
    try:
        final=probe_thumbnail(source,ctx)
        ctx.check()
        if final.status!='available' or identity(source)!=verified or identity(backup)!=before:
            raise MediaError('Verificarea finală a eșuat')
    except BaseException:
        try:
            if identity(source)[:2]!=verified[:2]:raise OSError('Fișier înlocuit extern')
            os.replace(backup,source)
        except (OSError,ValueError) as error:
            raise RuntimeError(f'Restaurare blocată. Original salvat în {backup}') from error
        raise
    backup.unlink()
    return Fix(source,'fixed-remux',source,source,final.detail)


class FileProgress:
    def __init__(self,parent,done,total,path):
        self.parent,self.done,self.total,self.name=parent,done,total,Path(path).name
        self.percent=0

    def __getattr__(self,key):
        return getattr(self.parent,key)

    def progress(self,done,total=None,message='',force=False):
        if total==100:self.percent=max(self.percent,done)
        self.parent.file_percent=self.percent
        self.parent.progress(self.done,self.total,f'{self.name} · {message}',force=True)

    def finish(self):
        self.parent.file_percent=100
        self.parent.progress(self.done+1,self.total,self.name,force=True)


def fix_one(source,destination,state,ctx,*,expected=None):
    source=Path(source).absolute()
    before=identity(source)
    if expected is not None and before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
    ctx.progress(5,100,'verific miniatura în Windows',force=True)
    original=probe_thumbnail(source,ctx)
    if original.status=='available':return Fix(source,'already-visible',source,None,original.detail)
    if original.status!='not-returned':return Fix(source,'uncertain-shell',source,None,original.detail)
    ext=source.suffix.lower().lstrip('.')
    if ext not in FORMATS or source.stat().st_nlink!=1 or not before[2]:
        return Fix(source,'unfixed',source,None,'Format neacceptat, legături multiple sau fișier gol')
    if ext=='mp4' and '8004b200' in original.detail.lower() and os.name=='nt':
        from .mp4_shell import registered
        if registered() is None:
            return Fix(source,'missing-handler',source,None,'Folosește butonul Activează miniaturile MP4 în Windows')
    args=['-map','0','-map_metadata','0','-map_chapters','0','-c','copy']
    if ext in ('mp4','mov'):args+=['-movflags','+faststart']
    with tempfile.TemporaryDirectory(prefix='.mt-thumbnail-',dir=source.parent) as temp:
        stage=Path(temp)/source.name
        try:
            ctx.progress(15,100,'reconstruiesc fără recodare',force=True)
            ffmpeg(['-xerror','-i',source,*args,stage],ctx,guard=disk_guard(source.parent))
            verified=identity(stage)
            ctx.progress(30,100,'verific miniatura copiei',force=True)
            candidate=probe_thumbnail(stage,ctx)
            if candidate.status!='available':return Fix(source,'unfixed',source,None,candidate.detail)
            ctx.progress(40,100,'verific integral originalul și rezultatul',force=True)
            check=diagnose(source,ctx)
            if check.status!='healthy':return Fix(source,'uncertain-media',source,None,check.detail)
            ctx.progress(60,100,'verific decodarea rezultatului',force=True)
            verified_video(stage,ctx,check.meta,copied=True)
            ctx.progress(80,100,'compar fluxurile',force=True)
            if stream_summary(source,ctx)!=stream_summary(stage,ctx) or stream_hashes(source,ctx)!=stream_hashes(stage,ctx):
                raise MediaError('Fluxurile diferă')
            ctx.progress(95,100,'confirm miniatura finală',force=True)
            return replace_checked(source,stage,before,verified,ctx)
        except (OSError,ValueError,MediaError) as error:
            return Fix(source,'unfixed',source,None,str(error)[:500])


def fix_thumbnails(source,destination,state,ctx):
    source=Path(source).absolute();state=direct_directory(state)
    if not source.is_file() and not source.is_dir():raise ValueError('Sursă invalidă')
    fd,report=tempfile.mkstemp(prefix='thumbnails-',suffix='.csv',dir=state)
    counts={}
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['sursă','stare','original','rezultat','detalii'])
        def one(path,done,total,expected=None):
            current=FileProgress(ctx,done,total,path)
            try:
                result=fix_one(path,destination,state,current,expected=expected)
                counts[result.status]=counts.get(result.status,0)+1
                writer.writerow([result.source,result.status,result.original,result.output or '',result.detail])
            except Cancelled:writer.writerow([path,'anulat','','','Verifică rezultatele și jurnalul']);stream.flush();raise
            except (OSError,ValueError,RuntimeError,MediaError) as e:
                counts['error']=counts.get('error',0)+1;writer.writerow([path,'error','','',str(e)[:1000]])
            stream.flush()
            current.finish()
        if source.is_file():one(source,0,1)
        else:
            with Catalog(state) as index:
                total=index.scan(source,ctx,False,'video')
                for i,row in enumerate(index.rows('video'),1):one(row[1],i-1,total,row[2:4])
    labels={'missing-handler':'MP4 fără asociere Windows · apasă Activează miniaturile MP4','fixed-remux':'Reparate pe loc','already-visible':'Deja vizibile','unfixed':'Nereparate',
            'uncertain-media':'Integritate neconfirmată','uncertain-shell':'Windows indisponibil','error':'Erori'}
    return '; '.join(f'{labels.get(k,k)}: {v}' for k,v in sorted(counts.items()))+f'. Raport: {report}'
