"""Scoped seek sessions; incompatible files keep the authoritative FFmpeg path."""
from .engine import ffmpeg
from .jobs import Cancelled

class FrameReader:
    def __init__(self,ctx,*,native=False):
        self.ctx=ctx;self.sessions={};self.native=native
    def read(self,entry,seconds,width,height):
        from time import monotonic
        started=monotonic()
        try:return self._read(entry,seconds,width,height)
        finally:self.ctx.frame_seconds=getattr(self.ctx,'frame_seconds',0)+monotonic()-started
    def _read(self,entry,seconds,width,height):
        key=str(entry.path)
        if key not in self.sessions:
            if not self.native:self.sessions[key]=None
            else:self._open(key,entry)
        session=self.sessions[key]
        if session:
            try:return session.frame(seconds,width,height)
            except Cancelled:raise
            except Exception:
                session.close();self.sessions[key]=None
        return ffmpeg(['-ss',str(seconds),'-i',entry.path,'-map','0:V:0','-frames:v','1',
            '-vf',f'scale={width}:{height}:flags=area,format=rgb24','-an','-threads','1','-f','rawvideo','-'],self.ctx,timeout=45)
    def _open(self,key,entry):
        try:
            from .decode_session import Session
            self.sessions[key]=Session(entry.path,self.ctx)
        except Cancelled:raise
        except Exception:self.sessions[key]=None
    def close(self):
        for session in self.sessions.values():
            if session:session.close()
        self.sessions.clear()
    def __enter__(self):return self
    def __exit__(self,*_):self.close()

