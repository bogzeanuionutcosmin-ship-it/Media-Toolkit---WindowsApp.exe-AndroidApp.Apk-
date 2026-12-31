"""Versioned stream metadata and conservative tie breaking."""
import json,math
from fractions import Fraction
from .engine import run_tool

VERSION=2

def number(value):
    try:
        n=float(Fraction(str(value)))
        return n if math.isfinite(n) and n>=0 else None
    except (ValueError,TypeError,ZeroDivisionError):return None

def metadata(path,ctx):
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json','-i',path],ctx,timeout=60)
    data=json.loads(raw)
    video=next(s for s in data['streams'] if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic'))
    audio=[s for s in data['streams'] if s.get('codec_type')=='audio']
    return dict(video=video,audio=audio,duration=number(video.get('duration')) or number(data['format'].get('duration')),
                fps=number(video.get('avg_frame_rate')),nominal_fps=number(video.get('r_frame_rate')),
                bitrate=number(video.get('bit_rate')),size=data['format'].get('size'),version=VERSION)

def choose_equal(items,meta,fps_tolerance=.1):
    def compare(a,b):
        x,y=meta[id(a)],meta[id(b)]
        vx,vy=x['video'],y['video']
        same=(vx.get('codec_name')==vy.get('codec_name') and
              vx.get('width')==vy.get('width') and vx.get('height')==vy.get('height') and
              abs((x['fps'] or 0)-(y['fps'] or 0))<=fps_tolerance)
        if same and x['bitrate'] and y['bitrate'] and abs(x['bitrate']/y['bitrate']-1)>.05:
            return a if x['bitrate']>y['bitrate'] else b
        if abs((x['duration'] or 0)-(y['duration'] or 0))<=.5:return a
        return a if (x['duration'] or 0)>=(y['duration'] or 0) else b
    best=items[0]
    for item in items[1:]:best=compare(best,item)
    return best

