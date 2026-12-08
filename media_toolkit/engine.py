"""FFmpeg adapters: bounded output, cooperative cancellation, no shell interpolation."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from fractions import Fraction


class MediaError(Exception): pass


def find_tool(name):
    exe = name + ('.exe' if os.name == 'nt' else '')
    base = Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent.parent
    for directory in (base/'tools', base, Path(getattr(sys,'_MEIPASS',base))/'tools'):
        p = directory/exe
        if p.is_file(): return str(p)
    found = shutil.which(exe)
    if not found: raise MediaError(f'{exe} indisponibil. Instalează FFmpeg sau pune-l în tools/')
    return found


def run_tool(tool, args, ctx, timeout=None, output_limit=2*1024*1024, guard=None):
    ctx.check()
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        p = subprocess.Popen([find_tool(tool),*map(str,args)],stdin=subprocess.DEVNULL,stdout=output,stderr=errors,creationflags=flags)
        started = time.monotonic()
        try:
            while p.poll() is None:
                ctx.check()
                if guard: guard()
                if timeout and time.monotonic()-started > timeout:
                    raise MediaError(f'{tool}: timp maxim depășit')
                if os.fstat(output.fileno()).st_size > output_limit or os.fstat(errors.fileno()).st_size > output_limit:
                    raise MediaError(f'{tool}: limita diagnosticelor depășită')
                time.sleep(.07)
            if p.returncode:
                errors.seek(0,2); length=errors.tell(); errors.seek(max(0,length-4096))
                raise MediaError(errors.read(4096).decode('utf-8','replace').strip() or f'{tool}: cod {p.returncode}')
            output.seek(0); data=output.read(output_limit+1)
            if len(data)>output_limit: raise MediaError('Rezultat prea mare')
            return data
        finally:
            if p.poll() is None:
                p.terminate()
                try: p.wait(timeout=2)
                except subprocess.TimeoutExpired: p.kill(); p.wait()


def probe(path, ctx):
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-select_streams','v:0','-show_entries','stream=width,height,avg_frame_rate,codec_name,duration:format=format_name,duration','-of','json','-i',str(Path(path).absolute())],ctx,timeout=30)
    data=json.loads(raw); streams=data.get('streams',[])
    if not streams: raise MediaError('Niciun flux vizual detectat')
    s=streams[0]; f=data.get('format',{})
    def numeric(v):
        try: return float(v)
        except (ValueError,TypeError): return None
    try: fps=float(Fraction(s.get('avg_frame_rate','0/0')))
    except (ValueError,ZeroDivisionError): fps=None
    return {'width':s.get('width'), 'height':s.get('height'), 'fps':fps,
            'duration':numeric(f.get('duration')) or numeric(s.get('duration')), 'codec':s.get('codec_name'), 'format':f.get('format_name')}


def ffmpeg(args,ctx,timeout=None,guard=None):
    return run_tool('ffmpeg',['-hide_banner','-nostdin','-v','error','-n','-protocol_whitelist','file,pipe','-threads',str(ctx.profile.threads),'-filter_threads',str(ctx.profile.threads),'-filter_complex_threads',str(ctx.profile.threads),*args],ctx,timeout,guard=guard)
