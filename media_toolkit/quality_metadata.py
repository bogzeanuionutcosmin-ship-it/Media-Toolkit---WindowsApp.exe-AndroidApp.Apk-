"""Versioned stream metadata and conservative tie breaking."""
import json,math
from fractions import Fraction
from .engine import run_tool,MediaError

VERSION=3

def number(value):
    try:
        n=float(Fraction(str(value)))
        return n if math.isfinite(n) and n>=0 else None
    except (ValueError,TypeError,ZeroDivisionError):return None

def metadata(path,ctx):
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json','-i',path],ctx,timeout=60)
    data=json.loads(raw)
    video=next((s for s in data.get('streams',[]) if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic')),None)
    if video is None:raise MediaError('Niciun flux vizual detectat')
    audio=[s for s in data.get('streams',[]) if s.get('codec_type')=='audio']
    fmt=data.get('format',{})
    bitrate=number(video.get('bit_rate'))
    result=dict(video=video,audio=audio,duration=number(video.get('duration')) or number(fmt.get('duration')),
                fps=number(video.get('avg_frame_rate')),nominal_fps=number(video.get('r_frame_rate')),
                bitrate=bitrate,size=fmt.get('size'),version=VERSION,
                bitrate_source='stream' if bitrate else 'unknown',format=fmt,
                integrity='not fully decoded')
    if not bitrate:
        # A bounded packet sample is an estimate, never a container-size rate.
        try:
            sample=json.loads(run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe',
                '-select_streams','v:0','-read_intervals','%+10','-show_packets',
                '-show_entries','packet=pts_time,dts_time,duration_time,size','-of','json','-i',path],ctx,timeout=30))
            packets=sample.get('packets',[])
            times=[(number(p.get('dts_time')) if number(p.get('dts_time')) is not None else number(p.get('pts_time')),
                    number(p.get('duration_time')) or 0,number(p.get('size'))) for p in packets]
            times=[p for p in times if p[0] is not None and p[2] is not None]
            if len(times)>1:
                span=max(t+d for t,d,_ in times)-min(t for t,_,_ in times)
                if span>0:
                    result['bitrate']=8*sum(s for _,_,s in times)/span
                    result['bitrate_source']='packet sample (estimate)'
        except (MediaError,ValueError,TypeError):pass
    return result

def choose_equal(items,meta,fps_tolerance=.1):
    def compare(a,b):
        x,y=meta[id(a)],meta[id(b)]
        vx,vy=x['video'],y['video']
        same=(vx.get('codec_name')==vy.get('codec_name') and
              vx.get('width')==vy.get('width') and vx.get('height')==vy.get('height') and
              abs((x['fps'] or 0)-(y['fps'] or 0))<=fps_tolerance)
        declared=all(m.get('bitrate_source','stream')=='stream' for m in (x,y))
        if same and declared and x['bitrate'] and y['bitrate'] and abs(x['bitrate']/y['bitrate']-1)>.05:
            return a if x['bitrate']>y['bitrate'] else b
        if abs((x['duration'] or 0)-(y['duration'] or 0))<=.5:return a
        return a if (x['duration'] or 0)>=(y['duration'] or 0) else b
    best=items[0]
    for item in items[1:]:best=compare(best,item)
    return best

