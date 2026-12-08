"""One exact-frame index for the selected Sorter video, created on demand.

The index stays on disk, never in the preview cache. Screen retirement is
non-blocking while an index/preview is being built; the worker closes it.
"""
from pathlib import Path
from threading import Event,Lock
import math

from .files import identity
from .jobs import Cancelled
from .video_cut import make_index,preview_frame


class _Scope:
    def __init__(self,ctx,retired):
        self.ctx=ctx;self.retired=retired;self.profile=ctx.profile
    def check(self):
        self.ctx.check()
        if self.retired.is_set():raise Cancelled('Previzualizarea exactă a fost închisă')
    def progress(self,*args,**kwargs):
        self.check();self.ctx.progress(*args,**kwargs)


class ExactFramePreview:
    def __init__(self,state):
        self.state=Path(state);self._lock=Lock();self._retired=Event();self._index=None

    def _drop(self):
        if self._index is not None:
            index=self._index;self._index=None;index.close()

    def retain_only(self,path,expected):
        """Called on the serial worker after ordinary preview/move."""
        with self._lock:
            index=self._index
            if index is not None and (self._retired.is_set() or path is None or index.source!=Path(path).absolute() or index.before!=expected):
                self._drop()

    def retire(self):
        """Never wait for an in-flight FFprobe/FFmpeg on Tk's main thread."""
        self._retired.set()
        if self._lock.acquire(blocking=False):
            try:self._drop()
            finally:self._lock.release()

    def render(self,path,expected,position,ctx,*,number=None,step=0):
        scope=_Scope(ctx,self._retired);path=Path(path).absolute()
        if type(step) is not int or step not in (-1,0,1):raise ValueError('Pas de cadru invalid')
        if number is not None and type(number) is not int:raise ValueError('Număr de cadru invalid')
        position=float(position)
        if not math.isfinite(position) or position<0:raise ValueError('Poziție invalidă')
        with self._lock:
            try:
                scope.check()
                if identity(path)!=expected:raise ValueError('Fișier schimbat; reîncarcă preview')
                if self._index is not None and (self._index.source!=path or self._index.before!=expected):self._drop()
                if self._index is None:
                    self._index=make_index(path,scope,self.state)
                    if self._index.before!=expected:
                        self._drop();raise ValueError('Fișier schimbat în timpul indexării')
                index=self._index
                if number is None:
                    n=min(index.count-1,index.frame_at(min(position,index.duration)))
                else:
                    if not 0<=number<index.count:raise ValueError('Cadru în afara clipului')
                    n=number
                n=max(0,min(index.count-1,n+step))
                data=preview_frame(index,n,scope)
                scope.check();index.check()
                return {'image':data,'image_format':'PPM','frame':n,'frame_count':index.count,
                        'position':index.seconds(n),'duration':index.duration,
                        'fps':index.count/index.duration if index.duration else 0.,
                        'identity':index.before,'zoom':1.}
            finally:
                if self._retired.is_set():self._drop()
