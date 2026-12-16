"""Bounded short-clip batch decoder.

The production caller additionally requires conservative stream metadata;
unsupported or failed batches use independent seeking. The wider eligible()
predicate is also used by the generated-media comparison tool.
"""
import math
from pathlib import Path

from .engine import ffmpeg, MediaError
from .visual_transforms import RGB_BYTES

MAX_ANCHORS=8
MAX_DURATION=8.
MAX_PIXELS=640*480
MAX_FPS=60.


def eligible(meta,times):
    try:
        duration=float(meta['duration']);width=int(meta['width']);height=int(meta['height'])
        fps=float(meta['fps'])
        return (all(math.isfinite(x) for x in (duration,fps))
                and 0<duration<=MAX_DURATION and 0<fps<=MAX_FPS
                and 0<width<=640 and 0<height<=640 and width*height<=MAX_PIXELS
                and meta.get('codec')=='h264'
                and meta.get('format') in ('mov,mp4,m4a,3gp,3g2,mj2','matroska,webm')
                and 2<=len(times)<=MAX_ANCHORS
                and all(math.isfinite(t) and 0<=t<duration for t in times)
                and all(a<b for a,b in zip(times,times[1:])))
    except (TypeError,ValueError,KeyError,OverflowError):
        return False


def batch_frames(path,meta,times,ctx):
    """Return one RGB frame per requested anchor, or reject the entire batch.

    Metadata bounds are not proof against arbitrary malformed media.
    Production callers must also enforce batch_safe from probe().
    """
    if not eligible(meta,times):raise ValueError('Batch sampling bounds exceeded')
    ctx.check()
    n=len(times)
    graph=['[0:v:0]split='+str(n)+''.join(f'[s{i}]' for i in range(n))]
    for i,t in enumerate(times):
        graph.append(f'[s{i}]trim=start={t:.5f},trim=end_frame=1,setpts=PTS-STARTPTS,'
                     f'scale=27:27:flags=area,format=rgb24[v{i}]')
    graph.append(''.join(f'[v{i}]' for i in range(n))+f'concat=n={n}:v=1:a=0[out]')
    raw=ffmpeg(['-xerror','-i',Path(path).absolute(),'-filter_complex_threads','1',
                '-filter_complex',';'.join(graph),'-map','[out]',
                '-fps_mode','passthrough','-frames:v',str(n),'-f','rawvideo',
                '-pix_fmt','rgb24','-threads','1','-'],ctx,timeout=25)
    ctx.check()
    if len(raw)!=n*RGB_BYTES:
        raise MediaError('Batch incomplet: niciun cadru nu este reutilizat')
    return [raw[i:i+RGB_BYTES] for i in range(0,len(raw),RGB_BYTES)]
