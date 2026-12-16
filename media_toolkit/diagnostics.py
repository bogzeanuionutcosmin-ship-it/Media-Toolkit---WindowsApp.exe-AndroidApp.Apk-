"""Offline target-machine preflight; only synthetic media, no user media scan."""
from pathlib import Path
import ctypes
import json
import os
import platform
import re
import shutil
import sys
import tempfile
from time import monotonic

from .converter import FORMATS,direct_directory
from .engine import find_tool,run_tool,ffmpeg
from .files import available,publish_file,verified_presence
from .jobs import Cancelled
from .media_health import verified_video
from .video_enhance import capabilities

CORE_FILTERS=('scale','fps','select','trim','hqdn3d','deblock','unsharp','eq','deshake','minterpolate')
# Windows SDK PF_* identifiers. The newer features require Windows 10
# build 19041 or newer; false means not reported, not necessarily absent.
CPU_FEATURES={'sse':6,'sse2':10,'sse3':13,'ssse3':36,'sse4_1':37,
              'sse4_2':38,'avx':39,'avx2':40,'avx512f':41}


def _cpu_features():
    result={'method':'Windows IsProcessorFeaturePresent','reported':{},
            'scope':'OS-reported features, not a CPU emulation or build requirement test'}
    if os.name!='nt':
        result['method']='unavailable on this platform'
        return result
    try:
        from ctypes import wintypes
        fn=ctypes.WinDLL('kernel32',use_last_error=True).IsProcessorFeaturePresent
        fn.argtypes=[wintypes.DWORD];fn.restype=wintypes.BOOL
        build=sys.getwindowsversion().build
        result['windows_build']=build
        result['reported']={name:(None if code>=36 and build<19041 else bool(fn(code)))
                            for name,code in CPU_FEATURES.items()}
    except (OSError,AttributeError,ValueError) as e:
        result['error']=str(e)[:250]
    return result


def scalar_smoke(parent,ctx):
    """Test FFmpeg's explicit scalar dispatch mode, not a legacy CPU emulator.

    -cpuflags 0 affects FFmpeg dispatch, not every linked library or the
    compiler's minimum instruction set. x264 asm=0 requests its own fallback.
    """
    ctx.check()
    try:
        with tempfile.TemporaryDirectory(prefix='.mt-scalar-',dir=parent) as tmp:
            sample=Path(tmp)/'scalar.mp4';start=monotonic()
            ffmpeg(['-cpuflags','0','-f','lavfi','-i','testsrc2=size=128x96:rate=20',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                    '-t','1','-c:v','libx264','-preset','veryfast','-x264-params','asm=0',
                    '-pix_fmt','yuv420p','-threads','1','-c:a','aac',sample],ctx,timeout=60)
            ffmpeg(['-cpuflags','0','-xerror','-i',sample,'-map','0:v:0','-map','0:a:0',
                    '-f','null','-'],ctx,timeout=60)
            meta=verified_video(sample,ctx)
            if (meta['width'],meta['height'],meta['decoded_frames'],len(meta['audio']))!=(128,96,20,1):
                raise ValueError('Rezultat scalar diferit de fixture')
            return {'status':'pass','frames':20,'audio_tracks':1,
                    'seconds':round(monotonic()-start,3),
                    'ffmpeg_cpuflags':'0','x264_asm_requested':'0',
                    'legacy_cpu_emulated':False}
    except Cancelled:raise
    except Exception as e:
        return {'status':'failed','error':str(e)[:1200],
                'legacy_cpu_emulated':False}


def _memory():
    try:
        if os.name=='nt':
            class Memory(ctypes.Structure):
                _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),
                         *[(name,ctypes.c_uint64) for name in ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]]
            data=Memory();data.length=ctypes.sizeof(data)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)):
                return {'total_bytes':data.total,'available_bytes':data.available}
        elif hasattr(os,'sysconf'):
            return {'total_bytes':os.sysconf('SC_PHYS_PAGES')*os.sysconf('SC_PAGE_SIZE'),
                    'available_bytes':os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')}
    except (OSError,ValueError,AttributeError):pass
    return {}


def _version(name,ctx):
    try:
        path=find_tool(name)
        raw=run_tool(name,['-version'],ctx,timeout=10).decode('utf-8','replace')
        lines=raw.splitlines()
        if not lines or not lines[0].startswith(name+' version'):
            raise ValueError('Răspuns versiune neașteptat')
        return {'available':True,'path':path,'version':lines[0][:300],
                'configuration':next((x[:8000] for x in lines if x.startswith('configuration:')),'')}
    except Cancelled:raise
    except Exception as e:return {'available':False,'error':str(e)[:800]}


def _encoder_names(raw):
    names=set()
    for line in raw.decode('utf-8','replace').splitlines():
        # Flag layout varies with FFmpeg version; ignore legend rows.
        match=re.match(r'^\s*[VA][.A-Z]*\s+([a-zA-Z0-9_-]+)\s+',line)
        if match:names.add(match.group(1))
    return names


def run_diagnostics(output,ctx):
    """Write a no-clobber JSON report even when tools are missing.

    'ready' means the small CPU H.264/AAC smoke passed, not release readiness.
    """
    output=Path(output).absolute();parent=direct_directory(output.parent)
    if verified_presence(output):raise FileExistsError(output)
    ctx.check()
    report={'schema':1,'ready':False,'scope':'basic synthetic CPU preflight; not full compatibility/acceptance',
            'system':{'platform':platform.platform(),'machine':platform.machine(),'processor':platform.processor() or os.environ.get('PROCESSOR_IDENTIFIER',''),
                      'logical_cpus':os.cpu_count(),'memory':_memory(),'cpu_features':_cpu_features(),'python':platform.python_version(),
                      'frozen':bool(getattr(sys,'frozen',False)),'free_bytes_report_volume':shutil.disk_usage(parent).free},
            'profile':ctx.profile.name,'threads':ctx.profile.threads,'tools':{},'capabilities':{},'smoke':{'status':'not-run'},
            'scalar_smoke':{'status':'not-run','legacy_cpu_emulated':False}}
    for i,name in enumerate(('ffmpeg','ffprobe','ffplay')):
        ctx.progress(i,4,'Verificare '+name,force=True)
        report['tools'][name]=_version(name,ctx)
    if report['tools']['ffmpeg']['available']:
        features=report['capabilities']
        try:
            available_encoders=_encoder_names(run_tool('ffmpeg',['-hide_banner','-encoders'],ctx,timeout=10))
            configured={name for spec in FORMATS.values() for group in spec[:2] for name in group}
            features['configured_encoders_present']=sorted(configured&available_encoders)
            features['configured_encoders_missing']=sorted(configured-available_encoders)
            filters=capabilities(ctx)
            features['filters_present']=sorted(set(CORE_FILTERS)&filters)
            features['filters_missing']=sorted(set(CORE_FILTERS)-filters)
            raw=run_tool('ffmpeg',['-hide_banner','-hwaccels'],ctx,timeout=10).decode('utf-8','replace')
            features['hardware_advertised_not_tested']=[x.strip() for x in raw.splitlines() if x.strip() and ':' not in x][:64]
        except Cancelled:raise
        except Exception as e:features['error']=str(e)[:800]
    if all(report['tools'][n]['available'] for n in ('ffmpeg','ffprobe')):
        ctx.progress(3,4,'Test CPU sintetic (640×360, 2 secunde)',force=True)
        try:
            with tempfile.TemporaryDirectory(prefix='.mt-doctor-',dir=parent) as tmp:
                sample=Path(tmp)/'synthetic.mp4';start=monotonic()
                ffmpeg(['-f','lavfi','-i','testsrc2=size=640x360:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                        '-t','2','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-threads',str(ctx.profile.threads),
                        '-c:a','aac',sample],ctx,timeout=90)
                encoded=monotonic()-start
                meta=verified_video(sample,ctx)
                if (meta['width'],meta['height'],meta['decoded_frames'],len(meta['audio']))!=(640,360,50,1):
                    raise ValueError('Rezultat sintetic diferit de fixture')
                report['smoke']={'status':'pass','width':640,'height':360,'frames':50,'audio_tracks':1,
                                 'encode_seconds':round(encoded,3),'encode_and_verify_seconds':round(monotonic()-start,3),
                                 'bytes':sample.stat().st_size}
                report['ready']=True
        except Cancelled:raise
        except Exception as e:report['smoke']={'status':'failed','error':str(e)[:1200]}
        if report['ready']:
            ctx.progress(3,4,'Test fallback CPU scalar sintetic',force=True)
            report['scalar_smoke']=scalar_smoke(parent,ctx)
    else:report['smoke']={'status':'blocked','error':'FFmpeg și/sau ffprobe indisponibile'}
    ctx.check()
    fd,temp=tempfile.mkstemp(prefix='.mt-doctor-report-',suffix='.json',dir=parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2);stream.flush();os.fsync(stream.fileno())
        ctx.check();publish_file(temp,output)
    finally:Path(temp).unlink(missing_ok=True)
    ctx.progress(4,4,'Diagnostic salvat',force=True)
    return report


def doctor_report(state,ctx):
    path=available(Path(state)/'diagnostic.json')
    result=run_diagnostics(path,ctx)
    return f"Test CPU de bază: {result['smoke']['status']}; fallback scalar: {result['scalar_smoke']['status']}; FFplay: {'disponibil' if result['tools']['ffplay']['available'] else 'opțional lipsă'}. Raport: {path}"
