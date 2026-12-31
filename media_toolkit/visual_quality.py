"""Compare corresponding frames on a common display grid."""
from statistics import median
from .engine import ffmpeg,MediaError


def detail(rgb):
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
    return float(np.mean(np.minimum(gradient,240)**2))/(1+.09*noise+.04*blocks)


def winner(items,ctx):
    best=max(items,key=lambda e:e.rank[0])
    if len({e.key for e in items})==1 and best.key:return best
    start=max(e.origin for e in items)
    end=min(e.origin+e.rank[0] for e in items)
    if end<=start:raise MediaError('Porțiune comună absentă')
    scores=[[] for e in items]
    for fraction in (.2,.35,.5,.65,.8):
        time=start+fraction*(end-start)
        values=[]
        for entry in items:
            ctx.check()
            raw=ffmpeg(['-ss',str(time-entry.origin),'-i',entry.path,'-map','0:V:0',
                '-frames:v','1','-vf','scale=640:360:flags=area,format=rgb24',
                '-an','-threads','1','-f','rawvideo','-'],ctx,timeout=45)
            if len(raw)!=640*360*3:break
            values.append(detail(raw))
        if len(values)==len(items) and max(values)>1:
            for series,value in zip(scores,values):series.append(value/max(values))
    if len(scores[0])<3:raise MediaError('Calitate vizuală incertă · prea puține cadre comparabile')
    estimates=list(map(median,scores))
    for entry,score in zip(items,estimates):
        entry.quality_score=round(score*100,3)
        entry.quality_confidence='orientativă'
    equal=[e for e,value in zip(items,estimates) if value>=max(estimates)-.04]
    if len(equal)==1:return equal[0]
    from .quality_metadata import metadata,choose_equal
    meta={id(e):metadata(e.path,ctx) for e in equal}
    return choose_equal(equal,meta)

