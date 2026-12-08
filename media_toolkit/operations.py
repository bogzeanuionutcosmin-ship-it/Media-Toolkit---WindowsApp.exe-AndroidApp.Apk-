"""Windows CPU-first media transformations, staged output and explicit limitations."""
from pathlib import Path
import shutil
import tempfile
from .catalog import Catalog
from .engine import ffmpeg, probe, MediaError
from .files import Journal, available, identity, publish_file

ENCODERS={
    'mp4':('libx264','aac','-crf','18'), 'mkv':('libx264','aac','-crf','18'),
    'mov':('libx264','aac','-crf','18'), 'webm':('libvpx-vp9','libopus','-crf','20'),
    'avi':('mpeg4','libmp3lame','-q:v','2'), 'wmv':('wmv2','wmav2','-q:v','2'),
    'mpg':('mpeg2video','mp2','-q:v','2'), 'ts':('libx264','aac','-crf','18'),
    'flv':('flv','libmp3lame','-q:v','2'),
}


def encoding(ext,ctx):
    v,a,flag,quality=ENCODERS[ext]
    result=['-c:v',v,'-c:a',a,flag,quality,'-threads',str(ctx.profile.threads)]
    if v=='libx264':result+=['-preset','veryfast','-pix_fmt','yuv420p']
    if v=='libvpx-vp9':result+=['-b:v','0','-deadline','good','-cpu-used','4']
    return result


def output_name(dest,src,suffix,ext): return available(Path(dest)/(src.stem+suffix+'.'+ext))


def transform(src,dest,args,ctx,verify=True):
    src,dest=Path(src).absolute(),Path(dest).absolute(); before=identity(src)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.mt-output-',dir=dest.parent) as tmp:
        stage=Path(tmp)/dest.name
        ffmpeg(['-i',src,*args,stage],ctx)
        if not stage.is_file() or stage.stat().st_size==0:raise MediaError('Rezultat gol')
        if verify:probe(stage,ctx)
        if identity(src)!=before:raise MediaError('Sursa s-a schimbat; rezultatul nu a fost publicat')
        ctx.check(); publish_file(stage,dest)
    return dest


def convert_one(src,destination,ext,ctx,state,scale=None,fps=None):
    src=Path(src).absolute(); ext=ext.lower(); before=identity(src)
    if ext not in ENCODERS:raise ValueError('Format țintă neconfigurat')
    destination=Path(destination).absolute()
    args=['-map','0:v:0','-map','0:a?']
    if scale:args+=['-vf',f'scale=-2:{int(scale)}']
    if fps:args+=['-r',str(float(fps))]
    args+=encoding(ext,ctx)
    dest=output_name(destination,src,'_Converted',ext)
    transform(src,dest,args,ctx)
    # Output is valid before moving original. Any failure leaves the original intact.
    original=destination/src.name
    if original!=src:
        with Journal(state/'journal.sqlite3') as journal:journal.move(src,available(original),ctx,expected=before)
    return dest


def convert(source,destination,ext,ctx,state,scale=None,fps=None):
    source=Path(source).absolute(); destination=Path(destination).absolute()
    if source.is_file():return str(convert_one(source,destination,ext,ctx,state,scale,fps))
    succeeded=failed=0
    with Catalog(state) as index:
        total=index.scan(source,ctx,False,'video')
        for i,row in enumerate(index.rows('video'),1):
            ctx.check()
            try:
                convert_one(row[1],destination,ext,ctx,state,scale,fps);succeeded+=1
            except (OSError,ValueError,MediaError):failed+=1
            ctx.progress(i,total,f'Convertite: {succeeded}; erori: {failed}')
    return f'Convertite: {succeeded}; erori: {failed}. Originalele procesate cu succes au fost mutate.'


def cut(src,destination,start,end,ctx,mode='keep'):
    src=Path(src); meta=probe(src,ctx); duration=meta['duration']
    if duration is None:raise MediaError('Durată necunoscută')
    start,end=float(start),float(end)
    if not 0<=start<end<=duration+.001:raise ValueError('Interval invalid')
    dest=output_name(destination,src,'_Cut','mp4')
    if mode=='keep':
        args=['-ss',str(start),'-t',str(end-start),'-map','0:v:0','-map','0:a?',*encoding('mp4',ctx)]
    else:
        # Explicitly keep only the portions outside the selection. Audio graph requires
        # detecting presence; removal mode remains unexposed pending frame/audio tests.
        raise ValueError('Eliminarea intervalului este încă în dezvoltare')
    return str(transform(src,dest,args,ctx))


def frames(src,destination,image_format,interval,ctx,start=None,end=None):
    src=Path(src); folder=available(Path(destination)/src.stem)
    if image_format not in ('png','jpg','webp'):raise ValueError('Format imagine invalid')
    folder.mkdir(parents=True,exist_ok=False)
    if shutil.disk_usage(folder).free<128*1024*1024:raise MediaError('Spațiu insuficient (rezervă minimă 128 MiB)')
    args=['-i',src]
    if start is not None:args+=['-ss',str(float(start))]
    if end is not None:
        length=float(end)-float(start or 0)
        if length<=0:raise ValueError('Interval invalid')
        args+=['-t',str(length)]
    if interval:
        if float(interval)<=0:raise ValueError('Interval invalid')
        args+=['-vf',f'fps=1/{float(interval)}']
    else:args+=['-fps_mode','passthrough']
    args+=['-threads',str(ctx.profile.threads),folder/f'Cadru_%08d.{image_format}']
    def guard():
        if shutil.disk_usage(folder).free<128*1024*1024:raise MediaError('Extragere oprită: rezervă disc; cadrele obținute sunt păstrate')
    ffmpeg(args,ctx,guard=guard)
    # Keep partial frames even on error; never overwrite another extraction.
    count=sum(1 for p in folder.iterdir() if p.is_file())
    if not count:raise MediaError('Nu s-au extras cadre')
    return f'{count} cadre → {folder}'


def remux_candidate(src,destination,ctx,repair=False):
    src=Path(src); ext=src.suffix.lower().lstrip('.')
    if ext not in ENCODERS: ext='mkv'
    dest=output_name(destination,src,'_Recovered' if repair else '_Fixed',ext)
    # A remux candidate is not proof of repaired Explorer thumbnail or complete recovery.
    args=['-map','0:v:0','-map','0:a?','-c','copy']
    if ext in ('mp4','mov'):args+=['-movflags','+faststart']
    transform(src,dest,args,ctx)
    return f'Candidat {dest}; verificarea completă a '+('recuperării' if repair else 'miniaturii')+' rămâne necesară.'


FILTERS={'Reducere zgomot':'hqdn3d=4:3:6:4.5','Claritate':'unsharp=5:5:0.8:5:5:0','Contrast și lumină':'eq=contrast=1.08:brightness=0.02:saturation=1.03'}


def enhance(src,destination,filter_name,ctx,preview=False):
    src=Path(src); dest=output_name(destination,src,'_Preview' if preview else '_Enhanced','mp4')
    if filter_name not in FILTERS:raise ValueError('Filtru necunoscut')
    args=['-map','0:v:0','-map','0:a?','-vf',FILTERS[filter_name],*encoding('mp4',ctx)]
    if preview:args+=['-t','5']
    return str(transform(src,dest,args,ctx))
