"""Opt-in Explorer thumbnail association. Never change the default player."""
from pathlib import Path
import tempfile
from .engine import ffmpeg,MediaError
from .catalog import VIDEO
from .thumbnail import probe_thumbnail

SLOT=r'.mp4\ShellEx\{e357fccd-a995-4576-b01f-234630154e96}'
USER='Software\\Classes\\'+SLOT
HANDLER='{9DBD2C50-62AD-11D0-B806-00C04FD706EC}'
MARK='MediaToolkitThumbnailV1'


SPECIAL=frozenset({'.f4v','.mxf','.rm','.rmvb'})
CUSTOM='{8C313344-71ED-405E-9337-747B0719E8B6}'
CLASS_KEY='Software\\Classes\\CLSID\\'+CUSTOM
SERVER=CLASS_KEY+r'\InprocServer32'


def provider_path():
    import sys
    tools=Path(sys.executable).parent/'tools' if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]/'tools'
    dll=tools/'MediaThumbnail.dll'
    if not dll.is_file() or not (tools/'ffmpeg.exe').is_file():
        raise ValueError('Lipsește componenta MediaThumbnail sau FFmpeg.')
    return str(dll)


def register_provider():
    import winreg as reg
    path=provider_path()
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER,CLASS_KEY,0,reg.KEY_READ|reg.KEY_SET_VALUE) as key:
        if reg.QueryInfoKey(key)[:2]!=(0,0):
            if reg.QueryValueEx(key,MARK)[0]!=path or reg.QueryValue(key,'InprocServer32')!=path:
                raise ValueError('Există o altă înregistrare a furnizorului.')
            return
        reg.SetValueEx(key,MARK,0,reg.REG_SZ,path)
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER,SERVER,0,reg.KEY_SET_VALUE) as key:
        reg.SetValueEx(key,'ThreadingModel',0,reg.REG_SZ,'Apartment')
        reg.SetValueEx(key,'',0,reg.REG_SZ,path)


def unregister_unused():
    import winreg as reg
    if any(registered(e)==CUSTOM for e in SPECIAL):return
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,CLASS_KEY) as key:
            path=reg.QueryValueEx(key,MARK)[0]
            if path!=provider_path() or reg.QueryInfoKey(key)[:2]!=(1,1):return
        with reg.OpenKey(reg.HKEY_CURRENT_USER,SERVER) as server:
            if reg.QueryInfoKey(server)[:2]!=(0,2) or reg.QueryValueEx(server,'')[0]!=path:return
        reg.DeleteKey(reg.HKEY_CURRENT_USER,SERVER)
        reg.DeleteKey(reg.HKEY_CURRENT_USER,CLASS_KEY)
    except FileNotFoundError:pass


def notify():
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)


def slot(ext):
    if ext not in VIDEO:raise ValueError('Extensie video necunoscută')
    return ext+SLOT[4:]


def registered(ext='.mp4'):
    import winreg as reg
    try:
        with reg.OpenKey(reg.HKEY_CLASSES_ROOT,slot(ext)) as key:
            return reg.QueryValueEx(key,'')[0]
    except FileNotFoundError:
        return None


def owned(ext):
    import winreg as reg
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,USER.replace('.mp4',ext)) as key:
            return reg.QueryValueEx(key,MARK)[0]==reg.QueryValueEx(key,'')[0] in (HANDLER,CUSTOM)
    except FileNotFoundError:return False


def remove(ext='.mp4'):
    slot(ext)
    user=USER.replace('.mp4',ext)
    import winreg as reg
    with reg.OpenKey(reg.HKEY_CURRENT_USER,user,0,reg.KEY_READ|reg.KEY_SET_VALUE) as key:
        handler=reg.QueryValueEx(key,MARK)[0]
        if handler not in (HANDLER,CUSTOM) or reg.QueryValueEx(key,'')[0]!=handler:
            raise ValueError('Asocierea nu mai aparține MediaToolkit.')
        reg.DeleteValue(key,'')
        reg.DeleteValue(key,MARK)
        empty=reg.QueryInfoKey(key)[:2]==(0,0)
    if empty:reg.DeleteKey(reg.HKEY_CURRENT_USER,user)
    if handler==CUSTOM:unregister_unused()
    notify()
    return 'Asocierea adăugată de MediaToolkit a fost eliminată.'


def install(ext='.mp4'):
    slot(ext)
    user=USER.replace('.mp4',ext)
    import winreg as reg
    if registered(ext) is not None:raise ValueError('Există deja o asociere video. Nu o suprascriu.')
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER,user,0,reg.KEY_READ|reg.KEY_SET_VALUE) as key:
        if reg.QueryInfoKey(key)[:2]!=(0,0):raise ValueError('Există deja o configurare video.')
        handler=CUSTOM if ext in SPECIAL else HANDLER
        reg.SetValueEx(key,MARK,0,reg.REG_SZ,handler)
        try:reg.SetValueEx(key,'',0,reg.REG_SZ,handler)
        except BaseException:
            reg.DeleteValue(key,MARK)
            raise


def configure(ctx,undo=False,ext=".mp4"):
    slot(ext)
    if undo:return remove(ext)
    with tempfile.TemporaryDirectory(prefix='mt-mp4-') as tmp:
        sample=Path(tmp)/('test'+ext)
        ctx.progress(0,2,'Verific Explorer cu un clip generat local',force=True)
        make_sample(sample,ctx)
        before=probe_thumbnail(sample,ctx)
        if before.status=='available':return 'Windows afișează deja miniatura video de test. Nicio modificare.'
        if before.status!='not-returned':raise ValueError(before.detail)
        ctx.progress(1,2,'Verific furnizorul Windows pentru video',force=True)
        sample=sample.rename(Path(tmp)/('confirmare'+ext))
        if ext in SPECIAL:register_provider()
        try:install(ext)
        except BaseException:
            if ext in SPECIAL:unregister_unused()
            raise
        try:
            notify()
            after=probe_thumbnail(sample,ctx)
            if after.status!='available':raise ValueError('Miniatură neconfirmată. '+after.detail)
            ctx.progress(2,2,'Miniatură video verificată',force=True)
        except BaseException:
            remove(ext)
            raise
        return 'Windows a afișat miniatura video de test. Reîmprospătează folderul cu F5.'


PROFILES={
    '.mp4':('mp4','libx264'),'.m4v':('mp4','libx264'),'.mov':('mov','libx264'),'.qt':('mov','libx264'),
    '.mkv':('matroska','libx264'),'.3gp':('3gp','mpeg4'),'.avi':('avi','mpeg4'),
    '.webm':('webm','libvpx-vp9'),'.ogv':('ogg','libtheora'),
    '.wmv':('asf','wmv2'),'.asf':('asf','wmv2'),'.flv':('flv','flv'),
    '.f4v':('f4v','libx264'),'.vob':('vob','mpeg2video'),'.mxf':('mxf','mpeg2video'),
    '.rm':('rm','rv10'),'.rmvb':('rm','rv10'),
    **{ext:('mpegts','libx264') for ext in ('.mts','.m2ts','.ts')},
    **{ext:('mpeg','mpeg2video') for ext in ('.mpg','.mpeg','.mpe')},
    '.m1v':('mpeg1video','mpeg1video'),
    '.3gpp':('3gp','mpeg4'),
}


def make_sample(sample,ctx):
    fmt,codec=PROFILES[sample.suffix]
    size='720x576' if fmt=='mxf' else '320x192'
    flags=['-mpegts_m2ts_mode','1'] if sample.suffix in ('.mts','.m2ts') else []
    ffmpeg(['-f','lavfi','-i',f'testsrc2=size={size}:rate=25','-t','2',
            '-c:v',codec,'-threads','2','-pix_fmt','yuv420p',*flags,'-f',fmt,sample],ctx)


class FormatProgress:
    def __init__(self,parent,index,ext,count):
        self.parent,self.index,self.ext=parent,index,ext
        self.count=count

    def __getattr__(self,key):return getattr(self.parent,key)

    def progress(self,done,total,message,force=False):
        self.parent.progress(self.index,self.count,self.ext+' · '+message,force=True)


def configure_all(ctx,undo=False,special_only=False):
    groups={}
    selected=sorted(SPECIAL if special_only else VIDEO)
    count=len(selected)
    for i,ext in enumerate(selected):
        ctx.progress(i,count,'Explorer · '+ext,force=True)
        try:
            if undo:
                if not owned(ext):continue
                remove(ext)
                label='Retrase'
            elif registered(ext) is not None:
                label='Existente'
            else:
                result=configure(FormatProgress(ctx,i,ext,count),ext=ext)
                label='Funcționale deja' if 'deja' in result else 'Activate'
        except (ValueError,MediaError,OSError) as exc:
            label='Neconfirmate'
            if isinstance(exc,PermissionError):label='Acces refuzat'
        groups.setdefault(label,[]).append(ext)
    summary=' · '.join(f'{key} ({len(items)}) '+ ' '.join(items) for key,items in groups.items())
    ctx.progress(count,count,summary,force=True)
    return summary or 'Nicio asociere MediaToolkit de retras.'
