"""Bounded visual candidate analysis: read-only until benchmarked for false positives.

Uses small grayscale perceptual fingerprints, disk-backed band candidates, and
ordered frame matches. It does NOT claim all crop/watermark/partial cases.
"""
from pathlib import Path
import csv
import itertools
import math
import tempfile
from .catalog import Catalog
from .engine import ffmpeg, probe, MediaError

LEVELS={'Rapid':(3,8),'Medie':(7,12),'Strict':(15,16)}


def signature(pixels):
    if len(pixels)!=81:raise ValueError('Expected 9x9 grayscale frame')
    mean=sum(pixels)/81
    spread=sum((v-mean)**2 for v in pixels)/81
    if spread<35:return None  # mostly flat frames carry little evidence
    h=v=0
    for y in range(8):
        for x in range(8):
            h=(h<<1)|(pixels[y*9+x]>pixels[y*9+x+1])
            v=(v<<1)|(pixels[y*9+x]>pixels[(y+1)*9+x])
    return (h<<64)|v,round(mean),round(math.sqrt(spread))


def capture(path,t,ctx):
    args=['-ss',f'{t:.5f}'] if t is not None else []
    data=ffmpeg([*args,'-i',path,'-frames:v','1','-vf','scale=9:9:flags=area,format=gray','-f','rawvideo','-pix_fmt','gray','-threads','1','-'],ctx,timeout=25)
    if len(data)!=81:return None
    return signature(data)


def samples(path,kind,level,ctx):
    if kind=='photo':
        s=capture(path,None,ctx)
        return [(0.,*s)] if s is not None else []
    meta=probe(path,ctx);duration=meta['duration']
    if not duration or duration<=0:return []
    n,_=LEVELS[level]
    result=[]
    for i in range(n):
        ctx.check();t=duration*(i+.5)/n
        s=capture(path,t,ctx)
        if s is not None:result.append((t,*s))
    return result


def bands(h):return [(i,(h>>(i*16))&65535) for i in range(8)]


def distance(a,b):
    return (a[1]^b[1]).bit_count() if abs(a[2]-b[2])<=35 and abs(a[3]-b[3])<=30 else 129


def match(left,right,kind,threshold):
    if not left or not right:return None
    if kind=='photo':
        d=distance(left[0],right[0]);return (1,d) if d<=threshold else None
    # Ordered matches, not repeated sampling of arbitrary single frames.
    candidates=[]
    for i,a in enumerate(left):
        for j,b in enumerate(right):
            d=distance(a,b)
            if d<=threshold:candidates.append((i,j,a[0]-b[0],d))
    if not candidates:return None
    # Require consistent temporal shift and distinct ordered sample pairs. Sampling
    # gaps determine a bounded tolerance, not absolute equality of durations.
    intervals=[abs(b[0]-a[0]) for seq in (left,right) for a,b in zip(seq,seq[1:])]
    tolerance=min(2.0,max(.15,min(intervals,default=.15)*.6))
    best=None
    for shift in sorted({c[2] for c in candidates}):
        i0=j0=-1; ds=[]
        for i,j,dt,d in candidates:
            if i>i0 and j>j0 and abs(dt-shift)<=tolerance:
                ds.append(d);i0,j0=i,j
        minimum=2 if min(len(left),len(right))<5 else 3
        if len(ds)>=minimum and len(ds)>=math.ceil(min(len(left),len(right))*.35):
            score=(len(ds),round(sum(ds)/len(ds),2))
            if best is None or (score[0],-score[1])>(best[0],-best[1]):best=score
    return best


def scan_visual(root,state,kind,level,recursive,ctx):
    if level not in LEVELS:raise ValueError('Unknown analysis depth')
    root=Path(root).absolute();state=Path(state);state.mkdir(parents=True,exist_ok=True)
    count=fail=overflow=0
    report_handle,report=tempfile.mkstemp(prefix='visual-candidates-',suffix='.csv',dir=state)
    import os
    with os.fdopen(report_handle,'w',encoding='utf-8-sig',newline='') as out,Catalog(state) as index:
        writer=csv.writer(out);writer.writerow(['source','candidate','matching_frames','mean_hamming_distance','status'])
        total=index.scan(root,ctx,recursive,kind)
        index.db.executescript('''CREATE TABLE frames(item INTEGER,t REAL,h TEXT,mean INTEGER,spread INTEGER);
          CREATE INDEX frames_by_item ON frames(item);
          CREATE TABLE bands(band INTEGER,value INTEGER,item INTEGER,PRIMARY KEY(band,value,item)) WITHOUT ROWID;''')
        for done,row in enumerate(index.rows(kind),1):
            ctx.check();item,path,*_=row
            try:
                sig=samples(path,kind,level,ctx)
                candidates=set()
                for _,h,_,_ in sig:
                    for band,value in bands(h):
                        # Short index range, deterministic cap; flag saturation, never
                        # perform an unbounded cross-product in similar collections.
                        hits=index.db.execute('SELECT item FROM bands WHERE band=? AND value=? LIMIT 129',(band,value)).fetchall()
                        if len(hits)>128:overflow+=1
                        for (candidate,) in hits[:128]:
                            if len(candidates)<128:candidates.add(candidate)
                            elif candidate not in candidates:overflow+=1
                for candidate in sorted(candidates):
                    ctx.check()
                    prev=[(t,int(h,16),m,sp) for t,h,m,sp in index.db.execute('SELECT t,h,mean,spread FROM frames WHERE item=? ORDER BY t',(candidate,))]
                    result=match(sig,prev,kind,LEVELS[level][1])
                    if result:
                        other=index.db.execute('SELECT path FROM media WHERE id=?',(candidate,)).fetchone()[0]
                        writer.writerow([path,other,*result,'probable candidate — not moved']);count+=1
                for t,h,m,sp in sig:
                    index.db.execute('INSERT INTO frames VALUES(?,?,?,?,?)',(item,t,f'{h:032x}',m,sp))
                    index.db.executemany('INSERT OR IGNORE INTO bands VALUES(?,?,?)',((band,value,item) for band,value in bands(h)))
                index.db.commit()
            except (OSError,ValueError,MediaError):fail+=1
            ctx.progress(done,total,f'Candidați: {count}; erori: {fail}; index limitat: {overflow}')
    return f'Raport vizual: {count} candidați; {fail} erori; {overflow} limite. Nicio mutare. {report}'
