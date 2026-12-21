"""Opt-in Explorer thumbnail association. Never change the default player."""
from pathlib import Path
import tempfile
from .engine import ffmpeg
from .thumbnail import probe_thumbnail

SLOT=r'.mp4\ShellEx\{e357fccd-a995-4576-b01f-234630154e96}'
USER='Software\\Classes\\'+SLOT
HANDLER='{9DBD2C50-62AD-11D0-B806-00C04FD706EC}'
MARK='MediaToolkitThumbnailV1'


def notify():
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)


def registered():
    import winreg as reg
    try:
        with reg.OpenKey(reg.HKEY_CLASSES_ROOT,SLOT) as key:
            return reg.QueryValueEx(key,'')[0]
    except FileNotFoundError:
        return None


def remove():
    import winreg as reg
    with reg.OpenKey(reg.HKEY_CURRENT_USER,USER,0,reg.KEY_READ|reg.KEY_SET_VALUE) as key:
        if reg.QueryValueEx(key,MARK)[0]!=HANDLER or reg.QueryValueEx(key,'')[0]!=HANDLER:
            raise ValueError('Asocierea nu mai aparține MediaToolkit.')
        reg.DeleteValue(key,'')
        reg.DeleteValue(key,MARK)
        empty=reg.QueryInfoKey(key)[:2]==(0,0)
    if empty:reg.DeleteKey(reg.HKEY_CURRENT_USER,USER)
    notify()
    return 'Asocierea adăugată de MediaToolkit a fost eliminată.'


def install():
    import winreg as reg
    if registered() is not None:raise ValueError('Există deja o asociere MP4. Nu o suprascriu.')
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER,USER,0,reg.KEY_READ|reg.KEY_SET_VALUE) as key:
        if reg.QueryInfoKey(key)[:2]!=(0,0):raise ValueError('Există deja o configurare MP4.')
        reg.SetValueEx(key,MARK,0,reg.REG_SZ,HANDLER)
        try:reg.SetValueEx(key,'',0,reg.REG_SZ,HANDLER)
        except BaseException:
            reg.DeleteValue(key,MARK)
            raise


def configure(ctx,undo=False):
    if undo:return remove()
    with tempfile.TemporaryDirectory(prefix='mt-mp4-') as tmp:
        sample=Path(tmp)/'test.mp4'
        ctx.progress(0,2,'Verific suportul Explorer cu un MP4 generat local',force=True)
        ffmpeg(['-f','lavfi','-i','testsrc2=size=320x180:rate=15','-t','2',
                '-c:v','libx264','-pix_fmt','yuv420p',sample],ctx)
        before=probe_thumbnail(sample,ctx)
        if before.status=='available':return 'Windows afișează deja miniatura MP4 de test. Nicio modificare.'
        if before.status!='not-returned':raise ValueError(before.detail)
        ctx.progress(1,2,'Verific furnizorul Windows pentru MP4',force=True)
        sample=sample.rename(Path(tmp)/'confirmare.mp4')
        install()
        try:
            notify()
            after=probe_thumbnail(sample,ctx)
            if after.status!='available':raise ValueError('Miniatură neconfirmată. '+after.detail)
            ctx.progress(2,2,'Miniatură MP4 verificată',force=True)
        except BaseException:
            remove()
            raise
        return 'Windows a afișat miniatura MP4 de test. Reîmprospătează folderul cu F5.'
