"""One decode, separate native FPS filters: never invent lower-rate frames."""
from pathlib import Path
import tempfile,math
from .engine import ffmpeg,MediaError
from .visual_transforms import sample
from .window_store import read_window,write_window

RATES={'Rapid':1,'Mediu':2,'Lent':4}

def full_profiles(path,duration,ctx,update,cache=None):
    streams={rate:tempfile.TemporaryFile() for rate in RATES.values()}
    parts=range(0,math.ceil(duration),60)
    try:
        with tempfile.TemporaryDirectory(prefix='mt-full-profiles-') as name:
            folder=Path(name)
            assert folder.resolve().parent==Path(tempfile.gettempdir()).resolve()
            for n,start in enumerate(parts):
                length=min(60,math.ceil(duration-start));ctx.check()
                update(10+int(84*n/len(parts)),f'{start}s / {duration:.0f}s · pregătesc toate vitezele')
                raw={r:read_window(cache,start,length,r) if cache and start<3600 else None for r in streams}
                missing=[r for r in streams if raw[r] is None]
                if missing:
                    outputs={r:folder/f'{start}-{r}.raw' for r in missing}
                    args=['-ss',str(start),'-i',path]
                    for r,p in outputs.items():
                        args+=['-map','0:V:0','-t',str(length),'-vf',f'fps={r},scale=27:27:flags=area,format=rgb24',
                               '-an','-sn','-dn','-threads','1','-f','rawvideo',p]
                    def guard():
                        for r,p in outputs.items():
                            if p.exists() and p.stat().st_size>2187*(length+1)*r:
                                raise MediaError('Fereastră multi-rate prea mare')
                    ffmpeg(args,ctx,timeout=240,guard=guard)
                    for r,p in outputs.items():raw[r]=p.read_bytes();p.unlink()
                fallback=None
                for r,chunk in raw.items():
                    if len(chunk)<2187:
                        if fallback is None:
                            fallback=ffmpeg(['-ss',str(start),'-i',path,'-map','0:V:0','-frames:v','1',
                                '-vf','scale=27:27:flags=area,format=rgb24','-an','-threads','1','-f','rawvideo','-'],ctx,timeout=60)
                        if len(fallback)!=2187:raise MediaError(f'Segment nedecodat la {start}s din {duration:.1f}s')
                        chunk=fallback
                    if cache and start<3600:write_window(cache,start,length,r,chunk)
                    for i in range(len(chunk)//2187):
                        ctx.check();frame=sample(0,chunk[i*2187:(i+1)*2187])
                        if frame:
                            _,h,m,spread,rgb=frame
                            colors=rgb[::81]+rgb[1::81]+rgb[2::81]
                            streams[r].write((start*r+i).to_bytes(8,'little')+h.to_bytes(16,'little')+bytes((m,spread))+colors)
        for stream in streams.values():stream.seek(0)
        return streams
    except BaseException:
        for stream in streams.values():stream.close()
        raise

