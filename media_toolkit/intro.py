"""Conservative prefix-only intro proposals, reviewed plans, non-destructive cuts."""
from contextlib import closing
from pathlib import Path
import csv
import json
import math
import os
import sqlite3
import tempfile

from .catalog import Catalog
from .converter import direct_directory, disk_guard, inspect
from .engine import ffmpeg, MediaError
from .files import identity
from .jobs import Cancelled
from .similarity import signature, bands
from .video_cut import make_index, cut_indexed

RATE=2
SIDE=9
SIZE=SIDE*SIDE*3
MAX_WINDOW=60
MIN_SAMPLES=6
CAP=64
PREFIX='intro-plan-'


def capture_prefix(path,ctx,window,start=0.):
    """One bounded FFmpeg decode; never retain full-size frames."""
    window=float(window);start=float(start)
    if not math.isfinite(window) or not 3<=window<=MAX_WINDOW or not math.isfinite(start) or start<0:
        raise ValueError('Fereastră intro 3–60 s / început nenegativ')
    meta=inspect(path,ctx)
    if not meta['duration'] or start+3>meta['duration']+.001:raise MediaError('Clip prea scurt pentru intro')
    n=math.floor(window*RATE+1e-8)
    data=ffmpeg(
        ['-xerror','-ss',f'{start:.6f}','-i',path,'-map',f"0:{meta['video']['index']}",'-an','-sn','-dn',
        '-vf',f'fps={RATE},scale={SIDE}:{SIDE}:flags=area,format=rgb24','-frames:v',str(n),
        '-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-'],ctx,timeout=240)
    if len(data)%SIZE or len(data)>n*SIZE:raise MediaError('Eșantioane intro invalide')
    return data,meta['duration']


def frames(data):
    result=[]
    for i in range(0,len(data),SIZE):
        rgb=data[i:i+SIZE]
        g=[(77*rgb[j]+150*rgb[j+1]+29*rgb[j+2])//256 for j in range(0,SIZE,3)]
        result.append((rgb,signature(g)))
    return result


def error(a,b):return sum(abs(x-y) for x,y in zip(a[0],b[0]))/SIZE


def close_frame(a,b):
    if a[1] is None or b[1] is None:
        return a[1] is None and b[1] is None and error(a,b)<=5
    return (a[1][0]^b[1][0]).bit_count()<=12 and abs(a[1][1]-b[1][1])<=15 and error(a,b)<=9


def diverse(seq):
    chosen=[]
    for x in seq:
        if x[1] is not None and all(error(x,y)>=10 or (x[1][0]^y[1][0]).bit_count()>=12 for y in chosen):
            chosen.append(x)
            if len(chosen)>=3:return True
    return False


def prefix_boundary(left,right):
    """Return conservative cut time only with a real divergent tail.

    No alignment search or arbitrary offset: only the common beginning.
    Two consecutive mismatches after at least six matching samples are
    required; similar full clips or static cards cannot prove an intro.
    """
    limit=min(len(left),len(right));n=0
    while n<limit and close_frame(left[n],right[n]):n+=1
    if n<MIN_SAMPLES or n+1>=limit or close_frame(left[n+1],right[n+1]):return None
    if not diverse(left[:n]) or not diverse(right[:n]):return None
    return (n-1)/RATE,n


def reference_boundary(target,reference,duration):
    if len(reference)<MIN_SAMPLES or len(target)<len(reference) or not diverse(reference):return None
    if all(close_frame(a,b) for a,b in zip(target,reference)):return duration,len(reference)
    return None


def keys(seq):
    # Positional paired bands, first 4 s only. Bounded even in huge folders.
    for i,(_,sig) in enumerate(seq[:8]):
        if sig is None:continue
        values=[v for _,v in bands(sig[0])]
        for j in range(8):yield i,j,(values[j]<<16)|values[(j+3)%8]


def _proposal(db,item,boundary,count):
    db.execute('''UPDATE items SET support=support+1,
        low=CASE WHEN low IS NULL OR low>? THEN ? ELSE low END,
        high=CASE WHEN high IS NULL OR high<? THEN ? ELSE high END,
        samples=MAX(samples,?) WHERE id=?''',(boundary,boundary,boundary,boundary,count,item))


def scan_intros(root,state,ctx,window=30.,reference=None,ref_start=0.,ref_end=None):
    root=Path(root).absolute();state=direct_directory(state);window=float(window)
    if not root.is_dir() or root.is_symlink():raise ValueError('Alege un folder sursă direct')
    if not 3<=window<=MAX_WINDOW or not math.isfinite(window):raise ValueError('Limită 3–60 secunde')
    guard=disk_guard(state)
    ref=None;ref_path=None;ref_identity=None;duration=None
    if reference:
        ref_path=Path(reference).absolute();ref_identity=identity(ref_path)
        ref_start=float(ref_start);meta=inspect(ref_path,ctx);end=float(ref_end) if ref_end is not None else meta['duration']
        if meta['duration'] is None or end is None or not math.isfinite(end) or not math.isfinite(ref_start) or ref_start<0 or end>meta['duration']+.001:
            raise ValueError('Fragment model invalid')
        duration=end-ref_start
        if not 3<=duration<=window:raise ValueError('Modelul trebuie să aibă 3 secunde–limita analizei')
        payload,_=capture_prefix(ref_path,ctx,duration,ref_start);ref=frames(payload)
        if len(ref)!=math.floor(duration*RATE+1e-8) or not diverse(ref):
            raise MediaError('Model prea scurt, static sau insuficient decodabil')
        if identity(ref_path)!=ref_identity:raise MediaError('Model schimbat în timpul analizei')
    fd,name=tempfile.mkstemp(prefix=PREFIX,suffix='.sqlite3',dir=state);os.close(fd);plan=Path(name)
    report=plan.with_suffix('.csv')
    counts={'proposed':0,'ambiguous':0,'no_match':0,'error':0}
    with closing(sqlite3.connect(plan)) as db,Catalog(state) as index:
        db.execute('PRAGMA cache_size=-2048')
        db.executescript('''CREATE TABLE meta(root TEXT,mode TEXT,status TEXT);
          CREATE TABLE items(id INTEGER PRIMARY KEY,path TEXT NOT NULL,identity TEXT,low REAL,high REAL,support INTEGER DEFAULT 0,
          samples INTEGER DEFAULT 0,status TEXT NOT NULL,detail TEXT DEFAULT '',output TEXT);''')
        db.execute('INSERT INTO meta VALUES(?,?,?)',(str(root),'reference' if ref else 'common','scanning'));db.commit()
        total=index.scan(root,ctx,False,'video')
        index.db.executescript('''CREATE TABLE intro_samples(item INTEGER PRIMARY KEY,payload BLOB NOT NULL);
          CREATE TABLE intro_bands(pos INTEGER,band INTEGER,value INTEGER,item INTEGER,
          PRIMARY KEY(pos,band,value,item)) WITHOUT ROWID;''')
        for done,row in enumerate(index.rows('video'),1):
            ctx.check();guard();item,path,size,mtime,*_=row;src=Path(path)
            ctx.file_percent=0
            ctx.progress(done-1,total,'Intro · '+src.name,force=True)
            before=None
            try:
                before=identity(src)
                if before[2:]!=[size,mtime]:raise MediaError('Fișier schimbat după inventar')
                if ref_path and src==ref_path:
                    db.execute('INSERT INTO items(id,path,identity,status,detail) VALUES(?,?,?,?,?)',(item,path,json.dumps(before),'no_match','Fișier model exclus'));db.commit();continue
                payload,clip_duration=capture_prefix(src,ctx,window)
                ctx.file_percent=65
                ctx.progress(done-1,total,'Comparare intro · '+src.name)
                if identity(src)!=before:raise MediaError('Sursă schimbată în timpul analizei')
                seq=frames(payload)
                db.execute('INSERT INTO items(id,path,identity,status) VALUES(?,?,?,?)',(item,path,json.dumps(before),'no_match'))
                if ref is not None:
                    if clip_duration>duration+.5:
                        match=reference_boundary(seq,ref,duration)
                        if match:_proposal(db,item,*match)
                else:
                    candidates=set();saturated=False
                    for key in keys(seq):
                        hits=index.db.execute('SELECT item FROM intro_bands WHERE pos=? AND band=? AND value=? LIMIT ?',
                            (*key,CAP+1)).fetchall()
                        if len(hits)>CAP:saturated=True;break
                        candidates.update(x[0] for x in hits)
                        if len(candidates)>CAP:saturated=True;break
                    if saturated:
                        db.execute("UPDATE items SET status='ambiguous',detail='Prea mulți candidați; verificare manuală' WHERE id=?",(item,))
                    else:
                        for candidate in sorted(candidates):
                            ctx.check()
                            old=index.db.execute('SELECT payload FROM intro_samples WHERE item=?',(candidate,)).fetchone()
                            result=prefix_boundary(seq,frames(old[0]))
                            if result:
                                _proposal(db,item,*result);_proposal(db,candidate,*result)
                        if len(seq)>=MIN_SAMPLES:
                            index.db.execute('INSERT INTO intro_samples VALUES(?,?)',(item,payload))
                            index.db.executemany('INSERT OR IGNORE INTO intro_bands VALUES(?,?,?,?)',((*key,item) for key in keys(seq)))
                            index.db.commit()
            except Cancelled:raise
            except (OSError,ValueError,RuntimeError,MediaError) as e:
                db.execute('INSERT OR REPLACE INTO items(id,path,identity,status,detail) VALUES(?,?,?,?,?)',(item,path,json.dumps(before),'error',str(e)[:1000]))
            ctx.file_percent=100
            db.commit();ctx.progress(done,total,'Analiză intro: raport fără modificări')
        if ref_path and identity(ref_path)!=ref_identity:raise MediaError('Modelul s-a schimbat; plan incomplet')
        # Multiple conflicting boundaries are held, even though no source media
        # would be removed. Similarity alone is never automatic authorization.
        db.execute("""UPDATE items SET status=CASE WHEN high-low>.5 THEN 'ambiguous' ELSE 'proposed' END
            WHERE status='no_match' AND support>0""")
        db.commit()
        with report.open('x',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(['sursă','stare','elimină secunde (propunere)','limită maximă observată','confirmări','cadre eșantionate','detalii'])
            for path,status,low,high,support,n,detail in db.execute('SELECT path,status,low,high,support,samples,detail FROM items ORDER BY id'):
                ctx.check();counts[status]+=1;writer.writerow([path,status,low,high,support,n,detail])
            stream.flush()
        db.execute("UPDATE meta SET status='ready'");db.commit()
    return f"Intro propuse: {counts['proposed']}; ambigue: {counts['ambiguous']}; fără potrivire: {counts['no_match']}; erori: {counts['error']}. Raport: {report} | Plan: {plan}"


def apply_intro_plan(plan,state,destination,ctx):
    """Apply only a locally generated ready plan after explicit UI approval."""
    state=Path(state).absolute();plan=Path(plan).absolute()
    if plan.parent!=state or not plan.name.startswith(PREFIX) or plan.suffix!='.sqlite3' or plan.is_symlink() or not plan.is_file():
        raise ValueError('Alege un plan intro local generat de aplicație')
    destination=direct_directory(destination)
    success=failed=0
    with closing(sqlite3.connect(plan,timeout=2)) as db:
        db.execute('BEGIN IMMEDIATE')
        root,mode,status=db.execute('SELECT root,mode,status FROM meta').fetchone()
        if status!='ready':raise ValueError('Planul nu este gata sau a fost deja folosit')
        root=Path(root).absolute()
        if root.is_symlink() or not root.is_dir():raise ValueError('Folder sursă indisponibil')
        db.execute("UPDATE meta SET status='applying'");db.commit()
        total=db.execute("SELECT COUNT(*) FROM items WHERE status='proposed'").fetchone()[0]
        fd,report=tempfile.mkstemp(prefix='intro-applied-',suffix='.csv',dir=state)
        try:
            with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
                writer=csv.writer(stream);writer.writerow(['sursă','secunde','rezultat','stare','detalii'])
                last=0;done=0
                while True:
                    rows=db.execute("SELECT id,path,identity,low FROM items WHERE id>? AND status='proposed' ORDER BY id LIMIT 128",(last,)).fetchall()
                    if not rows:break
                    for item,path,expected,seconds in rows:
                        ctx.check();last=item;src=Path(path).absolute();out=''
                        db.execute("UPDATE items SET status='applying' WHERE id=?",(item,));db.commit()
                        try:
                            if src.parent!=root or identity(src)!=json.loads(expected):raise MediaError('Sursă schimbată sau în afara planului')
                            if not math.isfinite(seconds) or not 0<seconds<=MAX_WINDOW:raise ValueError('Limită intro invalidă')
                            with closing(make_index(src,ctx,state)) as index:
                                if index.before!=json.loads(expected):raise MediaError('Sursă schimbată')
                                a=index.frame_at(seconds)
                                if not 0<a<index.count:raise ValueError('Tăierea ar produce rezultat gol sau neschimbat')
                                out=str(cut_indexed(index,destination,a,index.count,ctx))
                            success+=1;status='applied';detail=''
                        except Cancelled:raise
                        except (OSError,ValueError,RuntimeError,MediaError) as e:
                            failed+=1;status='failed';detail=str(e)[:1000]
                        db.execute('UPDATE items SET status=?,output=?,detail=? WHERE id=?',(status,out,detail,item));db.commit()
                        writer.writerow([path,seconds,out,status,detail]);stream.flush()
                        done+=1;ctx.progress(done,total,f'Intro tăiate {success}; erori {failed}')
            db.execute("UPDATE meta SET status='applied'");db.commit()
        except BaseException:
            db.execute("UPDATE meta SET status='interrupted'");db.commit();raise
    return f'Intro tăiate: {success}; erori: {failed}; Raport: {report}. Originale păstrate.'
