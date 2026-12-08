"""CPU-bounded silent preview playback, using only one FFmpeg process.

A fixed-size raw RGB frame pipe, a single-slot queue and a reader thread
ensure cancellation never waits indefinitely for a blocked FFmpeg pipe.
"""
import math
import os
from pathlib import Path
from queue import Queue, Empty, Full
import subprocess
import tempfile
from threading import Thread
from time import monotonic

from .engine import find_tool, MediaError
from .files import identity
from .jobs import Cancelled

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
        finished.set()


def play_preview(path,expected,start,ctx,stop,emit):
    """Emit (approximate timestamp, PPM bytes). Never modifies source files."""
    from threading import Event
    path=Path(path).absolute();start=float(start)
    if not math.isfinite(start) or start<0:raise ValueError('Poziție invalidă')
    if stop.is_set():return start
    if identity(path)!=expected:raise ValueError('Fișier schimbat; reîncarcă preview')
    rate=RATES.get(ctx.profile.name,10)
    args=[find_tool('ffmpeg'),'-hide_banner','-nostdin','-v','error',
          '-protocol_whitelist','file,pipe','-threads',str(ctx.profile.threads),
          '-filter_threads','1','-ss',f'{start:.6f}','-re','-i',str(path),
          '-map','0:v:0','-an','-sn','-dn','-vf',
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
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.wait()
            reader.join(timeout=3)
            p.stdout.close()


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
