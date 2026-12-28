"""Conservative duplicate analysis and durable, no-overwrite mutation plan.

Fingerprints and candidate edges live in SQLite, not in unbounded Python lists.
A complete plan is committed before the first filesystem move.
"""
import csv
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import shutil
import tempfile

from .catalog import Catalog
from .duplicate_checks import photo_pixels, check_photo, temporal_frames, overlap, windows
from functools import lru_cache
from .media_health import structural_damage
from .duplicates import letters, existing_number
from .engine import ffmpeg, find_tool, probe, MediaError
from .files import Journal, digest, identity, occupied, available
from .similarity import LEVELS, bands, distance, match
from .visual_cache import optional_cache
from .batch_sampling import eligible as batch_eligible, batch_frames
from .visual_transforms import (sample, variants, paired_keys, plain_keys, sequence, CROPS,
    CORNERS, corner_match, color_shift_match, coarse_rgb_error, masked_corner_keys)


def sample_times(kind, duration, level):
    """Shared anchor policy; keep relative and absolute sampling unchanged."""
    n = LEVELS[level][0]
    if kind == 'photo':
        return [0.]
    if not duration or not math.isfinite(duration) or duration <= 0:
        return []
    return sorted({round(duration*(i+.5)/n, 4) for i in range(n)}
                  | {float(i) for i in range(n) if i < duration})


def rich_samples(path, kind, duration, level, ctx):
    """Use bounded relative and absolute-time samples; no video loaded in RAM."""
    times = sample_times(kind,duration,level)
    output = []
    def read(t):
        ctx.check()
        seek = ['-ss', f'{t:.5f}'] if kind == 'video' else []
        rgb = ffmpeg([*seek, '-i', path, '-map', '0:V:0' if kind=='video' else '0:v:0', '-frames:v', '1', '-vf',
                      'scale=27:27:flags=area,format=rgb24', '-f', 'rawvideo',
                      '-pix_fmt', 'rgb24', '-threads', '1', '-'], ctx, timeout=25)
        if len(rgb) != 27*27*3:
            return None
        return sample(t,rgb)
    if level=='Rapid' and len(times)>1 and ctx.profile.threads>=4 and getattr(ctx,'control',None):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            return [x for x in pool.map(read,times) if x is not None]
    output=[x for x in map(read,times) if x is not None]
    return output


def sample_media(path,kind,duration,level,meta,ctx,stats=None):
    """Use bounded batch extraction only for the narrow approved metadata set."""
    times=sample_times(kind,duration,level)
    if kind=='video' and meta.get('batch_safe') is True and batch_eligible(meta,times):
        try:
            frames=batch_frames(path,meta,times,ctx)
            output=[]
            for t,rgb in zip(times,frames):
                ctx.check()
                frame=sample(t,rgb)
                if frame is not None:output.append(frame)
            if stats is not None:stats['batch']+=1
            return output
        except (MediaError,ValueError,OSError):
            # Do not keep partial batch data or swallow cooperative cancellation.
            ctx.check()
            if stats is not None:stats['fallback']+=1
    if stats is not None:stats['independent']+=1
    return rich_samples(path,kind,duration,level,ctx)


def color_error(a, b):
    # RGB verification avoids promoting grayscale-only matches.
    return sum(abs(x-y) for x,y in zip(a[4],b[4])) / len(a[4])


def strong_match(left, right, kind, level, frame_check=None):
    """A stricter gate than candidate discovery; no guarantee of semantic identity."""
    if not left or not right:
        return False
    limit = min(8, LEVELS[level][1])
    if frame_check is None:
        if kind == 'photo':
            frame_check=lambda a,b:distance(a,b)<=min(5,limit) and color_error(a,b)<=8
        else:
            frame_check=lambda a,b:distance(a,b)<=limit and color_error(a,b)<=9
    if kind == 'photo':
        return frame_check(left[0],right[0])
    for seq in (left,right):
        distinct=[]
        for a in seq:
            if all(distance(a,b)>=8 or color_error(a,b)>=10 for b in distinct):
                distinct.append(a)
                if len(distinct)>=3:break
        if len(distinct)<3:return False
    pairs = []
    for i,a in enumerate(left):
        for j,b in enumerate(right):
            if frame_check(a,b):
                pairs.append((i,j,a[0]-b[0]))
    # Relative and absolute anchors have different densities. Counting all
    # samples alone penalizes a trimmed clip even when four exact temporal
    # anchors cover most of its duration. Require count AND time coverage.
    needed = max(3, math.ceil(min(len(left),len(right))*.35))
    short_span=min(left[-1][0]-left[0][0],right[-1][0]-right[0][0])
    for shift in sorted({dt for _,_,dt in pairs}):
        i0=j0=-1
        chosen=[];matched_right=[]
        for i,j,dt in pairs:
            if i>i0 and j>j0 and abs(dt-shift)<=.18:
                chosen.append(left[i]);matched_right.append(right[j]);i0,j0=i,j
        if len(chosen)<needed:
            continue
        coverage=min(chosen[-1][0]-chosen[0][0],matched_right[-1][0]-matched_right[0][0])
        if coverage<.45*short_span:continue
        distinct=[]
        for a in chosen:
            if all(distance(a,b)>=8 or color_error(a,b)>=10 for b in distinct):
                distinct.append(a)
            if len(distinct)>=3:
                return True
    return False


SMALL_COLLECTION_LIMIT=512
DENSE_CANDIDATE_LIMIT=128


def candidate_limit(representatives):
    return SMALL_COLLECTION_LIMIT if representatives<=SMALL_COLLECTION_LIMIT else DENSE_CANDIDATE_LIMIT


def candidate_hints(db,sig,transformed,ctx,dense=False,review_keys=None,*,limit=DENSE_CANDIDATE_LIMIT):
    """Bounded candidate map: (side, fixed transform). Saturation retains files."""
    if type(limit) is not int or not 1<=limit<=SMALL_COLLECTION_LIMIT or (dense and limit>DENSE_CANDIDATE_LIMIT):
        raise ValueError('Limită candidați invalidă')
    hints={}
    def query(table,keys,name,side):
        for band,value in sorted(keys):
            ctx.check()
            if table=='bands':
                rows=db.execute("SELECT item,'plain' FROM bands WHERE band=? AND value=? LIMIT ?",(band,value,limit+1)).fetchall()
            else:
                rows=db.execute('SELECT item,variant FROM transform_bands WHERE variant=? AND band=? AND value=? LIMIT ?',(name,band,value,limit+1)).fetchall()
            if len(rows)>limit:return False
            for item,variant in rows:
                if item not in hints and len(hints)>=limit:return False
                hint=('right',variant) if side=='right' else (side,name)
                hints.setdefault(item,set()).add(hint)
        return True
    raw=paired_keys(sig)
    if not query('transform_bands',raw,'plain','plain'):return {},True
    # A single shared 16-bit band becomes noisy with many representatives.
    # In large collections require paired-band evidence for all discovery.
    if not dense and not query('bands',plain_keys(sig),'plain','plain'):return {},True
    # Query transformed current frames against stored plain keys. A crop can
    # happen in either source order, so also query raw against stored crops.
    for name,frames in transformed.items():
        for band,value in sorted(paired_keys(frames)):
            ctx.check()
            rows=db.execute("SELECT item FROM transform_bands WHERE variant='plain' AND band=? AND value=? LIMIT ?",(band,value,limit+1)).fetchall()
            if len(rows)>limit:return {},True
            for (item,) in rows:
                if item not in hints and len(hints)>=limit:return {},True
                hints.setdefault(item,set()).add(('left',name))
        if name.startswith('crop-') and not query('transform_bands',raw,name,'right'):
            return {},True
    for name,keys in (review_keys or {}).items():
        if not query('transform_bands',keys,name,'review'):
            return {},True
    return hints,False


def retrieve_candidates(db,sig,transformed,ctx,dense=False,review_keys=None,*,limit=DENSE_CANDIDATE_LIMIT):
    """Retry a saturated small-collection search using paired keys only.

    The original saturation flag is deliberately retained. A recovered
    candidate is evidence for review, not permission to move automatically.
    At most two bounded searches; do not broaden an already-dense search.
    """
    hints,saturated=candidate_hints(db,sig,transformed,ctx,dense,review_keys,limit=limit)
    if not saturated:return hints,False,False
    if dense:return {},True,False
    ctx.check()
    recovered,overflow=candidate_hints(db,sig,transformed,ctx,True,review_keys,limit=min(limit,DENSE_CANDIDATE_LIMIT))
    if overflow:return {},True,False
    return recovered,True,True


def compare_candidate(sig,previous,transformed,hints,kind,level,ctx):
    # Preserve the stricter direct comparison, then check only transformations
    # supported by index hits, never arbitrary per-frame orientation changes.
    # Masked-corner discovery alone never authorizes a strong edge.
    ordinary=any(side!='review' for side,_ in hints)
    if ordinary and strong_match(sig,previous,kind,level):return 1,'plain'
    weak=None
    for side,name in sorted(hints):
        ctx.check()
        if side in ('plain','review'):continue
        left,right=(transformed[name],previous) if side=='left' else (sig,sequence(previous,name,ctx))
        if name.startswith('crop-'):
            # Downsampling before a crop loses some information. Use a
            # conservative RGB gate and slightly wider hash radius.
            check=lambda a,b:distance(a,b)<=8 and color_error(a,b)<=15 and coarse_rgb_error(a,b)<=8
            if name.startswith('crop-offset-'):
                if strong_match(left,right,kind,level,check):weak='review:'+side+':'+name
                continue
            if strong_match(left,right,kind,level,check):return 1,side+':'+name
        elif strong_match(left,right,kind,level):return 1,side+':'+name
        if weak is None and match(left,right,kind,LEVELS[level][1]):weak=side+':'+name
    # Local overlays and color changes are intrinsically ambiguous; report
    # stronger review evidence but do not move on these gates alone.
    plain=('plain','plain') in hints
    for corner in CORNERS:
        if not plain and ('review','review-corner-'+corner) not in hints:
            continue
        ctx.check()
        if strong_match(sig,previous,kind,level,lambda a,b:corner_match(a,b,corner)):
            return 0,'review:corner-'+corner
    if plain:
        if strong_match(sig,previous,kind,level,color_shift_match):return 0,'review:color-shift'
        if match(sig,previous,kind,LEVELS[level][1]):weak=weak or 'plain'
    return (0,weak) if weak else None


def in_order(db, group, candidate):
    """Complete-link constraint: every representative must have a strong edge."""
    return not db.execute('''SELECT 1 FROM details d WHERE d.family=? AND d.id=d.rep
      AND NOT EXISTS(SELECT 1 FROM edges e WHERE e.a=MIN(d.id,?) AND e.b=MAX(d.id,?) AND e.strong=1)
      LIMIT 1''',(group,candidate,candidate)).fetchone()


def build_families(db, ctx):
    # Greedy deterministic complete-link grouping, bounded at 128 representatives.
    # An ambiguous item cannot join two already-built families.
    for (item,) in db.execute("SELECT id FROM details WHERE id=rep AND status='ok' ORDER BY id"):
        ctx.check()
        if db.execute('SELECT saturated FROM details WHERE id=?',(item,)).fetchone()[0]:
            continue
        # The edge index supplies earlier strong candidates only.
        chosen=None
        for (family,) in db.execute('''SELECT DISTINCT d.family FROM edges e JOIN details d ON d.id=e.a
            WHERE e.b=? AND e.strong=1 AND d.saturated=0 ORDER BY d.family LIMIT 128''',(item,)):
            if db.execute('SELECT COUNT(*) FROM details WHERE family=? AND id=rep',(family,)).fetchone()[0]>=128:
                continue
            if in_order(db,family,item):
                if chosen is not None:
                    chosen=None;break
                chosen=family
        if chosen is not None:
            db.execute('UPDATE details SET family=? WHERE rep=?',(chosen,item))
    db.commit()




def finite(value):
    try:
        n=float(value or 0)
        return n if math.isfinite(n) and n>=0 else 0
    except (TypeError,ValueError):
        return 0


def fragment_candidates(db,item,track,duration,locations=None):
    # Keep one time per band value so still shots cannot dominate voting.
    keys={}
    for pos,frame in enumerate(track):
        if frame:
            for band,value in bands(frame[1]):
                if band in (0,1,5,6):
                    keys.setdefault((band<<16)+value,pos if locations is None else round(frame[0]*2))
    if not keys:return {}
    db.execute('DELETE FROM query_frames')
    db.executemany('INSERT INTO query_frames VALUES(?,?)',keys.items())
    # Drive indexed lookups from the bounded query, never scan all past clips.
    ranked=db.execute("""WITH votes AS (
        SELECT a.item AS id,q.pos-a.pos AS shift, COUNT(DISTINCT q.pos) AS n,
               MAX(q.pos)-MIN(q.pos) AS span,COUNT(*) AS hits,MIN(q.pos) AS t
        FROM query_frames q CROSS JOIN anchors a ON a.k=q.k
        GROUP BY a.item,shift),
        ranked AS (SELECT *,SUM(hits) OVER(PARTITION BY id) AS total,
            ROW_NUMBER() OVER(PARTITION BY id ORDER BY (span>=4) DESC,n DESC,hits DESC,t) AS r
            FROM votes)
        SELECT id,t,shift FROM ranked WHERE r=1 AND total>=3
        ORDER BY (span>=4) DESC,n DESC,total DESC,id LIMIT 8""")
    result={}
    for candidate,t,shift in ranked:
        result[candidate]=len(result)
        if locations is not None:locations[candidate]=(t/2,(t-shift)/2)
    db.executemany('INSERT INTO anchors VALUES(?,?,?)',((k,item,pos) for k,pos in keys.items()))
    return result


def analyze_index(index, kind, level, ctx, total, cache=None, sampling_stats=None):
    db=index.db
    db.executescript('''CREATE TABLE details(id INTEGER PRIMARY KEY, rep INTEGER, family INTEGER,
      ident TEXT, status TEXT, error TEXT DEFAULT '', pixels INTEGER DEFAULT 0, fps REAL DEFAULT 0,
      duration REAL DEFAULT 0, rate REAL DEFAULT 0, saturated INTEGER DEFAULT 0);
      CREATE INDEX details_rep ON details(rep);
      CREATE INDEX details_family ON details(family);
      CREATE TABLE frames(item INTEGER,t REAL,h TEXT,mean INTEGER,spread INTEGER,rgb BLOB);
      CREATE INDEX frames_by_item ON frames(item);
      CREATE TABLE bands(band INTEGER,value INTEGER,item INTEGER,PRIMARY KEY(band,value,item)) WITHOUT ROWID;
      CREATE TABLE transform_bands(variant TEXT,band INTEGER,value INTEGER,item INTEGER,
      PRIMARY KEY(variant,band,value,item)) WITHOUT ROWID;
      CREATE TABLE edges(a INTEGER,b INTEGER,strong INTEGER,evidence TEXT,PRIMARY KEY(a,b)) WITHOUT ROWID;
      CREATE INDEX edges_by_b ON edges(b,strong,a);''')
    seen_hashes=set()
    copies=0
    for done,(item,path,size,mtime,_,_) in enumerate(index.rows(kind),1):
        ctx.check()
        try:
            before=identity(path)
            if before[2:]!=[size,mtime]:
                raise ValueError('Fișier schimbat după inventar')
            status='empty' if size==0 else 'ok'
            if size and kind=='video' and structural_damage(path,before):status='damaged'
            ctx.progress(done-1,total,'SHA-256 · '+Path(path).name)
            h=digest(path,ctx)
            if size and h in seen_hashes:copies+=1
            seen_hashes.add(h)
            if identity(path)!=before:
                raise ValueError('Fișier schimbat la hash')
            db.execute('UPDATE media SET digest=? WHERE id=?',(h,item))
            db.execute('INSERT INTO details(id,rep,family,ident,status) VALUES(?,?,?,?,?)',(item,item,item,json.dumps(before),status))
        except (OSError,ValueError) as e:
            db.execute('INSERT INTO details(id,rep,family,status,error) VALUES(?,?,?,?,?)',(item,item,item,'held',str(e)))
        if done%ctx.profile.scan_batch==0:db.commit()
        ctx.progress(done,total,f'SHA-256 · {copies} copii exacte')
    db.commit()
    # Do expensive metadata/image decoding once per identical byte stream.
    db.execute('''CREATE TEMP TABLE representatives AS SELECT digest,size,MIN(id) AS rep
      FROM media JOIN details USING(id) WHERE digest IS NOT NULL AND status='ok' GROUP BY digest,size''')
    db.execute('CREATE UNIQUE INDEX temp.rep_lookup ON representatives(digest,size)')
    db.execute('''UPDATE details SET rep=COALESCE((SELECT r.rep FROM media m JOIN representatives r
      ON m.digest=r.digest AND m.size=r.size WHERE m.id=details.id),id) WHERE status='ok' ''')
    db.execute('UPDATE details SET family=rep')
    db.commit()
    reps=db.execute("SELECT COUNT(*) FROM details WHERE id=rep AND status='ok'").fetchone()[0]
    weak=strong=0
    @lru_cache(maxsize=32)
    def decode_photo(filename,transform):
        return photo_pixels(filename,transform,ctx)
    @lru_cache(maxsize=8)
    def timeline(filename,start,length=60):
        return temporal_frames(filename,start,ctx,length)
    if kind=='video' and level=='Strict':
        db.execute('CREATE TEMP TABLE anchors(k INTEGER,item INTEGER,pos INTEGER,PRIMARY KEY(k,item)) WITHOUT ROWID')
        db.execute('CREATE TEMP TABLE query_frames(k INTEGER PRIMARY KEY,pos INTEGER)')
    for done,(item,path,size,ident,content_hash) in enumerate(db.execute("""SELECT m.id,m.path,m.size,d.ident,m.digest FROM media m
          JOIN details d ON m.id=d.id WHERE d.id=d.rep AND d.status='ok' ORDER BY m.id"""),1):
        ctx.check()
        if done%32==1 and shutil.disk_usage(index.path.parent).free < 256*1024*1024:
            raise MediaError('Spațiu insuficient pentru indexul analizei; nicio mutare efectuată')
        try:
            ctx.progress(done-1,reps,f'Analiză · {Path(path).name} · {copies} copii exacte · {strong} perechi probabile · {weak} posibile',force=True)
            expected=json.loads(ident)
            if identity(path)!=expected:raise ValueError('Fișier schimbat')
            cached=cache.get(path,expected,kind,level,ctx,content_hash=content_hash) if cache else None
            if cached is not None:
                pixels,duration,fps,sig=cached
            else:
                if kind=='photo' and level=='Rapid' and ctx.profile.threads>=4 and getattr(ctx,'control',None):
                    from concurrent.futures import ThreadPoolExecutor
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        future=pool.submit(rich_samples,path,kind,0.,level,ctx)
                        meta=probe(path,ctx)
                        ahead=future.result()
                else:
                    ahead=None
                    meta=probe(path,ctx)
                pixels=int(finite(meta['width']))*int(finite(meta['height']))
                duration=finite(meta['duration']) if kind=='video' else 0.
                fps=finite(meta['fps']) if kind=='video' else 0.
                if not pixels or (kind=='video' and not duration):raise ValueError('Metadate vizuale insuficiente')
                sig=ahead if ahead is not None else sample_media(path,kind,duration,level,meta,ctx,sampling_stats)
                if digest(path,ctx)!=content_hash or identity(path)!=expected:
                    raise ValueError('Conținut schimbat la analiză')
                if cache:cache.put(path,expected,kind,level,pixels,duration,fps,sig,ctx,content_hash=content_hash)
            if identity(path)!=expected:raise ValueError('Fișier schimbat la analiză')
            # Rate is a heuristic, not a perceptual quality measurement.
            rate=size/duration if duration else size
            db.execute('UPDATE details SET pixels=?,duration=?,fps=?,rate=? WHERE rep=?',(pixels,duration,fps,rate,item))
            transformed=variants(sig,level,ctx)
            review_keys=masked_corner_keys(sig,level,ctx)
            candidates,saturated,recovered=retrieve_candidates(db,sig,transformed,ctx,
                dense=reps>SMALL_COLLECTION_LIMIT,review_keys=review_keys,limit=candidate_limit(reps))
            if saturated:db.execute('UPDATE details SET saturated=1 WHERE id=?',(item,))
            extra={};locations={}
            if kind=='video' and level=='Strict' and not saturated and duration>=2:
                try:
                    track=[]
                    ranges=list(windows(duration))
                    for part,(start,length) in enumerate(ranges,1):
                        ctx.check()
                        ctx.progress(done-1,reps,f'{Path(path).name} · segment {part}/{len(ranges)} · {start}s')
                        try:track.extend(timeline(path,start,length))
                        except (OSError,ValueError,MediaError):ctx.check()
                    extra=fragment_candidates(db,item,track,duration,locations)
                except (OSError,ValueError,MediaError):
                    ctx.check()
            remaining=8
            for candidate in sorted(set(candidates).union(extra),key=lambda x:(extra.get(x,8),x)):
                hints=candidates.get(candidate,set())
                ctx.check()
                previous=[(t,int(h,16),m,sp,rgb) for t,h,m,sp,rgb in db.execute(
                    'SELECT t,h,mean,spread,rgb FROM frames WHERE item=? ORDER BY t',(candidate,))]
                evidence=compare_candidate(sig,previous,transformed,hints,kind,level,ctx) if hints else None
                if not recovered and (kind=='photo' and evidence or
                        kind=='video' and remaining and not (evidence and evidence[0])):
                    other,span=db.execute('SELECT path,duration FROM media JOIN details USING(id) WHERE id=?',(candidate,)).fetchone()
                    if kind=='photo':
                        if not evidence[0] or not check_photo(path,other,evidence[1],ctx,decode_photo):
                            evidence=(0,'manual:photo:'+evidence[1])
                    elif (candidate in extra or abs(span-duration)>.25) and min(span,duration)>=2:
                        anchors=[(distance(a,b),a[0],b[0]) for a in sig for b in previous if distance(a,b)<=12]
                        if anchors or candidate in extra:
                            remaining-=1
                            _,t,u=min(anchors,default=(0,0,0))
                            try:
                                def around(filename,point,seconds):
                                    if candidate in extra:
                                        start,length=min(windows(seconds),key=lambda w:abs(point-(w[0]+w[1]/2)) if w[0]<=point<w[0]+w[1] else float('inf'))
                                        return timeline(filename,start,length)
                                    return timeline(filename,0 if seconds<=60 else max(0,int(point)-30))
                                t,u=locations.get(candidate,(t,u))
                                match_at=overlap(around(path,t,duration),around(other,u,span),ctx,positions=True)
                                if match_at:
                                    right,left=match_at
                                    evidence=(0,f'manual:fragment:{left:.1f}s / {right:.1f}s')
                            except (OSError,ValueError,MediaError):
                                ctx.check()
                if evidence:
                    if recovered:
                        # Even a strong visual match cannot overcome an
                        # incomplete original search. Keep review evidence only.
                        if not evidence[0]:continue
                        evidence=(0,'review:saturated:'+evidence[1])
                    strong+=evidence[0]
                    weak+=1-evidence[0]
                    db.execute('INSERT INTO edges VALUES(?,?,?,?)',(candidate,item,*evidence))
            for t,h,m,sp,rgb in sig:
                db.execute('INSERT INTO frames VALUES(?,?,?,?,?,?)',(item,t,f'{h:032x}',m,sp,rgb))
            if reps<=512:
                db.executemany('INSERT OR IGNORE INTO bands VALUES(?,?,?)',((band,value,item) for band,value in plain_keys(sig)))
            # Store plain/crop keys only; the seven orientation variants are
            # reversible and need no persistent per-variant index entries.
            for name,frames in [('plain',sig),*((name,transformed[name]) for name in CROPS[level])]:
                db.executemany('INSERT OR IGNORE INTO transform_bands VALUES(?,?,?,?)',
                               ((name,band,value,item) for band,value in paired_keys(frames)))
            for name,keys in review_keys.items():
                db.executemany('INSERT OR IGNORE INTO transform_bands VALUES(?,?,?,?)',
                               ((name,band,value,item) for band,value in keys))
        except (OSError,ValueError,MediaError) as e:
            # Unsupported or inaccessible does not mean corrupt. Preserve originals.
            db.execute("UPDATE details SET status='held',error=? WHERE rep=?",(str(e),item))
        db.commit()
        ctx.progress(done,reps,f'Analiză · {copies} copii exacte · {strong} perechi probabile · {weak} posibile'+(f' · cache: {cache.hits}' if cache else ''))
    build_families(db,ctx)


def init_plan(plan,root,kind):
    plan.executescript('''CREATE TABLE run(key TEXT PRIMARY KEY,value TEXT);
      CREATE TABLE moves(id INTEGER PRIMARY KEY,family INTEGER,src TEXT,dst TEXT,ident TEXT,
        category TEXT,status TEXT,error TEXT DEFAULT '',operation INTEGER,content_hash TEXT);
      CREATE INDEX moves_family ON moves(family,id);
      CREATE INDEX moves_source ON moves(src);
      CREATE TABLE candidates(source TEXT,candidate TEXT,strong INTEGER,evidence TEXT);
      CREATE INDEX candidates_strong ON candidates(strong);
      CREATE TABLE scan_errors(path TEXT,error TEXT);''')
    plan.execute("INSERT INTO run VALUES('status','planning')")
    plan.execute("INSERT INTO run VALUES('content_validation','sha256-v1')")
    plan.execute("INSERT INTO run VALUES('root',?)",(str(root),))
    plan.execute("INSERT INTO run VALUES('kind',?)",(kind,))


def plan_moves(index, plan, root, kind, ctx):
    db=index.db; prefix='Video' if kind=='video' else 'Foto'
    number=existing_number(index,root,prefix,ctx)
    init_plan(plan,root,kind)
    for row in db.execute('SELECT path,error FROM errors'):plan.execute('INSERT INTO scan_errors VALUES(?,?)',row)
    for row in db.execute('SELECT l.path,r.path,e.strong,e.evidence FROM edges e JOIN media l ON l.id=e.a JOIN media r ON r.id=e.b'):
        ctx.check();plan.execute('INSERT INTO candidates VALUES(?,?,?,?)',row)
    possible=set()
    if getattr(ctx,'collect_possible',False):
        # Keep confirmed groups intact. Only isolated, mutually ambiguous pairs.
        db.executescript('''CREATE TEMP TABLE eligible AS SELECT family AS id FROM details
          GROUP BY family HAVING COUNT(*)=1 AND MAX(saturated)=0 AND MIN(status)='ok';
          CREATE UNIQUE INDEX eligible_id ON eligible(id);''')
        for a,b in db.execute('''SELECT a,b FROM edges WHERE strong=0 AND evidence NOT LIKE 'manual:%' AND a IN eligible AND b IN eligible
                AND NOT EXISTS(SELECT 1 FROM edges x WHERE (x.a IN (edges.a,edges.b) OR x.b IN (edges.a,edges.b))
                  AND (x.a!=edges.a OR x.b!=edges.b))'''):
            ctx.check()
            db.execute('UPDATE details SET family=? WHERE id=?',(a,b))
            possible.add(a)
    for (family,count,reps) in db.execute('SELECT family,COUNT(*),COUNT(DISTINCT rep) FROM details GROUP BY family ORDER BY family'):
        ctx.check()
        number+=1
        best=db.execute('''SELECT d.id,d.pixels,d.fps,d.rate,d.duration,m.size FROM details d JOIN media m USING(id)
            WHERE family=? ORDER BY pixels DESC,fps DESC,rate DESC,d.id LIMIT 1''',(family,)).fetchone()
        longest=db.execute(f'''SELECT d.id,d.pixels,d.fps,d.rate,d.duration,m.size FROM details d JOIN media m USING(id)
            WHERE family=? ORDER BY {'duration' if kind=='video' else 'm.size'} DESC,pixels DESC,fps DESC,rate DESC,d.id LIMIT 1''',(family,)).fetchone()
        a,b=best[0],longest[0]
        if count>1 and a==b:
            # If every metric ties, allocate separate a/b, as owner requested.
            unequal=db.execute('''SELECT 1 FROM details d JOIN media m USING(id) WHERE family=?
                AND (pixels!=? OR fps!=? OR rate!=? OR duration!=? OR m.size!=?) LIMIT 1''',(family,*best[1:])).fetchone()
            if unequal is None:
                b=db.execute('SELECT id FROM details WHERE family=? AND id!=? ORDER BY id LIMIT 1',(family,a)).fetchone()[0]
        suffix_index=2
        for item,source,ext,ident,status,error,saturated,content_hash in db.execute('''SELECT d.id,m.path,m.ext,d.ident,d.status,d.error,d.saturated,m.digest
             FROM details d JOIN media m USING(id) WHERE family=? ORDER BY d.id''',(family,)):
            ctx.check();src=Path(source);dst=None
            category='held'
            if status in ('empty','damaged'):
                category=status;dst=root/'Corupte'/f'{prefix}{number}{ext}'
            elif status=='ok':
                if count>1:
                    category='exact' if reps==1 else 'probable'
                    folder='Duplicate exacte' if reps==1 else 'Duplicate probabile'
                    if family in possible:
                        category='possible'
                        folder='Duplicate posibile'
                    if item==a==b:suffix='ab'
                    elif item==a:suffix='a'
                    elif item==b:suffix='b'
                    else:
                        suffix=letters(suffix_index);suffix_index+=1
                        if suffix=='ab':suffix=letters(suffix_index);suffix_index+=1
                    dst=root/folder/f'{prefix}{number}_{suffix}{ext}'
                else:
                    # Unresolved probable edges/index saturation: leave untouched.
                    uncertain=saturated or db.execute('SELECT 1 FROM edges WHERE a=? OR b=? LIMIT 1',(item,item)).fetchone()
                    if uncertain:
                        if saturated:
                            error='Index candidați saturat; nicio mutare automată'
                        else:
                            error='Candidat ambiguu; nicio mutare automată'
                    elif getattr(ctx,'collect_possible',False) or re.fullmatch(rf'{prefix}\d+',src.stem,re.IGNORECASE):
                        category='unique';status='unchanged'
                    else:
                        category='unique';dst=src.with_name(f'{prefix}{number}{ext}')
            state='planned' if dst is not None else ('unchanged' if status=='unchanged' else 'held')
            plan.execute('INSERT INTO moves(id,family,src,dst,ident,category,status,error,content_hash) VALUES(?,?,?,?,?,?,?,?,?)',
                         (item,family,source,str(dst) if dst else None,ident,category,state,error,content_hash))
    plan.execute("UPDATE run SET value='ready' WHERE key='status'")
    plan.commit()


def reconcile_plan(plan,journal,ctx,floor):
    """Match interrupted plan rows to this run's journal records only."""
    journal.reconcile(ctx)
    for (family,) in plan.execute("SELECT DISTINCT family FROM moves WHERE status='planned' ORDER BY family"):
        ctx.check();conflict=None
        for item,src,dst,ident,category,status,op in plan.execute(
            "SELECT id,src,dst,ident,category,status,operation FROM moves WHERE family=?"
            " AND status IN ('planned','moved') ORDER BY id",(family,)):
            ctx.check();kind='duplicate-'+category
            if status=='moved':
                if not op or op<=floor or not journal.confirmed_at(op,src,dst,ident,kind):
                    conflict='Exemplar mutat anterior, dar identitatea/jurnalul nu mai corespund'
                    break
                continue
            row=journal.db.execute("SELECT id,state FROM operations WHERE src=? AND dst=? AND before=?"
                " AND id>? AND kind=? ORDER BY id DESC LIMIT 1",(src,dst,ident,floor,kind)).fetchone()
            if row is None or row[1]=='aborted':
                continue # live preflight below must still pass
            if row[1]=='confirmed' and journal.confirmed_at(row[0],src,dst,ident,kind):
                plan.execute("UPDATE moves SET status='moved',operation=?,error='' WHERE id=?",(row[0],item))
            else:
                conflict='Operațiune anterioară neclară sau anulată; verificare manuală'
                break
        if conflict:
            plan.execute("UPDATE moves SET status='held',error=? WHERE family=? AND status='planned'",(conflict,family))
        plan.commit()


def apply_plan(plan, state, ctx, *,resume=False):
    done=0
    if plan.execute("SELECT value FROM run WHERE key='content_validation'").fetchone()!=('sha256-v1',):
        raise ValueError('Plan vechi fără verificare SHA-256 integrală; repetă analiza și verifică jurnalul pentru mutări deja efectuate')
    with Journal(state/'journal.sqlite3') as journal:
        status=plan.execute("SELECT value FROM run WHERE key='status'").fetchone()
        if status==('ready',):
            floor=journal.db.execute('SELECT COALESCE(MAX(id),0) FROM operations').fetchone()[0]
            plan.execute("INSERT OR REPLACE INTO run VALUES('journal_floor',?)",(str(floor),))
            plan.execute("UPDATE run SET value='applying' WHERE key='status'");plan.commit()
        elif resume and status==('applying',):
            floor=plan.execute("SELECT value FROM run WHERE key='journal_floor'").fetchone()
            if floor is None:raise ValueError('Plan vechi întrerupt: verifică jurnalul manual; reluare automată indisponibilă')
            reconcile_plan(plan,journal,ctx,int(floor[0]))
        else:
            raise ValueError('Plan incomplet sau deja aplicat')
        total=plan.execute("SELECT COUNT(*) FROM moves WHERE status='planned'").fetchone()[0]
        for (family,) in plan.execute("SELECT DISTINCT family FROM moves WHERE status='planned' ORDER BY family"):
            ctx.check()
            # Check every family member before starting any move in that family.
            conflict=None
            for src,dst,ident,status,content_hash in plan.execute("SELECT src,dst,ident,status,content_hash FROM moves WHERE family=? AND status IN ('planned','moved')",(family,)):
                ctx.check()
                try:
                    current=src if status=='planned' else dst
                    before=identity(current)
                    if status=='planned' and (before!=json.loads(ident) or occupied(dst)):
                        raise ValueError('Sursă schimbată sau destinație ocupată')
                    if not content_hash or digest(current,ctx)!=content_hash or identity(current)!=before:
                        raise ValueError('Conținut diferit față de analiză; grup păstrat')
                except (OSError,ValueError) as e:
                    conflict=str(e);break
            if conflict:
                cur=plan.execute("UPDATE moves SET status='held',error=? WHERE family=? AND status='planned'",(conflict,family));done+=cur.rowcount
                plan.commit();ctx.progress(done,total,'Aplicare plan · conflict, grup păstrat');continue
            for item,src,dst,ident,category in plan.execute("SELECT id,src,dst,ident,category FROM moves WHERE family=? AND status='planned' ORDER BY id",(family,)):
                ctx.check()
                try:
                    op=journal.move(src,dst,ctx,kind='duplicate-'+category,expected=json.loads(ident))
                    plan.execute("UPDATE moves SET status='moved',operation=? WHERE id=?",(op,item))
                except (OSError,ValueError) as e:
                    plan.execute("UPDATE moves SET status='held',error=? WHERE id=?",(str(e),item))
                    # Stop the remainder of this family after an unexpected race.
                    cur=plan.execute("UPDATE moves SET status='held',error='Verificare manuală necesară' WHERE family=? AND status='planned'",(family,))
                    done+=1+cur.rowcount
                    plan.commit();ctx.progress(done,total,'Aplicare plan · conflict');break
                done+=1;plan.commit()
                ctx.progress(done,total,'Aplicare plan · jurnal Undo')
        plan.execute("UPDATE run SET value='finished' WHERE key='status'");plan.commit()


def full_duplicates(root,state,kind,level,recursive,ctx,*,apply=True):
    if level not in LEVELS or kind not in ('photo','video'):raise ValueError('Mod necunoscut')
    tool_paths=(find_tool('ffmpeg'),find_tool('ffprobe'))
    root=Path(root).absolute();state=Path(state);state.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='duplicate-plan-',suffix='.sqlite3',dir=state);os.close(fd)
    plan=sqlite3.connect(name)
    try:
        plan.execute('PRAGMA cache_size=-8192');plan.execute('PRAGMA temp_store=FILE')
        with Catalog(state) as index,optional_cache(state,tool_paths) as cache:
            total=index.scan(root,ctx,recursive,kind)
            sampling_stats={'batch':0,'fallback':0,'independent':0}
            analyze_index(index,kind,level,ctx,total,cache,sampling_stats)
            plan_moves(index,plan,root,kind,ctx)
            plan.executemany('INSERT INTO run VALUES(?,?)',[(f'sampling_{k}',str(v)) for k,v in sampling_stats.items()])
            if cache:
                plan.executemany('INSERT INTO run VALUES(?,?)',[('cache_hits',str(cache.hits)),('cache_misses',str(cache.misses))])
        plan.execute("INSERT INTO run VALUES('level',?)",(level,));plan.commit()
        if apply:apply_plan(plan,state,ctx)
        return report_plan(plan,name,apply)
    finally:
        plan.close()


def report_plan(plan,name,apply=True):
    report=available(Path(name).with_suffix('.csv'))
    try:
        with report.open('x',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['original','destinație','categorie','stare','eroare','operațiune Undo'])
            writer.writerows(plan.execute('SELECT src,dst,category,status,error,operation FROM moves ORDER BY id'))
        candidates_report=available(report.with_name(report.stem+'-candidates.csv'))
        with candidates_report.open('x',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['sursă','candidat','confirmare vizuală','dovadă'])
            columns={row[1] for row in plan.execute('PRAGMA table_info(candidates)')}
            writer.writerows(plan.execute('SELECT source,candidate,strong,'+('evidence' if 'evidence' in columns else "''")+' FROM candidates'))
        report_note=f' Rapoarte CSV: {report} | {candidates_report}'
    except (OSError,sqlite3.Error) as e:
        report_note=f' Raport CSV indisponibil ({e}); planul SQLite rămâne.'
    counts=dict(plan.execute('SELECT category,COUNT(*) FROM moves WHERE status=? GROUP BY category',('moved' if apply else 'planned',)))
    held=plan.execute("SELECT COUNT(*) FROM moves WHERE status='held'").fetchone()[0]
    errors=plan.execute('SELECT COUNT(*) FROM scan_errors').fetchone()[0]
    cache_stats=dict(plan.execute("SELECT key,value FROM run WHERE key IN ('cache_hits','cache_misses')"))
    cache_note=f" Cache vizual: {cache_stats.get('cache_hits','0')} reutilizate, {cache_stats.get('cache_misses','0')} noi." if cache_stats else ''
    manual=plan.execute("SELECT COUNT(*) FROM candidates WHERE evidence LIKE 'manual:%'").fetchone()[0] if 'evidence' in {r[1] for r in plan.execute('PRAGMA table_info(candidates)')} else 0
    return (('' if apply else 'Plan propus (fără mutări): ')+f"Exacte: {counts.get('exact',0)}; posibile: {counts.get('possible',0)}; probabile: {counts.get('probable',0)}; perechi de revizuit: {manual}; "
            f"{'redenumite' if apply else 'redenumiri propuse'}: {counts.get('unique',0)}; goale: {counts.get('empty',0)}; deteriorate: {counts.get('damaged',0)}; "
            f"nemodificate/neconfirmate: {held}; erori scanare: {errors}. Plan și rezultate: {name}." + cache_note + report_note)


def resume_duplicate_plan(path,state,ctx):
    """Apply a saved dry-run plan or resume an interrupted current-version plan.

    The user must explicitly select an application-generated plan in the state
    directory. Never resume arbitrary databases or reapply finished plans.
    """
    state=Path(state).absolute();path=Path(path).absolute()
    if (path.parent.resolve()!=state.resolve() or path.is_symlink() or
        not path.name.startswith('duplicate-plan-') or path.suffix!='.sqlite3' or not path.is_file()):
        raise ValueError('Selectează un plan SQLite creat de aplicație din directorul de stare')
    plan=sqlite3.connect(path)
    try:
        plan.execute('PRAGMA cache_size=-8192');plan.execute('PRAGMA temp_store=FILE')
        info=dict(plan.execute('SELECT key,value FROM run'))
        if info.get('status') not in ('ready','applying') or info.get('kind') not in ('photo','video'):
            raise ValueError('Plan incomplet sau deja finalizat')
        root=Path(info['root'])
        if not root.is_absolute() or not root.is_dir():raise ValueError('Folderul sursă nu este disponibil')
        root=Path(os.path.abspath(root))
        for src,dst,ident,category in plan.execute("SELECT src,dst,ident,category FROM moves WHERE status IN ('planned','moved')"):
            ctx.check()
            source=Path(src);destination=Path(dst)
            if (not source.is_absolute() or not destination.is_absolute() or
                source==destination or not Path(os.path.abspath(source)).is_relative_to(root) or
                not Path(os.path.abspath(destination)).is_relative_to(root) or
                category not in ('unique','exact','probable','possible','empty','damaged') or len(json.loads(ident))!=4):
                raise ValueError('Plan invalid: cale sau identitate în afara sursei')
        apply_plan(plan,state,ctx,resume=True)
        return report_plan(plan,path)
    finally:
        plan.close()
