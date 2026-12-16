"""Serial CPU conversions with compatible stream-copy, staged verification and reports."""
from dataclasses import dataclass
import csv
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
from time import monotonic
from fractions import Fraction

from .catalog import Catalog
from .engine import ffmpeg, run_tool, MediaError
from .files import Journal, available, identity, publish_file
from .jobs import Cancelled

# Container/encoder allowlists, not a promise that every installed FFmpeg
# build provides every encoder. A missing encoder fails safely.
FORMATS={
 'mp4':(('libx264','libx265','mpeg4'),('aac','libmp3lame','alac'),('h264','hevc','mpeg4','av1'),('aac','mp3','alac','ac3')),
 'mkv':(('libx264','libx265','libvpx-vp9','mpeg4','ffv1'),('aac','libopus','flac','libmp3lame'),('h264','hevc','mpeg4','vp8','vp9','av1','ffv1','mpeg2video','mjpeg'),('aac','opus','flac','mp3','ac3','eac3','vorbis','pcm_s16le')),
 'mov':(('libx264','libx265','mpeg4'),('aac','pcm_s16le','alac'),('h264','hevc','mpeg4','prores','mjpeg'),('aac','pcm_s16le','alac','mp3')),
 'webm':(('libvpx-vp9',),('libopus','libvorbis'),('vp8','vp9','av1'),('opus','vorbis')),
 'avi':(('mpeg4','mjpeg'),('libmp3lame','pcm_s16le'),('mpeg4','mjpeg','mpeg2video'),('mp3','pcm_s16le','ac3')),
 'wmv':(('wmv2',),('wmav2',),('wmv1','wmv2','wmv3','vc1'),('wmav1','wmav2','wmapro')),
 'mpg':(('mpeg2video',),('mp2',),('mpeg1video','mpeg2video'),('mp2','ac3')),
 'ts':(('libx264','libx265','mpeg2video'),('aac','mp2','ac3'),('h264','hevc','mpeg2video'),('aac','mp2','ac3')),
 'flv':(('flv','libx264'),('libmp3lame','aac'),('flv1','h264'),('mp3','aac')),
}
VIDEO_ENCODER_CODEC={'libx264':'h264','libx265':'hevc','libvpx-vp9':'vp9','flv':'flv1'}
AUDIO_ENCODER_CODEC={'libmp3lame':'mp3','libopus':'opus','libvorbis':'vorbis'}
QUALITY=('Maximă','Echilibrată','Compactă')
LOSSLESS_AUDIO={'pcm_s16le','flac','alac'}
RESERVE=128*1024*1024


@dataclass(frozen=True)
class Options:
    height: int|None=None
    fps: float|None=None
    video: str='Auto'
    audio: str='Auto'
    quality: str='Maximă'
    target_mb: float|None=None
    upscale: bool=False
    copy_subtitles: bool=False


@dataclass(frozen=True)
class Conversion:
    source: Path
    output: Path|None
    original: Path|None
    status: str
    mode: str=''
    size: int=0
    detail: str=''


class PartialConversion(MediaError):
    def __init__(self,result):
        self.result=result
        super().__init__(result.detail)


def finite(value):
    try:
        n=float(value)
        return n if math.isfinite(n) and n>0 else None
    except (ValueError,TypeError):return None


def inspect(path,ctx):
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe',
       '-show_entries','stream=index,codec_type,codec_name,width,height,avg_frame_rate,duration,sample_rate,channels:stream_disposition=attached_pic:stream_side_data=rotation:format=duration,format_name',
       '-of','json','-i',str(Path(path).absolute())],ctx,timeout=30)
    info=json.loads(raw);streams=info.get('streams',[])
    videos=[s for s in streams if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic')]
    if not videos:raise MediaError('Niciun flux video real')
    video=videos[0];audios=[s for s in streams if s.get('codec_type')=='audio']
    width=video.get('width');height=video.get('height')
    if not width or not height:raise MediaError('Rezoluție necunoscută')
    # FFmpeg decodes rotation metadata automatically on encode.
    rotation=next((x.get('rotation',0) for x in video.get('side_data_list',[]) if 'rotation' in x),0)
    if abs(int(rotation or 0))%180==90:display_w,display_h=height,width
    else:display_w,display_h=width,height
    try:fps=finite(float(Fraction(video.get('avg_frame_rate','0/0'))))
    except (ValueError,ZeroDivisionError,TypeError):fps=None
    duration=finite(info.get('format',{}).get('duration')) or finite(video.get('duration'))
    return {'video':video,'audio':audios,'duration':duration,'fps':fps,'width':width,'height':height,
            'display_w':display_w,'display_h':display_h,'format':info.get('format',{}).get('format_name',''),
            'subtitles':[s for s in streams if s.get('codec_type')=='subtitle'],
            'omitted':[s.get('codec_type','?') for s in streams if s is not video and s.get('codec_type')!='audio']}


def validate_options(ext,options):
    if ext not in FORMATS:raise ValueError('Format țintă neconfigurat')
    vc,ac,_,_=FORMATS[ext]
    if options.video not in ('Auto','Copy',*vc) or options.audio not in ('Auto','Copy','Fără audio',*ac):
        raise ValueError('Codec incompatibil cu formatul țintă')
    if options.quality not in QUALITY:raise ValueError('Calitate necunoscută')
    if options.height is not None and (not isinstance(options.height,int) or not 2<=options.height<=8640):
        raise ValueError('Înălțimea trebuie să fie între 2 și 8640 pixeli')
    if options.fps is not None and (not finite(options.fps) or float(options.fps)>240):
        raise ValueError('FPS invalid (0–240)')
    if options.target_mb is not None and (not finite(options.target_mb) or float(options.target_mb)>1_000_000):
        raise ValueError('Dimensiune țintă invalidă')
    if options.target_mb is not None and options.video in ('Copy','ffv1'):
        raise ValueError('Dimensiunea țintă necesită recodare video cu bitrate')


def build_args(info,ext,ctx,options,force_encode=False):
    validate_options(ext,options)
    vc,ac,copy_v,copy_a=FORMATS[ext];src=info['video'];audios=info['audio']
    quality=QUALITY.index(options.quality)
    requested=options.height
    height=(requested if options.upscale else min(requested,info['display_h'])) if requested else None
    if height is not None:height=max(2,height//2*2)
    filters=[]
    if height and height!=info['display_h']:filters.append(f'scale=-2:{height}')
    needs_video=bool(filters or options.fps is not None or options.target_mb is not None or quality!=0)
    video_copy=options.video=='Copy' or (options.video=='Auto' and not force_encode and not needs_video and src['codec_name'] in copy_v)
    if video_copy and (needs_video or src['codec_name'] not in copy_v):
        raise ValueError('Copierea video nu este posibilă cu aceste setări')
    v='copy' if video_copy else (vc[0] if options.video=='Auto' else options.video)
    audio_copy=bool(audios) and (options.audio=='Copy' or (options.audio=='Auto' and not force_encode and options.target_mb is None and all(a['codec_name'] in copy_a for a in audios)))
    if audio_copy and (any(a['codec_name'] not in copy_a for a in audios) or options.target_mb is not None):
        raise ValueError('Copierea audio este incompatibilă cu formatul sau dimensiunea țintă')
    audio='none' if not audios or options.audio=='Fără audio' else 'copy' if audio_copy else ac[0] if options.audio=='Auto' else options.audio
    if options.target_mb and audio in LOSSLESS_AUDIO:raise ValueError('Ținta de dimensiune necesită codec audio cu bitrate')
    args=['-map',f"0:{src['index']}"]
    if audio!='none':
        for stream in audios:args+=['-map',f"0:{stream['index']}"]
    else:args+=['-an']
    if options.copy_subtitles and info.get('subtitles'):
        safe={'mkv':{'subrip','ass','ssa','webvtt','dvd_subtitle','hdmv_pgs_subtitle'},
              'mp4':{'mov_text'},'mov':{'mov_text'},'webm':{'webvtt'}}
        for track in info['subtitles']:
            if track.get('codec_name') not in safe.get(ext,set()):
                raise ValueError(f'Subtitrare incompatibilă cu {ext}. Original păstrat.')
            args+=['-map',f"0:{track['index']}"]
        args+=['-c:s','copy']
    args+=['-c:v',v]
    if not video_copy:
        if not filters and (info['display_w']%2 or info['display_h']%2):
            filters.append('scale=trunc(iw/2)*2:trunc(ih/2)*2')
        if filters:args+=['-vf',','.join(filters)]
        if options.fps is not None:args+=['-r',str(float(options.fps))]
        args+=['-threads',str(ctx.profile.threads)]
        if v=='libx264':args+=['-preset','veryfast','-pix_fmt','yuv420p']
        elif v=='libx265':args+=['-preset','ultrafast','-pix_fmt','yuv420p','-x265-params',f'pools={ctx.profile.threads}:frame-threads=1']
        elif v=='libvpx-vp9':args+=['-deadline','good','-cpu-used','4','-row-mt','1']
        if options.target_mb is None:
            if v in ('libx264','libx265'):args+=['-crf',str((18,23,28)[quality])]
            elif v=='libvpx-vp9':args+=['-crf',str((20,30,38)[quality]),'-b:v','0']
            elif v!='ffv1':args+=['-q:v',str((2,5,9)[quality])]
    audio_kbps=(160,128,96)[quality]
    if audio!='none':
        args+=['-c:a',audio]
        if audio!='copy' and audio not in LOSSLESS_AUDIO:args+=['-b:a',f'{audio_kbps}k']
    if options.target_mb is not None:
        duration=info['duration']
        if not duration:raise ValueError('Durată necunoscută: nu se poate calcula bitrate')
        kbps=int(float(options.target_mb)*1024*1024*8*.94/duration/1000)-audio_kbps*(len(audios) if audio!='none' else 0)
        if not 64<=kbps<=200000:raise ValueError('Dimensiune țintă imposibilă pentru durata și fluxurile audio')
        args+=['-b:v',f'{kbps}k']
    if ext in ('mp4','mov'):args+=['-movflags','+faststart']
    mode=f"video {'copy' if video_copy else v}; audio {audio}"
    return args,mode,('copy'==v,'copy'==audio),height,audio


def verify_output(path,source,ext,ctx,options,plan):
    result=inspect(path,ctx)
    args,_,copies,height,audio=plan
    duration=source['duration'];actual=result['duration']
    if not duration or not actual:raise MediaError('Durată neconfirmată: original păstrat')
    tolerance=max(.35,min(2.,duration*.01),2/(result['fps'] or 25))
    if abs(actual-duration)>tolerance:raise MediaError(f'Durata rezultatului diferă: {actual:.3f}s față de {duration:.3f}s')
    expected_audio=0 if audio=='none' else len(source['audio'])
    if len(result['audio'])!=expected_audio:raise MediaError('Numărul fluxurilor audio diferă')
    if options.copy_subtitles:
        expected=[s['codec_name'] for s in source['subtitles']]
        if [s.get('codec_name') for s in result['subtitles']]!=expected:
            raise MediaError('Subtitrări diferite după conversie')
    if copies[0]:
        if result['video']['codec_name']!=source['video']['codec_name']:raise MediaError('Codec video copiat diferit')
        if (result['width'],result['height'])!=(source['width'],source['height']):raise MediaError('Rezoluție video copiată diferită')
    else:
        codec=args[args.index('-c:v')+1]
        if result['video']['codec_name']!=VIDEO_ENCODER_CODEC.get(codec,codec):raise MediaError('Codec video rezultat diferit')
        if height and abs(result['display_h']-height)>2:raise MediaError('Rezoluție rezultat diferită de țintă')
    if copies[1]:
        if [a['codec_name'] for a in result['audio']]!=[a['codec_name'] for a in source['audio']]:
            raise MediaError('Codec audio copiat diferit')
    elif audio!='none' and any(a['codec_name']!=AUDIO_ENCODER_CODEC.get(audio,audio) for a in result['audio']):
        raise MediaError('Codec audio rezultat diferit')
    if options.fps is not None and (not result['fps'] or abs(result['fps']-float(options.fps))>.1):
        raise MediaError('FPS rezultat diferit de țintă')
    # Full streamed decode, not merely a header probe. No frame list in RAM.
    ctx.progress(0,None,'Verificare integrală rezultat: '+Path(path).name,force=True)
    from .media_health import strict_decode
    strict_decode(path,ctx)
    return result


def direct_directory(path):
    path=Path(path).absolute()
    for parent in (path,*path.parents):
        if parent.is_symlink() or (hasattr(os.path,'isjunction') and os.path.isjunction(parent)):
            raise ValueError('Destinație redirecționată')
    path.mkdir(parents=True,exist_ok=True)
    return path


def disk_guard(destination):
    last=-1.
    def guard():
        nonlocal last
        now=monotonic()
        if now-last>=.5:
            last=now
            if shutil.disk_usage(destination).free<RESERVE:raise MediaError('Spațiu insuficient: rezervă 128 MiB')
    guard()
    return guard


def encode_stage(src,stage,info,plan,ctx,space_guard):
    # FFmpeg writes periodic small progress records to disk. Read only the
    # tail, not an accumulating list of events; the UI receives snapshots.
    progress=stage.parent/'progress.txt'
    progress.unlink(missing_ok=True)
    last=-1.
    duration=info['duration']
    ctx.progress(0,1000,'Conversie: '+src.name,force=True)
    def guard():
        nonlocal last
        space_guard()
        now=monotonic()
        if now-last<.5:return
        last=now
        try:
            with progress.open('rb') as f:
                f.seek(0,2);f.seek(max(0,f.tell()-4096))
                lines=f.read(4096).splitlines()
            for line in reversed(lines):
                if line.startswith(b'out_time_us='):
                    try:done=max(0,min(1000,int(int(line.split(b'=',1)[1])/1_000_000/duration*1000)))
                    except (ValueError,OverflowError):continue
                    ctx.progress(done,1000,'Conversie: '+src.name)
                    break
        except OSError:pass # not yet created or temporarily locked
    ffmpeg(['-xerror','-nostats','-stats_period','1','-progress',progress,'-i',src,*plan[0],stage],ctx,guard=guard)


def convert_item(src,destination,ext,ctx,state,options,root=None,expected=None,*,checkpoint=None):
    src=Path(src).absolute();destination=Path(destination).absolute();state=Path(state);ext=ext.lower()
    validate_options(ext,options);before=identity(src)
    if expected is not None and (before if len(expected)==4 else before[2:])!=list(expected):raise ValueError('Fișier schimbat după inventar')
    try:
        if not before[2]:raise MediaError('Fișier gol')
        info=inspect(src,ctx)
    except MediaError:
        from .media_health import structural_damage
        damage=structural_damage(src,before)
        if not damage:raise
        kind='corrupt-confirmed' if before[2] else 'corrupt-empty'
        target=src
        if src.parent.name.casefold()!='corupte':
            with Journal(state/'journal.sqlite3') as journal:
                target=available(Path(root or src.parent)/'Corupte'/src.name)
                if checkpoint:
                    floor=journal.db.execute('SELECT COALESCE(MAX(id),0) FROM operations').fetchone()[0]
                    checkpoint('quarantining',original=str(target),floor=floor)
                journal.move(src,target,ctx,kind=kind,expected=before)
        return Conversion(src,None,target,kind,detail=f'{damage} · {target}')
    if not info['duration']:raise MediaError('Durată sursă necunoscută; original păstrat')
    destination=direct_directory(destination);guard=disk_guard(destination)
    out=available(destination/(src.stem+'_Converted.'+ext))
    used=''
    with tempfile.TemporaryDirectory(prefix='.mt-convert-',dir=destination) as tmp:
        stage=Path(tmp)/out.name
        plan=build_args(info,ext,ctx,options)
        try:
            encode_stage(src,stage,info,plan,ctx,guard)
            if not stage.is_file() or stage.stat().st_size==0:raise MediaError('Rezultat gol')
            verify_output(stage,info,ext,ctx,options,plan)
        except MediaError:
            # Auto remux can be rejected by an actual container/stream, or
            # produce an invalid timeline. Retry only automatic copied streams.
            if not ((plan[2][0] and options.video=='Auto') or (plan[2][1] and options.audio=='Auto')):raise
            stage.unlink(missing_ok=True)
            ctx.check();guard()
            plan=build_args(info,ext,ctx,options,force_encode=True)
            encode_stage(src,stage,info,plan,ctx,guard)
            if not stage.is_file() or stage.stat().st_size==0:raise MediaError('Rezultat gol după recodare')
            verify_output(stage,info,ext,ctx,options,plan)
            used='Fallback recodare; '
        if identity(src)!=before:raise MediaError('Sursa s-a schimbat; rezultatul nu a fost publicat')
        ctx.check()
        verified_ident=identity(stage)
        if checkpoint:checkpoint('prepared',output=str(out),output_ident=json.dumps(verified_ident),mode=plan[1],size=stage.stat().st_size)
        ctx.check();publish_file(stage,out)
    if identity(out)!=verified_ident:raise MediaError('Rezultat schimbat după publicare; original păstrat')
    actual=out.stat().st_size;original=src
    detail=used+f'{actual/1024/1024:.2f} MiB'
    omitted=[kind for kind in info['omitted'] if not (options.copy_subtitles and kind=='subtitle')]
    if options.copy_subtitles:detail+=f"; subtitrări copiate: {len(info['subtitles'])}"
    if omitted:
        detail+='; fluxuri auxiliare omise (păstrate în original): '+', '.join(omitted)
    if options.target_mb is not None:detail+=f'; țintă aproximativă {float(options.target_mb):.2f} MiB'
    desired=destination/src.name
    if desired!=src:
        try:
            with Journal(state/'journal.sqlite3') as journal:
                if identity(out)!=verified_ident:raise MediaError('Rezultat schimbat înainte de mutarea originalului')
                original=available(desired)
                if checkpoint:
                    floor=journal.db.execute('SELECT COALESCE(MAX(id),0) FROM operations').fetchone()[0]
                    checkpoint('moving',original=str(original),floor=floor)
                journal.move(src,original,ctx,kind='converter-original',expected=before)
        except Cancelled:raise
        except (OSError,ValueError,RuntimeError) as e:
            result=Conversion(src,out,None,'output-only',plan[1],actual,detail+f'; rezultat verificat, mutare original neconfirmată: {e}')
            raise PartialConversion(result) from e
    return Conversion(src,out,original,'converted',plan[1],actual,detail)


def convert_one(src,destination,ext,ctx,state,scale=None,fps=None,*,options=None):
    result=convert_item(src,destination,ext,ctx,state,options or Options(scale,fps))
    if result.output is None:raise MediaError(result.detail)
    return result.output


def convert(source,destination,ext,ctx,state,scale=None,fps=None,*,options=None):
    source=Path(source).absolute();destination=Path(destination).absolute();state=Path(state)
    opts=options or Options(scale,fps);ext=ext.lower();validate_options(ext,opts);state.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='conversion-',suffix='.csv',dir=state)
    counts={'converted':0,'corrupt-confirmed':0,'corrupt-empty':0,'output-only':0,'failed':0}
    last=None
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['sursă','rezultat','original','stare','mod','octeți rezultat','detalii'])
        def process(path,root,expected=None):
            nonlocal last
            ctx.check()
            try:last=convert_item(path,destination,ext,ctx,state,opts,root,expected)
            except PartialConversion as e:last=e.result
            except Cancelled:
                writer.writerow([path,'','','anulat','','','Verifică destinația și jurnalul; un rezultat publicat poate exista']);stream.flush()
                raise
            except (OSError,ValueError,RuntimeError,MediaError) as e:
                last=Conversion(Path(path),None,None,'failed',detail=str(e)[:1000])
            counts[last.status]+=1
            writer.writerow([last.source,last.output or '',last.original or '',last.status,last.mode,last.size,last.detail])
            stream.flush()
        if source.is_file():process(source,source.parent)
        else:
            with Catalog(state) as index:
                total=index.scan(source,ctx,False,'video')
                for i,row in enumerate(index.rows('video'),1):
                    process(row[1],source,row[2:4])
                    ctx.progress(i,total,f"Convertite: {counts['converted']}; erori: {counts['failed']}; corupte: {counts['corrupt-confirmed']}; goale: {counts['corrupt-empty']}")
    summary=(f"Convertite: {counts['converted']}; rezultate fără mutare confirmată: {counts['output-only']}; "
             f"corupte: {counts['corrupt-confirmed']}; goale: {counts['corrupt-empty']}; erori: {counts['failed']}. Raport: {name}")
    if last and sum(counts.values())==1:summary+=f" · {last.output or ''} · {last.mode} · {last.detail}"
    return summary
