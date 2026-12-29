"""CPU-first composable enhancement with bounded comparative preview."""
from dataclasses import dataclass
from pathlib import Path
import math
import re
import tempfile
from time import monotonic

from .converter import direct_directory,disk_guard,inspect
from .engine import ffmpeg,run_tool,MediaError
from .files import available,identity,publish_file
from .media_health import verified_video,strict_decode

FILTERS={'Reducere zgomot':'hqdn3d=4:3:6:4.5','Claritate':'unsharp=5:5:0.8:5:5:0','Contrast și lumină':'eq=contrast=1.08:brightness=0.02:saturation=1.03'}


@dataclass(frozen=True)
class EnhanceOptions:
    denoise:int=0
    deblock:int=0
    sharpen:int=0
    brightness:float=0.
    contrast:float=1.
    saturation:float=1.
    gamma:float=1.
    stabilize:bool=False
    height:int|None=None
    fps:float|None=None
    motion:bool=False


@dataclass(frozen=True)
class Enhanced:
    output:Path
    duration:float
    elapsed:float
    estimate:float|None
    comparison:Path|None=None
    before:bytes|None=None
    after:bytes|None=None
    comparison_identity:tuple|None=None


def build_filters(options,meta,ctx):
    o=options
    if any(type(n) is not int or n not in (0,1,2,3) for n in (o.denoise,o.deblock,o.sharpen)):
        raise ValueError('Nivel filtru 0–3')
    for value,lower,upper,name in ((o.brightness,-.3,.3,'Luminozitate'),(o.contrast,.5,1.8,'Contrast'),(o.saturation,0,2,'Saturație'),(o.gamma,.5,2,'Gamma')):
        if not math.isfinite(value) or not lower<=value<=upper:raise ValueError(f'{name}: limita {lower}–{upper}')
    h=o.height;fps=o.fps
    if h is not None and (type(h) is not int or h<2 or h>2160 or h<meta['display_h']):raise ValueError('Upscale explicit: înălțime originală–2160 px')
    if fps is not None and (not math.isfinite(fps) or not 1<=fps<=60 or (meta['fps'] and fps<meta['fps']-.01)):raise ValueError('FPS țintă: original–60')
    if o.motion and (fps is None or h and h>720 or meta['display_h']>720 or ctx.profile.name=='Economic'):
        raise ValueError('Interpolare mișcare: FPS explicit, max 720p, profil Echilibrat/Maxim')
    chain=[]
    if o.stabilize:chain.append('deshake=rx=16:ry=16:edge=mirror:search=less')
    if o.denoise:chain.append(('hqdn3d=2:1.5:3:2.25','hqdn3d=4:3:6:4.5','hqdn3d=6:4.5:9:6.75')[o.denoise-1])
    if o.deblock:chain.append(('deblock=filter=weak:block=8','deblock=filter=strong:block=8','deblock=filter=strong:block=8, deblock=filter=weak:block=16')[o.deblock-1].replace(' ',''))
    if o.sharpen:chain.append(f'unsharp=5:5:{(.4,.8,1.2)[o.sharpen-1]}:5:5:0')
    if (o.brightness,o.contrast,o.saturation,o.gamma)!=(0.,1.,1.,1.):
        chain.append(f'eq=brightness={o.brightness}:contrast={o.contrast}:saturation={o.saturation}:gamma={o.gamma}')
    if h is not None:
        h=h//2*2;chain.append(f'scale=-2:{h}:flags=lanczos')
    elif meta['display_w']%2 or meta['display_h']%2:chain.append('scale=trunc(iw/2)*2:trunc(ih/2)*2')
    if fps is not None:
        chain.append(f'minterpolate=fps={fps}:mi_mode=mci:mc_mode=obmc:me_mode=bidir:vsbmc=0' if o.motion else f'fps={fps}')
    if not chain:raise ValueError('Alege cel puțin o îmbunătățire')
    return chain


def capabilities(ctx):
    raw=run_tool('ffmpeg',['-hide_banner','-filters'],ctx,timeout=10)
    names=set()
    for line in raw.decode('utf-8','replace').splitlines():
        # FFmpeg releases vary in the number of flag columns. Identify a
        # filter by its name and typed input/output signature, not flag width.
        match=re.match(r"^\s*(?:[A-Z.]+\s+)*([a-zA-Z0-9_]+)\s+[AVN|]+\s*->\s*[AVN|]+(?:\s|$)",line)
        if match:names.add(match.group(1))
    return names


def _still(path,seconds,ctx):
    data=ffmpeg(['-ss',f'{seconds:.6f}','-i',path,'-map','0:V:0','-frames:v','1','-vf',
        'scale=300:180:force_original_aspect_ratio=decrease,pad=300:180:(ow-iw)/2:(oh-ih)/2',
        '-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-'],ctx,timeout=60)
    if len(data)!=300*180*3:raise MediaError('Cadru preview indisponibil')
    return b'P6\n300 180\n255\n'+data


def enhance_video(source,destination,options,ctx,*,preview=False,start=0.,state=None):
    source=Path(source).absolute();before=identity(source)
    try:meta=inspect(source,ctx)
    except MediaError:
        if not preview:
            from .media_health import route_damaged
            moved=route_damaged(source,before,state,ctx)
            if moved:raise MediaError(f'Original în {moved}')
        raise
    if not meta['duration']:raise MediaError('Durată sursă necunoscută')
    start=float(start)
    if not math.isfinite(start) or start<0 or start>=meta['duration']:raise ValueError('Poziție preview invalidă')
    if not preview and start!=0:raise ValueError('Clip complet pornește de la zero')
    chain=build_filters(options,meta,ctx);names=capabilities(ctx)
    missing={f.split('=',1)[0] for f in chain}-names
    if missing:raise MediaError('Filtre indisponibile în FFmpeg: '+', '.join(sorted(missing)))
    duration=min(5.,meta['duration']-start) if preview else meta['duration']
    destination=direct_directory(destination);guard=disk_guard(destination)
    result=available(destination/(source.stem+('_Preview' if preview else '_Enhanced')+'.mp4'))
    comparison=None;before_img=after_img=None
    original_count=strict_decode(source,ctx) if not preview and options.fps is None else None
    started=monotonic()
    with tempfile.TemporaryDirectory(prefix='.mt-enhance-',dir=destination) as temp:
        folder=Path(temp);stage=folder/'result.mp4'
        # Input -ss before -i is handled separately from converter's encode helper.
        # Trim source before heavy filters on preview, never decode a full clip.
        args=['-xerror','-nostats','-stats_period','1','-progress',folder/'progress.txt',
              *(['-ss',f'{start:.6f}'] if start else []),*(['-t',f'{duration:.6f}'] if preview else []),
              '-i',source,'-map',f"0:{meta['video']['index']}",'-map','0:a?','-vf',','.join(chain),
              '-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',
              '-c:a','aac','-b:a','160k','-threads',str(ctx.profile.threads),'-movflags','+faststart',
              '-fps_mode','passthrough',
              *(['-enc_time_base','1/1000000'] if options.fps is None else []),stage]
        # An explicit frame-rate conversion uses its filter cadence; preserve
        # input VFR timestamps otherwise using fine output timebase.
        ctx.progress(0,None,'Îmbunătățire video CPU',force=True)
        last=-1.
        def progress_guard():
            nonlocal last
            guard();now=monotonic()
            if now-last<.5:return
            last=now
            try:
                with (folder/'progress.txt').open('rb') as f:
                    f.seek(0,2);f.seek(max(0,f.tell()-4096));tail=f.read(4096)
                times=re.findall(rb'(?:^|\n)out_time_us=(\d+)',tail)
                if times:
                    ctx.file_percent=min(99,int(int(times[-1])/duration/10000))
                    ctx.progress(min(1000,int(int(times[-1])/duration/1000)),1000,'Îmbunătățire video CPU')
            except OSError:pass
        ffmpeg(args,ctx,guard=progress_guard)
        elapsed=monotonic()-started
        outmeta=verified_video(stage,ctx)
        tolerance=max(.35,min(2.,duration*.01),3/(options.fps or meta['fps'] or 25))
        if abs(outmeta['duration']-duration)>tolerance:raise MediaError('Durata rezultatului diferă')
        if original_count is not None and outmeta['decoded_frames']!=original_count:raise MediaError('Numărul cadrelor s-a schimbat fără conversie FPS')
        if len(outmeta['audio'])!=len(meta['audio']):raise MediaError('Numărul pistelor audio diferă')
        if options.height is not None and abs(outmeta['display_h']-options.height//2*2)>1:raise MediaError('Rezoluție rezultat diferită')
        if options.fps is not None and (not outmeta['fps'] or abs(outmeta['fps']-options.fps)>.15):raise MediaError('FPS rezultat diferit')
        if preview:
            # Synchronized, bounded side-by-side clip for motion comparison.
            compare=folder/'comparison.mp4'
            length=min(duration,outmeta['duration'])
            filt='fps=10,scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2,setsar=1'
            ffmpeg(['-ss',f'{start:.6f}','-t',f'{length:.6f}','-i',source,'-i',stage,
                '-filter_complex',f'[0:V:0]{filt}[before];[1:v:0]{filt}[after];[before][after]hstack=inputs=2:shortest=1[v]',
                '-map','[v]','-an','-t',f'{length:.6f}','-c:v','libx264','-preset','veryfast','-crf','20','-threads','1',compare],ctx,guard=guard)
            verified_video(compare,ctx)
            comparison_identity=tuple(identity(compare))
            midpoint=max(0.,min(length*.5,length-.1))
            before_img=_still(source,start+midpoint,ctx);after_img=_still(stage,midpoint,ctx)
            comparison=available(destination/(source.stem+'_Before_After.mp4'))
        if identity(source)!=before:raise MediaError('Original schimbat; rezultate nepublicate')
        ctx.check();publish_file(stage,result)
        if comparison is not None:publish_file(compare,comparison)
    return Enhanced(result,outmeta['duration'],elapsed,elapsed/duration*meta['duration'] if preview else None,comparison,before_img,after_img,comparison_identity if preview else None)


def enhance(src,destination,filter_name,ctx,preview=False):
    mapping={'Reducere zgomot':EnhanceOptions(denoise=2),'Claritate':EnhanceOptions(sharpen=2),
             'Contrast și lumină':EnhanceOptions(brightness=.02,contrast=1.08,saturation=1.03)}
    if filter_name not in mapping:raise ValueError('Filtru necunoscut')
    return str(enhance_video(src,destination,mapping[filter_name],ctx,preview=preview).output)
