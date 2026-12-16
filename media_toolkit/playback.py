"""CPU-bounded silent preview playback, using only one FFmpeg process.

A fixed-size raw RGB frame pipe, a single-slot queue and a reader thread
ensure cancellation never waits indefinitely for a blocked FFmpeg pipe.
"""
import math
import os
from pathlib import Path
from queue import Queue, Empty, Full
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic

from .engine import find_tool, MediaError, stop_process
from .files import identity
from .jobs import Cancelled
from .windows_sharing import wait_for_release

WIDTH,HEIGHT=420,320
FRAME_BYTES=WIDTH*HEIGHT*3
PPM_HEADER=f'P6\n{WIDTH} {HEIGHT}\n255\n'.encode('ascii')
RATES={'Economic':6,'Echilibrat':10,'Maxim':15}


def latest(queue,value):
    """Single producer, optional consumer; retain at most one newest value."""
    try:queue.get_nowait()
    except Empty:pass
    try:queue.put_nowait(value)
    except Full:pass


def _read_frames(pipe,queue,finished):
    try:
        index=0
        while not finished.is_set():
            data=pipe.read(FRAME_BYTES)
            if len(data)!=FRAME_BYTES:break
            latest(queue,(index,data));index+=1
    finally:
        try:pipe.close()
        finally:finished.set()


def _release_after_playback(path):
    # Preserve the original cancellation/decoder error if cleanup cannot
    # establish release. A successful playback must not hide a sharing lock.
    previous=sys.exc_info()[1]
    try:
        wait_for_release(path)
    except OSError as exc:
        if previous is None:raise MediaError(str(exc)) from exc
        previous.add_note(str(exc))


def play_preview(path,expected,start,ctx,stop,emit,*,video_stream=None):
    """Emit (approximate timestamp, PPM bytes). Never modifies source files."""
    from threading import Event
    path=Path(path).absolute();start=float(start)
    if not math.isfinite(start) or start<0:raise ValueError('Poziție invalidă')
    if stop.is_set():return start
    if identity(path)!=expected:raise ValueError('Fișier schimbat; reîncarcă preview')
    if video_stream is not None and (type(video_stream) is not int or video_stream<0):
        raise ValueError('Flux video invalid')
    video_map='0:v:0' if video_stream is None else f'0:{video_stream}'
    rate=RATES.get(ctx.profile.name,10)
    args=[find_tool('ffmpeg'),'-hide_banner','-nostdin','-v','error',
          '-protocol_whitelist','file,pipe','-threads',str(ctx.profile.threads),
          '-filter_threads','1','-ss',f'{start:.6f}','-re','-i',str(path),
          '-map',video_map,'-an','-sn','-dn','-vf',
          f'fps={rate},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2',
          '-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-']
    flags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name=='nt' else 0
    queue=Queue(maxsize=1);finished=Event();position=start
    with tempfile.TemporaryFile() as errors:
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=errors,creationflags=flags)
        reader=Thread(target=_read_frames,args=(p.stdout,queue,finished),name='preview-pipe',daemon=True)
        reader.start()
        last=last_identity=monotonic();seen=False
        try:
            while not stop.is_set():
                ctx.check();now=monotonic()
                if now-last_identity>=1:
                    if identity(path)!=expected:raise MediaError('Fișierul s-a schimbat în timpul redării')
                    last_identity=now
                if os.fstat(errors.fileno()).st_size>256*1024:raise MediaError('Prea multe erori de redare')
                try:index,data=queue.get(timeout=.08)
                except Empty:
                    if finished.is_set() and p.poll() is not None:break
                    if now-last>(12 if seen else 20):raise MediaError('Redare oprită: decodorul nu mai livrează cadre')
                    continue
                last=monotonic();seen=True;position=start+index/rate
                emit(position,PPM_HEADER+data)
            if not stop.is_set():
                if p.poll() is None:p.wait(timeout=2)
                if p.returncode:
                    errors.seek(0,2);size=errors.tell();errors.seek(max(0,size-2048))
                    raise MediaError(errors.read(2048).decode('utf-8','replace') or 'Decodorul video a eșuat')
                if not seen:raise MediaError('Niciun cadru disponibil pentru redare')
            return position
        finally:
            finished.set()
            stop_process(p)
            reader.join(timeout=3)
            # A blocked reader owns the pipe and closes it itself; closing
            # from this thread could wait forever on its internal I/O lock.
            if reader.is_alive():
                error=MediaError('Fluxul de previzualizare nu s-a închis în timpul permis')
                previous=sys.exc_info()[1]
                if previous is None:raise error
                previous.add_note(str(error))
            _release_after_playback(path)


def play_audio_video(path,expected,start,ctx,stop,*,video_stream=None,audio_stream=None,duration=None):
    """Optional independent FFplay window, synchronized A/V by FFplay.

    Position in the Tk preview is not updated from FFplay. The process lives
    on the same serial worker and is stopped/waited before any subsequent move.
    """
    from time import sleep
    path=Path(path).absolute();start=float(start)
    if not math.isfinite(start) or start<0:raise ValueError('Poziție invalidă')
    if stop.is_set():return
    ctx.check()
    if identity(path)!=expected:raise ValueError('Fișier schimbat; reîncarcă preview')
    for stream in (video_stream,audio_stream):
        if stream is not None and (type(stream) is not int or stream<0):
            raise ValueError('Flux multimedia invalid')
    if duration is not None:
        duration=float(duration)
        if not math.isfinite(duration) or duration<=0:
            raise ValueError('Durată de redare invalidă')
    selection=[]
    if video_stream is not None:selection+=['-vst',str(video_stream)]
    if audio_stream is not None:selection+=['-ast',str(audio_stream)]
    if duration is not None:selection+=['-t',f'{duration:.9f}']
    try:tool=find_tool('ffplay')
    except MediaError as e:raise MediaError('FFplay opțional lipsește; redarea silențioasă rămâne disponibilă') from e
    args=[tool,'-hide_banner','-loglevel','error','-nostats','-autoexit','-framedrop','-sync','audio',
          '-protocol_whitelist','file,pipe','-threads',str(ctx.profile.threads),'-filter_threads','1',
          '-x','640','-y','480','-window_title','Media Toolkit - preview audio/video','-sn',
          *selection,'-ss',f'{start:.9f}','-i',str(path)]
    flags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name=='nt' else 0
    with tempfile.TemporaryFile() as errors:
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=errors,creationflags=flags)
        last=monotonic()
        try:
            while p.poll() is None and not stop.is_set():
                ctx.check();now=monotonic()
                if now-last>=1:
                    if identity(path)!=expected:raise MediaError('Fișier schimbat în timpul redării')
                    last=now
                if os.fstat(errors.fileno()).st_size>256*1024:raise MediaError('Prea multe erori de redare')
                sleep(.08)
            if not stop.is_set():
                ctx.check()
                if p.returncode or os.fstat(errors.fileno()).st_size:
                    errors.seek(0,2);size=errors.tell();errors.seek(max(0,size-2048))
                    raise MediaError(errors.read(2048).decode('utf-8','replace') or 'FFplay a eșuat')
        finally:
            stop_process(p)
            _release_after_playback(path)


class PrefetchCancelled(Cancelled):
    pass


class ScopedPreview:
    """Cancel only opportunistic prefetch, never a user's queued move."""
    def __init__(self,ctx,stop):
        self.ctx=ctx;self.stop=stop;self.profile=ctx.profile
    def check(self):
        self.ctx.check()
        if self.stop.is_set():raise PrefetchCancelled('Prefetch oprit')
    def progress(self,*args,**kwargs):
        self.check()
        self.ctx.progress(*args,**kwargs)
