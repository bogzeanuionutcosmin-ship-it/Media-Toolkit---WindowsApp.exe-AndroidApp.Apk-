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
from .converter import direct_directory
from .engine import MediaError,stop_process
from .files import identity
from .jobs import Cancelled



@dataclass(frozen=True)
class Thumbnail:
    status:str
    detail:str


def native_thumbnail(path,force=False):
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
        if force:
            def guid(value):return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)
            item,cache,shared=c.c_void_p(),c.c_void_p(),c.c_void_p()
            def method(obj,slot,restype,*args):
                table=c.cast(obj,c.POINTER(c.POINTER(c.c_void_p))).contents
                return c.WINFUNCTYPE(restype,c.c_void_p,*args)(table[slot])
            try:
                cls=guid('50ef4544-ac9f-4a8e-b21b-8a26180db13f')
                iid_cache=guid('f676c15d-596a-4ce2-8234-33996f445db1')
                iid_item=guid('43826d1e-e718-42ee-bc55-a1e261c37bfe')
                hr=ole.CoCreateInstance(c.byref(cls),None,1,c.byref(iid_cache),c.byref(cache))
                if hr>=0:
                    hr=shell.SHCreateItemFromParsingName(str(Path(path).absolute()),None,c.byref(iid_item),c.byref(item))
                if hr>=0:
                    ptr=c.c_void_p
                    get=method(cache,3,c.c_long,ptr,c.c_uint,c.c_uint,ptr,ptr,ptr)
                    hr=get(cache,item,256,4,c.byref(shared),None,None)
                if hr<0 or not shared.value:
                    return Thumbnail('not-returned',f'Cache HRESULT {hr & 0xffffffff:08x}')
            finally:
                for obj in (shared,item,cache):
                    if obj.value:method(obj,2,c.c_ulong)(obj)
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


def fix_one(source,destination,state,ctx,*,expected=None,session=None):
    source=Path(source).absolute()
    before=identity(source)
    if expected is not None and before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
    ctx.progress(5,100,'verific miniatura în Windows',force=True)
    probe=session.probe if session else probe_thumbnail
    original=probe(source,ctx)
    if original.status=='available':return Fix(source,'already-visible',source,None,original.detail)
    if original.status!='not-returned':return Fix(source,'uncertain-shell',source,None,original.detail)
    if os.name=='nt' and before[2]:
        import ctypes
        ctx.progress(50,100,'cer reîmprospătarea în Explorer',force=True)
        # SHCNE_UPDATEITEM, SHCNF_PATHW. No write handle to the video.
        ctypes.windll.shell32.SHChangeNotify(0x2000,5,ctypes.c_wchar_p(str(source)),None)
        ctx.progress(75,100,'verific din nou miniatura',force=True)
        refreshed=session.probe(source,ctx,force=True) if session else probe(source,ctx)
        if identity(source)!=before:raise MediaError('Sursă schimbată extern')
        if refreshed.status=='available':return Fix(source,'refreshed',source,None,refreshed.detail)
        original=refreshed
    from .thumbnail_diagnostics import explain_missing
    hint=explain_missing(source) if original.status=='not-returned' else ''
    if state and before[2] and session:
        from .engine import ffmpeg
        from .files import direct_directory_identity
        import hashlib
        folder=Path(state)/'Miniaturi'
        folder.mkdir(exist_ok=True)
        direct_directory_identity(folder)
        key=hashlib.sha256(str((str(source),before)).encode()).hexdigest()
        target=folder/(key+'.jpg')
        for at in ('1','0','5'):
            ctx.progress(90,100,'încerc extragerea unui cadru la '+at+'s',force=True)
            try:
                data=ffmpeg(['-ss',at,'-i',source,'-map','0:V:0','-frames:v','1','-an',
                    '-vf','scale=384:384:force_original_aspect_ratio=decrease','-c:v','mjpeg',
                    '-threads','1','-f','image2pipe','-'],ctx,timeout=18)
            except MediaError:continue
            if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):continue
            if identity(source)!=before:raise MediaError('Sursă schimbată extern')
            if not target.exists():
                with target.open('xb') as f:f.write(data)
            return Fix(source,'local-preview',source,target,'Cadru JPEG local. Explorer nu a confirmat miniatura. '+hint)
    return Fix(source,'unfixed' if original.status=='not-returned' else 'uncertain-shell',
               source,None,' · '.join(filter(None,[original.detail,hint])))


def fix_thumbnails(source,destination,state,ctx):
    source=Path(source).absolute();state=direct_directory(state)
    if not source.is_file() and not source.is_dir():raise ValueError('Sursă invalidă')
    from .mp4_shell import configure_all
    associations=configure_all(ctx)
    fd,report=tempfile.mkstemp(prefix='thumbnails-',suffix='.csv',dir=state)
    counts={}
    from .shell_session import ShellSession
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream, ShellSession() as session:
        writer=csv.writer(stream);writer.writerow(['sursă','stare','original','rezultat','detalii'])
        def one(path,done,total,expected=None):
            current=FileProgress(ctx,done,total,path)
            try:
                result=fix_one(path,destination,state,current,expected=expected,session=session)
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
    labels={'refreshed':'Reafișate','already-visible':'Deja vizibile','unfixed':'Fără miniatură',
            'local-preview':'JPEG local, neconfirmat în Explorer','uncertain-shell':'Windows indisponibil','error':'Erori'}
    return ' · '.join(f'{labels.get(k,k)}: {v}' for k,v in sorted(counts.items()))+f'. Raport: {report} · {associations}'
