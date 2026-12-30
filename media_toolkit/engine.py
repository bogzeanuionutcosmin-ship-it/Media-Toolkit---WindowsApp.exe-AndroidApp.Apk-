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
    if os.name=='nt' and found:
        # Chocolatey PATH commonly resolves a launcher shim. Killing only
        # that shim leaves the decoder alive and the video handle locked.
        # Prefer the actual installed binary under its known package folder.
        root=Path(os.environ.get('ChocolateyInstall',r'C:\ProgramData\chocolatey'))
        if Path(found).parent==root/'bin':
            base=root/'lib'/'ffmpeg'/'tools'
            candidates=[base/'bin'/exe,*sorted(base.glob('*/bin/'+exe))]
            for p in candidates:
                if p.is_file():return str(p)
    if not found: raise MediaError(f'{exe} indisponibil. Instalează FFmpeg sau pune-l în tools/')
    return found


def stop_process(process):
    """Wait for termination; on Windows also terminate an accidental shim tree."""
    if process.poll() is None:
        if os.name=='nt':
            try:
                # The PID belongs to the process we just spawned. No shell,
                # and no broad process-name matching.
                subprocess.run([str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'taskkill.exe'),'/PID',str(process.pid),'/T','/F'],
                    stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                    timeout=5,creationflags=subprocess.CREATE_NO_WINDOW,check=False)
            except (OSError,subprocess.TimeoutExpired):pass
        if process.poll() is None:process.terminate()
    try:process.wait(timeout=3)
    except subprocess.TimeoutExpired:process.kill();process.wait()


def run_tool(tool, args, ctx, timeout=None, output_limit=2*1024*1024, guard=None):
    ctx.check()
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        p = subprocess.Popen([find_tool(tool),*map(str,args)],stdin=subprocess.DEVNULL,stdout=output,stderr=errors,creationflags=flags)
        started = time.monotonic()
        try:
            while p.poll() is None:
                if getattr(ctx,'control',None) and ctx.control.paused.is_set():
                    paused_at=time.monotonic()
                    ctx.check()
                    started+=time.monotonic()-paused_at
                ctx.check()
                if guard: guard()
                remaining = timeout-(time.monotonic()-started) if timeout else None
                if remaining is not None and remaining<=0:
                    raise MediaError(f'{tool}: timp maxim depășit')
                if os.fstat(output.fileno()).st_size > output_limit or os.fstat(errors.fileno()).st_size > output_limit:
                    raise MediaError(f'{tool}: limita diagnosticelor depășită')
                # On Windows wait() uses the process handle, returning as
                # soon as the process exits instead of rounding every short
                # probe/decode up to the next 70 ms sleep. Preserve the same
                # maximum polling interval for cancel, disk and spool checks.
                try:
                    p.wait(timeout=.07 if remaining is None else min(.07,remaining))
                except subprocess.TimeoutExpired:
                    pass
            # A short process may exit before the polling loop observes it.
            # Recheck cancellation and both spool sizes on completion, too.
            ctx.check()
            if os.fstat(output.fileno()).st_size > output_limit or os.fstat(errors.fileno()).st_size > output_limit:
                raise MediaError(f'{tool}: limita diagnosticelor depășită')
            if p.returncode:
                errors.seek(0,2); length=errors.tell(); errors.seek(max(0,length-4096))
                raise MediaError(errors.read(4096).decode('utf-8','replace').strip() or f'{tool}: cod {p.returncode}')
            output.seek(0); data=output.read(output_limit+1)
            if len(data)>output_limit: raise MediaError('Rezultat prea mare')
            return data
        finally:
            stop_process(p)


def probe(path, ctx, *, quick=False, timeout=30):
    options=['-probesize','262144','-analyzeduration','500000'] if quick else []
    raw=run_tool('ffprobe',[*options,'-v','error','-protocol_whitelist','file,pipe','-select_streams','v','-show_entries','stream=width,height,avg_frame_rate,r_frame_rate,codec_name,duration,start_time,nb_frames,pix_fmt:stream_disposition=attached_pic:stream_tags=rotate:stream_side_data=rotation:format=format_name,duration,start_time','-of','json','-i',str(Path(path).absolute())],ctx,timeout=timeout)
    data=json.loads(raw); streams=data.get('streams',[])
    if not streams: raise MediaError('Niciun flux vizual detectat')
    s=next((v for v in streams if not v.get('disposition',{}).get('attached_pic')),streams[0]); f=data.get('format',{})
    def numeric(v):
        try: return float(v)
        except (ValueError,TypeError): return None
    try: fps=float(Fraction(s.get('avg_frame_rate','0/0')))
    except (ValueError,ZeroDivisionError): fps=None
    duration=numeric(f.get('duration')) or numeric(s.get('duration'))
    # A deliberately narrow opt-in to batched short-clip sampling. Unknown,
    # multi-video, rotated, attached-picture, offset and VFR-like metadata
    # retain independent seeking. Equal rates/counts are not proof of CFR.
    batch_safe=False
    try:
        count=int(s['nb_frames'])
        rate=Fraction(s['r_frame_rate'])
        average=Fraction(s['avg_frame_rate'])
        span=float(s['duration'])
        batch_safe=(len(streams)==1 and s.get('codec_name')=='h264'
            and s.get('pix_fmt')=='yuv420p'
            and f.get('format_name')=='mov,mp4,m4a,3gp,3g2,mj2'
            and Path(path).suffix.lower() in ('.mp4','.m4v','.mov')
            and numeric(s.get('start_time'))==0 and numeric(f.get('start_time'))==0
            and not s.get('disposition',{}).get('attached_pic')
            and not s.get('tags',{}).get('rotate') and not s.get('side_data_list')
            and 0<count<=480 and rate==average and rate>0 and fps is not None
            and duration is not None and abs(span-duration)<=.001
            and abs(float(count/rate)-span)<=.001)
    except (ValueError,TypeError,KeyError,ZeroDivisionError,OverflowError):
        pass
    return {'width':s.get('width'), 'height':s.get('height'), 'fps':fps,
            'duration':duration, 'codec':s.get('codec_name'), 'format':f.get('format_name'),
            'batch_safe':batch_safe}


def ffmpeg(args,ctx,timeout=None,guard=None):
    return run_tool('ffmpeg',['-hide_banner','-nostdin','-v','error','-n','-protocol_whitelist','file,pipe','-threads',str(ctx.profile.threads),'-filter_threads',str(ctx.profile.threads),'-filter_complex_threads',str(ctx.profile.threads),*args],ctx,timeout,guard=guard)
