"""Lossless Shell repair. Only a verified candidate can replace an original."""
import json
import os
from pathlib import Path
import tempfile
import uuid
from .engine import ffmpeg,run_tool,MediaError
from .files import identity,direct_directory_identity
from .converter import disk_guard
from .media_health import diagnose,verified_video

MUX={'.mp4':'mp4','.m4v':'mp4','.mov':'mov','.qt':'mov','.3gp':'3gp','.3gpp':'3gp',
     '.mkv':'matroska','.webm':'webm','.avi':'avi','.flv':'flv','.wmv':'asf','.asf':'asf',
     '.f4v':'f4v','.ogv':'ogg','.ts':'mpegts','.mts':'mpegts','.m2ts':'mpegts',
     '.mpg':'mpeg','.mpeg':'mpeg','.mpe':'mpeg','.m1v':'mpeg1video','.mxf':'mxf',
     '.rm':'rm','.rmvb':'rm','.vob':'vob'}


def layout(path,ctx,cover=False):
    data=json.loads(run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe',
        '-show_data_hash','sha256','-show_entries',
        'stream=codec_type,codec_name,width,height,pix_fmt,color_range,color_space,color_transfer,color_primaries,sample_rate,channels,channel_layout,extradata_hash:stream_disposition=attached_pic,default,forced:stream_side_data=rotation:stream_tags=language,title:chapter=start_time,end_time:chapter_tags=title',
        '-of','json','-i',path],ctx,timeout=40))
    streams=data['streams']
    if cover:
        pics=[s for s in streams if s.get('disposition',{}).get('attached_pic')]
        if len(pics)!=1 or pics[0].get('codec_name')!='mjpeg':raise MediaError('Copertă absentă')
        streams.remove(pics[0])
    if sum(s.get('codec_type')=='video' for s in streams)!=1 or any(
            s.get('codec_type') not in ('video','audio','subtitle') or
            s.get('disposition',{}).get('attached_pic') for s in streams):
        raise MediaError('Structură complexă, original păstrat')
    return data


def fingerprints(path,ctx):
    result=ffmpeg(['-xerror','-i',path,'-map','0:V','-map','0:a?','-map','0:s?',
                   '-c','copy','-f','streamhash','-hash','sha256','pipe:1'],ctx)
    if not result.strip():raise MediaError('Amprente indisponibile')
    return result


def same_streams(source,target,ctx):
    if fingerprints(source,ctx)==fingerprints(target,ctx):return True
    # Container changes can normalize compressed packet framing. Compare all
    # decoded visual/audio samples without frame duplication or audio loss.
    # This slower path is used only when the compressed stream hashes differ.
    def decoded(path):
        result=ffmpeg(['-xerror','-i',path,'-map','0:V','-map','0:a?','-map','0:s?',
            '-c:v','rawvideo','-fps_mode','passthrough','-c:a','pcm_f64le','-c:s','copy',
            '-f','streamhash','-hash','sha256','pipe:1'],ctx)
        if not result.strip():raise MediaError('Amprente decodate indisponibile')
        return result
    return decoded(source)==decoded(target)


def make_candidate(source,target,ctx,cover):
    mux=MUX[source.suffix.lower()]
    args=['-xerror','-i',source]
    guard=disk_guard(target.parent)
    if cover:
        # A temporary one-frame video keeps artwork inside a container throughout.
        still=target.parent/'frame.mov'
        ffmpeg(['-xerror','-i',source,'-map','0:V:0','-frames:v','1','-an',
                '-vf','thumbnail=12,scale=512:512:force_original_aspect_ratio=decrease',
                '-c:v','mjpeg','-q:v','2','-threads','1',still],ctx,guard=guard,timeout=45)
        args+=['-i',still]
    args+=['-map','0']
    if cover:args+=['-map','1:v:0','-disposition:v:1','attached_pic']
    args+=['-map_metadata','0','-map_chapters','0','-c','copy']
    if mux in ('mov','mp4'):args+=['-movflags','+faststart']
    if source.suffix.lower() in ('.mts','.m2ts'):args+=['-mpegts_m2ts_mode','1']
    ffmpeg([*args,'-f',mux,target],ctx,guard=guard)


def publish(source,target,before,verified,ctx,session):
    backup=source.with_name('.mt-original-'+uuid.uuid4().hex+'.bak')
    ctx.check()
    os.link(source,backup)
    try:
        if identity(backup)!=before or identity(source)!=before or identity(target)!=verified:
            raise MediaError('Fișier schimbat înainte de înlocuire')
        os.replace(target,source)
    except BaseException:
        if identity(source)==before:backup.unlink()
        raise
    try:
        if os.name=='nt':
            import ctypes
            ctypes.windll.shell32.SHChangeNotify(0x2000,5,ctypes.c_wchar_p(str(source)),None)
        if session.probe(source,ctx,force=True).status!='available':
            raise MediaError('Miniatura finală nu a fost confirmată')
        ctx.check()
        if identity(source)!=verified or identity(backup)!=before:
            raise MediaError('Fișier schimbat în timpul verificării')
    except BaseException:
        try:
            if identity(source)!=verified:raise OSError('Conținut schimbat extern')
            os.replace(backup,source)
        except (OSError,ValueError) as exc:
            raise RuntimeError(f'Restaurare blocată. Originalul este în {backup}') from exc
        raise
    backup.unlink()


def repair(source,before,ctx,session):
    ext=source.suffix.lower()
    if ext not in MUX or source.stat().st_nlink!=1:raise MediaError('Format sau legături incompatibile')
    direct_directory_identity(source.parent)
    original=layout(source,ctx)
    with tempfile.TemporaryDirectory(prefix='.mt-thumbnail-',dir=source.parent) as tmp:
        for cover in ((False,True) if ext in ('.mp4','.m4v') else (False,)):
            target=Path(tmp)/('candidate'+str(int(cover))+ext)
            ctx.progress(80+5*int(cover),100,'copertă internă' if cover else 'reconstruiesc fără recodare',force=True)
            make_candidate(source,target,ctx,cover)
            verified=identity(target)
            if session.probe(target,ctx,force=True).status!='available':
                target.unlink()
                continue
            ctx.progress(90,100,'verific fluxurile originale și rezultatul',force=True)
            if layout(target,ctx,cover)!=original or not same_streams(source,target,ctx):
                raise MediaError('Structura sau conținutul fluxurilor diferă')
            check=diagnose(source,ctx)
            if check.status!='healthy':raise MediaError('Originalul nu trece decodarea integrală')
            meta=verified_video(target,ctx,check.meta,copied=True)
            if abs(meta['duration']-check.meta['duration'])>.05:raise MediaError('Durata diferă')
            ctx.progress(98,100,'confirm miniatura la calea originală',force=True)
            publish(source,target,before,verified,ctx,session)
            return 'Copertă încorporată' if cover else 'Container refăcut fără recodare'
    raise MediaError('Explorer nu confirmă miniatura candidatului')
