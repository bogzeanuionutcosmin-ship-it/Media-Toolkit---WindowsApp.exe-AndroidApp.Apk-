"""Compare corresponding frames on a common display grid."""
from statistics import median
from .engine import ffmpeg,MediaError


def measurements(rgb):
    import numpy as np
    import cv2
    image=np.frombuffer(rgb,np.uint8).reshape(360,640,3)
    gray=cv2.cvtColor(image,cv2.COLOR_RGB2GRAY).astype(np.float32)
    smooth=cv2.GaussianBlur(gray,(5,5),1)
    gradient=cv2.magnitude(cv2.Sobel(smooth,-1,1,0),cv2.Sobel(smooth,-1,0,1))
    noise=np.median(np.abs(gray-smooth)[gradient<=np.median(gradient)])
    blocks=0.
    for plane in (gray,gray.T):
        diff=np.abs(np.diff(plane,axis=1))
        blocks+=max(0.,float(diff[:,7::8].mean()-diff.mean()))
    clarity=float(np.mean(np.minimum(gradient,240)**2))
    return dict(score=clarity/(1+.09*noise+.04*blocks),clarity=clarity,
                noise=float(noise),blocking=blocks,
                usable=bool(np.percentile(gray,95)-np.percentile(gray,5)>=8 and gray.mean()>=12))


def detail(rgb):
    return measurements(rgb)['score']


def frame_metrics(entry,time,ctx,reader=None):
    from pathlib import Path
    import json,os,uuid,hashlib,math
    from .files import identity
    from .engine import find_tool
    from .compare_memory import entry_token,register_runtime,IdentityHistory,runtime
    from .video_memory import _samples,_path
    directory=getattr(ctx,'quality_cache',None);target=None
    before=identity(entry.path)
    if entry.before and before!=entry.before:raise MediaError('Fișier schimbat înaintea măsurării calității')
    def load(candidate,version):
        try:
            data=json.loads(candidate.read_text('utf-8'));metrics=data['metrics']
            if data.get('version')!=version or set(metrics)!={'score','clarity','noise','blocking','usable'}:return None
            if type(metrics['usable']) is not bool:return None
            if not all(type(metrics[k]) in (int,float) and math.isfinite(metrics[k]) and metrics[k]>=0 for k in ('score','clarity','noise','blocking')):return None
            if version==5 and data.get('checksum')!=hashlib.sha256(json.dumps(metrics,sort_keys=True).encode()).hexdigest():return None
            if identity(entry.path)==before:return metrics
        except (OSError,ValueError,KeyError,TypeError):pass
    def save(metrics):
        if not target:return
        tmp=target.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        try:
            payload=dict(version=5,metrics=metrics,checksum=hashlib.sha256(json.dumps(metrics,sort_keys=True).encode()).hexdigest())
            tmp.write_text(json.dumps(payload),encoding='utf-8');os.replace(tmp,target)
        except OSError:pass
        finally:tmp.unlink(missing_ok=True)
    if directory:
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        if not hasattr(ctx,'_quality_runtime'):
            try:
                checksum=register_runtime(find_tool('ffmpeg'),directory.parent)
                aliases=json.loads((directory.parent/'quality-runtime-aliases.json').read_text('utf-8')).get(checksum,[])
            except (OSError,ValueError,TypeError,AttributeError):
                checksum,size,mtime=runtime();aliases=[[size,mtime]]
            aliases=[a for a in aliases if isinstance(a,list) and len(a)==2 and all(type(n) is int for n in a)]
            ctx._quality_runtime=checksum,aliases
        checksum,aliases=ctx._quality_runtime
        key=json.dumps([5,entry_token(entry),time,checksum])
        target=directory/(hashlib.sha256(key.encode()).hexdigest()+'.json')
        metrics=load(target,5)
        if metrics is not None:
            ctx.quality_hits=getattr(ctx,'quality_hits',0)+1
            return metrics
        if not hasattr(entry,'_legacy_quality_tokens'):
            if not hasattr(ctx,'_identity_history'):ctx._identity_history=IdentityHistory(directory.parent)
            samples=_samples(entry.path,before)
            tokens={_path(directory,old,'quality-frame-v4','shared',samples).stem for old in ctx._identity_history.candidates(before)}
            if entry.key:tokens.add(entry.key)
            entry._legacy_quality_tokens=tokens
        for token in entry._legacy_quality_tokens:
            for size,mtime in aliases:
                legacy=directory/(hashlib.sha256(json.dumps([4,token,time,size,mtime]).encode()).hexdigest()+'.json')
                metrics=load(legacy,4)
                if metrics is not None:
                    save(metrics);ctx.quality_hits=getattr(ctx,'quality_hits',0)+1
                    return metrics
    raw=(reader.read(entry,time,640,360) if reader else
         ffmpeg(['-ss',str(time),'-i',entry.path,'-map','0:V:0','-frames:v','1',
            '-vf','scale=640:360:flags=area,format=rgb24','-an','-threads','1','-f','rawvideo','-'],ctx,timeout=45))
    if identity(entry.path)!=before:raise MediaError('Fișier schimbat la măsurarea calității')
    if len(raw)!=640*360*3:return None
    metrics=measurements(raw);save(metrics)
    return metrics


def winner(items,ctx):
    best=max(items,key=lambda e:e.rank[0])
    if len({e.key for e in items})==1 and best.key:return best
    start=max(e.origin for e in items)
    end=min(e.origin+e.rank[0] for e in items)
    if end<=start:raise MediaError('Porțiune comună absentă')
    scores=[[] for e in items]
    measured=[[] for e in items]
    from .frame_reader import FrameReader
    with FrameReader(ctx) as reader:
        for fraction in (.2,.35,.5,.65,.8):
            time=start+fraction*(end-start)
            values=[]
            for entry in items:
                ctx.check()
                metrics=frame_metrics(entry,time-entry.origin,ctx,reader)
                if not metrics or not metrics['usable']:break
                values.append(metrics)
            if len(values)==len(items) and max(v['score'] for v in values)>1:
                maximum=max(v['score'] for v in values)
                for series,history,value in zip(scores,measured,values):
                    series.append(value['score']/maximum)
                    history.append(value)
    if len(scores[0])<3:raise MediaError('Calitate vizuală incertă · prea puține cadre comparabile')
    estimates=list(map(median,scores))
    for entry,score,history in zip(items,estimates,measured):
        entry.quality_score=round(score*100,3)
        entry.quality_confidence='orientativă'
        entry.quality_metrics={key:median(v[key] for v in history) for key in ('clarity','noise','blocking')}
        entry.quality_reason=f'{len(history)} cadre aliniate; detaliu, zgomot și blocuri; estimare fără referință'
    equal=[e for e,value in zip(items,estimates) if value>=max(estimates)-.04]
    if len(equal)==1:return equal[0]
    from .quality_metadata import metadata,choose_equal
    meta={id(e):metadata(e.path,ctx) for e in equal}
    for e in equal:
        e.quality_reason+='; echivalență vizuală estimată, departajare conservatoare după flux și durată'
    return choose_equal(equal,meta)

