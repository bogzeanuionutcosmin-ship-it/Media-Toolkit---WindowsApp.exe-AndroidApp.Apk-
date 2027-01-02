"""Parallel read-only preparation, serialized matching and journaled placement."""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from dataclasses import dataclass,replace
from pathlib import Path
from threading import local,Event
import hashlib,math,tempfile,shutil,os
from time import monotonic
from .video_memory import memory_path,stable_path,lookup,recall,remember
from .decode_session import Throughput
from .resources import available_memory
from threading import Lock
from .catalog import Catalog
from .scan_report import Report
from .failure_memory import FailureMemory,CachedFailure
from .compare_memory import PairMemory
from .fast_metadata import video_info
from .duplicates import existing_number,letters
from .files import Journal,identity,direct_directory_identity
from .engine import probe,ffmpeg,MediaError,run_tool
from .jobs import Cancelled
from .duplicate_checks import windows
from .visual_transforms import sample


@dataclass
class Entry:
    path:Path
    before:list
    key:str
    rank:tuple
    data:object=None
    group:object=None
    origin:float=0.
    profiles:object=None


move_lock=Lock()


def video_labels(items,ctx):
    from .visual_quality import winner
    quality=winner(items,ctx)
    longest=max(items,key=lambda e:e.rank[0])
    if longest.rank[0]-quality.rank[0]<=.5:longest=quality
    identical=len({e.key for e in items})==1 and quality.key
    if identical and len(items)>1:longest=next(e for e in items if e is not quality)
    rest=(label for i in range(2,len(items)+3) if (label:=letters(i))!='ab')
    others=sorted((e for e in items if e is not quality and e is not longest),
                  key=lambda e:getattr(e,'quality_score',0),reverse=True)
    remaining={id(e):next(rest) for e in others}
    labels=[]
    for entry in items:
        label=('a' if entry is quality else '')+('b' if entry is longest else '')
        labels.append(label or remaining[id(entry)])
    return labels


class Groups:
    def __init__(self,index,root,state,kind,ctx):
        self.root,self.state,self.ctx=root,state,ctx
        ctx.quality_cache=Path(state)/'quality-v4'
        self.prefix='Video' if kind=='video' else 'Foto'
        self.number=existing_number(index,root,self.prefix,ctx)
        self.moved=self.found=0

    def pair(self,a,b,folder):
        self.ctx.check()
        if identity(a.path)!=a.before or identity(b.path)!=b.before:
            raise ValueError('Exemplar schimbat')
        if a.group:
            group=a.group
            best=group[0]
            if identity(best.path)!=best.before:raise ValueError('Original schimbat')
            base=best.path.with_name(best.path.stem.rsplit('_',1)[0])
        else:
            self.number+=1
            base=self.root/folder/f'{self.prefix}{self.number}'
            group=[]
        with move_lock,Journal(self.state/'journal.sqlite3') as journal:
            def place(entry,suffix):
                dest=base.with_name(base.name+'_'+suffix+entry.path.suffix)
                journal.move(entry.path,dest,self.ctx,expected=entry.before)
                if entry.group is None:self.moved+=1
                entry.path=dest
                entry.before=identity(dest)
                entry.group=group
            if self.prefix=='Video':
                import uuid
                members=[*group,b] if group else [a,b]
                changes=[]
                for entry,label in zip(members,video_labels(members,self.ctx)):
                    dest=base.with_name(base.name+'_'+label+entry.path.suffix)
                    if dest!=entry.path:
                        if identity(entry.path)!=entry.before:raise ValueError('Membru schimbat')
                        if os.path.lexists(dest) and all(x.path!=dest for x in group):
                            raise FileExistsError(dest)
                        changes.append((entry,label))
                for entry,label in changes:
                    if entry.group is not None:
                        place(entry,'temp'+uuid.uuid4().hex)
                for entry,label in sorted(changes,key=lambda pair:pair[0].group is None):
                    place(entry,label)
                group[:]=members
                self.found+=1
                return
            if not group:
                if b.rank>a.rank:a,b=b,a
                place(a,'a')
                group.append(a)
            if b.rank>group[0].rank:
                place(group[0],letters(len(group)))
                place(b,'a')
                group.insert(0,b)
            else:
                place(b,letters(len(group)))
                group.append(b)
            self.found+=1


class Reader:
    def __init__(self,ctx,stop,limit):
        self.ctx,self.stop,self.limit=ctx,stop,limit
    @property
    def profile(self):
        p=self.ctx.profile
        n=max(1,(os.cpu_count() or 2)//max(1,self.limit()))
        return replace(p,threads=min(n,p.threads) if p.name=='Maxim' else min(n,max(1,p.threads//2)))
    def check(self):
        if self.stop.is_set():raise Cancelled()
        self.ctx.check()


def rapid_windows(duration):
    if duration<=18:
        yield 0,math.ceil(duration)
        return
    yield 0,8
    divisions=min(16,2*math.ceil(duration/600))
    for i in range(1,divisions):
        yield round(duration*i/divisions)-3,6
    yield math.ceil(duration)-6,6


def via_mp4(path,before,key,size,speed,mode,ctx,update,cause):
    with tempfile.TemporaryDirectory(prefix='mt-probe-') as tmp:
        dest=Path(tmp)/'check.mp4'
        if shutil.disk_usage(tmp).free<size+512*1024**2:raise MediaError(f'{cause} · spațiu insuficient pentru copia MP4')
        try:
            update(11,'copiere fluxuri MP4')
            ffmpeg(['-xerror','-i',path,'-map','0','-c','copy','-movflags','+faststart',dest],ctx,timeout=600)
            update(12,'verific SHA-256 și decodarea MP4')
            from .thumbnail_repair import same_streams
            if not same_streams(path,dest,ctx):raise MediaError('Fluxuri diferite')
            meta=probe(dest,ctx)
            duration=meta['duration']
            if not duration or not math.isfinite(duration) or duration<=0:raise MediaError('Durată absentă')
            ffmpeg(['-xerror','-err_detect','explode','-i',dest,'-map','0:V','-map','0:a?','-f','null','-'],ctx,timeout=3600)
            profiles={} if mode=='Totală' else None
            data=film(dest,duration,speed,mode=='Totală',ctx,update,profiles=profiles)
            return Entry(path,before,key,(duration,meta['width']*meta['height'],meta['fps'] or 0,size/duration),data,profiles=profiles)
        except MediaError as err:
            raise MediaError(f'{cause} · Copie MP4 refuzată: {err}') from err


def film(path,duration,speed,total,ctx,update,cache=None,small=False,profiles=None):
    rate={'Rapid':1,'Mediu':2,'Lent':4}[speed]
    if total and profiles is not None:
        from .full_sampling import full_profiles
        streams=full_profiles(path,duration,ctx,update,cache)
        stream=streams.pop(rate);profiles.update(streams)
        return stream
    parts=([(start,min(60,math.ceil(duration-start))) for start in range(0,math.ceil(duration),60)]
           if total else list(rapid_windows(duration) if speed=='Rapid' else windows(duration)))
    stream=tempfile.TemporaryFile()
    session=None
    if small and len(parts)>1 and path.suffix.lower() in ('.mp4','.m4v','.mov'):
        try:
            from .decode_session import Session
            session=Session(path,ctx)
        except Cancelled:raise
        except Exception:pass
    try:
        # Fixed records keep RAM bounded even for hours of footage.
        for n,(start,length) in enumerate(parts):
            update(10+int(84*n/len(parts)),f'{start}s / {duration:.0f}s')
            def decode(at,tolerant=False):
                options=['-v','fatal','-fflags','+discardcorrupt','-err_detect','ignore_err'] if tolerant else []
                return ffmpeg([*options,'-ss',str(at),'-i',path,'-map','0:V:0','-t',str(length),
                    '-vf',f'fps={rate},scale=27:27:flags=area,format=rgb24','-an','-threads','1',
                    '-f','rawvideo','-'],ctx,timeout=240)
            raw=None
            if cache and start<3600:
                from .window_store import read_window,write_window
                raw=read_window(cache,start,length,rate)
                if raw:update(10+int(84*n/len(parts)),f'{start}s · fereastră din memorie')
            if raw is None and session:
                try:
                    decoded=session.read(start,length,rate,[r for r in (1,2) if r<rate] if cache and start<3600 else ())
                    raw=decoded[rate]
                    if cache and start<3600:
                        for r,chunk in decoded.items():write_window(cache,start,length,r,chunk)
                except Cancelled:raise
                except Exception:
                    session.close()
                    session=None
            try:
                if raw is None:
                    raw=decode(start)
                    if cache and start<3600 and len(raw)==2187*length*rate:write_window(cache,start,length,rate,raw)
            except MediaError as exc:
                if total or not any(token in str(exc).lower() for token in
                    ('decoder','decoding','invalid data','limita diagnosticelor','header damaged','no frame','reference count')):raise
                update(10+int(84*n/len(parts)),f'reîncerc decodarea la {start}s')
                raw=decode(start,True)
            if len(raw)<2187 and start and not total:
                earlier=max(0,start-12)
                update(10+int(84*n/len(parts)),f'caut cadre lizibile la {earlier}s')
                retry=decode(earlier,True)
                if len(retry)>=2187:
                    start,raw=earlier,retry
            if len(raw)<2187:
                # The last fraction of a second may yield no fps-filtered frame.
                raw=ffmpeg(['-ss',str(start),'-i',path,'-map','0:V:0','-frames:v','1',
                    '-vf','scale=27:27:flags=area,format=rgb24','-an','-threads','1',
                    '-f','rawvideo','-'],ctx,timeout=60)
                if len(raw)<2187:raise MediaError(f'Segment nedecodat la {start}s din {duration:.1f}s')
            for i in range(len(raw)//2187):
                ctx.check()
                frame=sample(0,raw[i*2187:(i+1)*2187])
                if frame:
                    _,h,m,sp,rgb=frame
                    colors=rgb[::81]+rgb[1::81]+rgb[2::81]
                    stream.write((start*rate+i).to_bytes(8,'little')+h.to_bytes(16,'little')+bytes((m,sp))+colors)
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
    finally:
        if session:session.close()


def confirm_sequence(current,previous,shift,rate,ctx):
    # Verify the same offset throughout the shorter clip, including unsampled gaps.
    offset=shift/rate
    start=max(0.,offset)
    stop=min(current.rank[0],previous.rank[0]+offset)
    shorter=min(current.rank[0],previous.rank[0])
    if stop-start<max(3.,shorter*.75):return False
    from .frame_reader import FrameReader
    with FrameReader(ctx) as reader:
        def frame(entry,t):
            raw=reader.read(entry,t,27,27)
            return sample(t,raw) if len(raw)==2187 else None
        hits=0
        for i,fraction in enumerate((.5,.75,.3,.9,.6)):
            t=start+(stop-start)*fraction
            x,y=frame(current,t),frame(previous,t-offset)
            if x and y and (x[1]^y[1]).bit_count()<=12 and sum(abs(a-b) for a,b in zip(x[4],y[4]))<=10*2187:
                hits+=1
            if hits+4-i<4:return False
        return hits>=4


def match_film(db,item,stream,speed,ctx,tick=lambda:None,verify=None):
    rate={'Rapid':1,'Mediu':2,'Lent':4}[speed]
    votes={}
    rejected=set()
    match=None
    insert=[]
    while raw:=stream.read(107):
        ctx.check()
        tick()
        pos=int.from_bytes(raw[:8],'little')
        h=int.from_bytes(raw[8:24],'little')
        keys=[(i<<24)|((h>>(i*32))&0xffffff) for i in range(4)]
        for other,t,v in (() if match else db.execute('SELECT DISTINCT id,t,v FROM anchors WHERE k IN (?,?,?,?) AND id!=? LIMIT 128',(*keys,item))):
            if (h^int.from_bytes(v[:16],'little')).bit_count()>8:continue
            if sum(abs(x-y) for x,y in zip(raw[26:],v[18:]))>8*81:continue
            key=(other,pos-t)
            if key in rejected:continue
            if len(votes)>100000 and key not in votes:continue
            seen=votes.setdefault(key,[])
            if all((h^prev).bit_count()>=8 for _,prev in seen):
                seen.append((pos,h))
                if len(seen)>=4 and pos-seen[0][0]>=3*rate:
                    if verify and not verify(other,pos-t,rate):
                        rejected.add(key)
                        continue
                    match=other
                    break
        insert.extend((k,item,pos,raw[8:]) for k in keys)
        if len(insert)>=1024:
            db.executemany('INSERT INTO anchors VALUES(?,?,?,?)',insert)
            insert.clear()
    db.executemany('INSERT INTO anchors VALUES(?,?,?,?)',insert)
    return match


def scan(root,state,kind,mode,speed,limit,ctx,faces=True):
    root=Path(root).absolute()
    state=Path(state)
    direct_directory_identity(root)
    exact=mode=='Exacte'
    photo=kind=='photo'
    thread=local()
    if photo and not exact:
        from .photo_search import Faces,Vectors,cv2,scene,local_features,same_view,read_image
        scenes,people=Vectors(),Vectors()
    stop=Event()
    adaptive=Throughput(monotonic())
    def chosen():return limit() or adaptive.level
    reader=Reader(ctx,stop,chosen)
    state.mkdir(parents=True,exist_ok=True)
    memory=state/'video-memory-v1'
    error_memory=FailureMemory(state)
    failure_targets={}
    source_identities={}
    remembered_errors=set()
    if not photo and not exact:memory.mkdir(exist_ok=True)
    with Catalog(state) as index,tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',prefix='duplicate-errors-',suffix='.txt',dir=state,delete=False) as log:
        report=Report(log,root,kind,mode,speed,chosen)
        total=index.scan(root,ctx,recursive=getattr(ctx,'recursive_scan',False),kind=kind)
        db=index.db
        # Disposable catalog only. Avoid flushing a rollback journal per clip.
        db.executescript('PRAGMA journal_mode=MEMORY;PRAGMA cache_size=-98304;'
                         'CREATE TABLE anchors(k INTEGER,id INTEGER,t INTEGER,v BLOB);'
                         'CREATE INDEX lookup ON anchors(k);CREATE TABLE features(id INTEGER PRIMARY KEY,data BLOB);')
        preview=getattr(ctx,'preview_only',False)
        if preview:
            log.write('Simulare fără mutări · perechi identificate\n')
            log.flush()
        groups=Groups(index,root,state,kind,ctx)
        sizes={r[0] for r in db.execute('SELECT size FROM media GROUP BY size HAVING COUNT(*)>1')}
        entries={};hashes={};active={};pending={}
        done=0
        match_seconds=0.
        damaged=0
        failed_sources={}
        reused=set()
        last_tick=0.
        errors=db.execute('SELECT COUNT(*) FROM errors').fetchone()[0]
        for path,error in db.execute('SELECT path,error FROM errors'):report.record(path,'Inventar',error)
        log.flush()
        from threading import Semaphore
        probes=Semaphore(2)
        def prepare(row):
            try:return inspect_row(row)
            except MediaError as exc:
                if not photo and any(word in str(exc).lower() for word in ('moov atom not found','invalid data','segment nedecodat','header damaged','decoding error','no frame!','invalid nal','packet corrupt','partial file','reference count overflow')):
                    failed_sources[row[0]]=True
                raise

        recovering=set()
        def remember_all(path,before,rank,data,profiles):
            if shutil.disk_usage(memory).free<1024**3:return
            remember(stable_path(memory,path,before,mode,speed),rank,data,reader)
            for rate,stream in (profiles or {}).items():
                pace={1:'Rapid',2:'Mediu',4:'Lent'}[rate]
                remember(stable_path(memory,path,before,'Totală',pace),rank,stream,reader)

        def recover(row,path,before,key,size,update,exc):
            recovering.add(row[0])
            try:
                entry=via_mp4(path,before,key,size,speed,mode,reader,update,exc)
                try:
                    if identity(path)!=before:raise ValueError('Sursă schimbată la recuperare')
                    remember_all(path,before,entry.rank,entry.data,entry.profiles)
                    return entry
                except BaseException:
                    entry.data.close()
                    raise
                finally:
                    for stream in (entry.profiles or {}).values():stream.close()
                    entry.profiles=None
            finally:recovering.discard(row[0])

        def inspect_row(row):
            item,name,size,mtime,_,_=row
            path=Path(name)
            def update(percent,stage):active[item]=(percent,path.name+' · '+stage)
            update(0,'verific')
            before=identity(path)
            source_identities[item]=before
            if not photo and before[2:]==[size,mtime] and not size:
                failed_sources[item]=True
                raise ValueError('Fișier gol')
            if before[2:]!=[size,mtime] or not size:raise ValueError('Gol sau schimbat')
            if exact and size not in sizes:return None
            key=None
            if size in sizes:
                digest=hashlib.sha256()
                with path.open('rb') as f:
                    while block:=f.read(1024*1024):
                        reader.check()
                        digest.update(block)
                        update(int((99 if exact else 9)*f.tell()/size),'SHA-256')
                key=digest.hexdigest()
            if exact:return Entry(path,before,key,(size,))
            if not photo:
                update(8,'verific memoria')
                target,cached,reason=lookup(memory,path,before,mode,speed,reader)
                if cached:
                    reused.add(item)
                    update(94,reason+' · din memorie · așteaptă compararea')
                    return Entry(path,before,key,*cached)
                failure_target=error_memory.target(target,[path.suffix.lower(),reader.profile.threads,getattr(ctx,'multi_rate',False)])
                failure_targets[item]=(failure_target,before)
                if not getattr(ctx,'retry_errors',True):
                    previous_error=error_memory.recall(failure_target)
                    if previous_error:
                        update(8,'eroare memorată · mesajul original este în jurnal')
                        raise previous_error
            update(10,'metadate')
            if photo:
                meta=probe(path,reader)
            else:
                try:
                    meta=video_info(path,reader,probes,update)
                except MediaError as exc:
                    if 'invalid data' not in str(exc).lower() or 'moov atom not found' in str(exc).lower():raise
                    return recover(row,path,before,key,size,update,exc)
            pixels=(meta['width'] or 0)*(meta['height'] or 0)
            if photo:
                update(30,'imagine')
                img=read_image(path,reader)
                update(60,'scenă și chipuri')
                if not hasattr(thread,'orb'):
                    thread.orb=cv2.ORB_create(nfeatures={'Rapid':160,'Mediu':300,'Lent':600}[speed])
                    thread.model=Faces() if faces else None
                data=(scene(img),local_features(thread.orb,img),thread.model.vectors(img,reader) if faces else [])
                return Entry(path,before,key,(pixels,size),data)
            duration=meta['duration']
            if not duration and meta['fps'] and path.suffix.lower()=='.m1v':
                frames=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-count_frames',
                    '-select_streams','v:0','-show_entries','stream=nb_read_frames','-of','csv=p=0',path],reader,timeout=600)
                duration=int(frames.strip())/meta['fps']
            if not duration or not math.isfinite(duration) or duration<=0:raise ValueError('Durată necunoscută')
            cache=stable_path(memory,path,before,'windows-v1','shared') if shutil.disk_usage(memory).free>2*1024**3 else None
            multi=getattr(ctx,'multi_rate',False) and speed!='Rapid'
            profiles={} if mode=='Totală' else None
            try:data=film(path,duration,speed,mode=='Totală',reader,update,cache,
                          0<pixels and ((pixels<=320*240 and speed=='Rapid' and mode=='Parțială') or multi),profiles=profiles)
            except MediaError as exc:
                if not any(s in str(exc).lower() for s in ('segment nedecodat','invalid data','header damaged','decoding error')):raise
                return recover(row,path,before,key,size,update,exc)
            rank=(duration,pixels,meta['fps'] or 0,size/duration)
            try:
                if identity(path)!=before:raise ValueError('Fișier schimbat la analiză')
                remember_all(path,before,rank,data,profiles)
                update(94,'pregătit · așteaptă compararea')
                return Entry(path,before,key,rank,data)
            except BaseException:
                data.close()
                raise
            finally:
                for stream in (profiles or {}).values():stream.close()

        def accept(item,e):
            if identity(e.path)!=e.before:raise ValueError('Sursă schimbată')
            other=hashes.get(e.key)
            folder='Duplicate exacte'
            if other is None and not exact:
                if shutil.disk_usage(state).free<512*1024*1024:raise RuntimeError('Spațiu insuficient pentru index')
                if photo:
                    folder='Duplicate probabile'
                    vector,features,portraits=e.data
                    for face in portraits:
                        hits=people.nearest(face,.47,ctx)
                        if hits:
                            other=hits[0][1]
                            break
                    if other is None:
                        for score,i in scenes.nearest(vector,.48,ctx):
                            if score>=.89 or same_view(features,db.execute('SELECT data FROM features WHERE id=?',(i,)).fetchone()[0]):
                                other=i
                                break
                    db.execute('INSERT INTO features VALUES(?,?)',(item,features))
                    scenes.add(item,vector)
                    for face in portraits:people.add(item,face)
                else:
                    folder='Duplicate posibile'
                    def verify(candidate,shift,rate):
                        prior=entries[candidate]
                        def check(previous,delta):
                            active[item]=(95,e.path.name+' · confirmare secvențe')
                            saved=pairs.get(e,previous,delta,rate)
                            if saved is not None:return saved
                            result=confirm_sequence(e,previous,delta,rate,ctx)
                            pairs.put(e,previous,delta,rate,result)
                            return result
                        if not check(prior,shift):return False
                        e.origin=prior.origin-shift/rate
                        leader=max(prior.group or [prior],key=lambda member:member.rank)
                        return leader is prior or check(leader,round((leader.origin-e.origin)*rate))
                    other=match_film(db,item,e.data,speed,ctx,heartbeat,verify)
                db.commit()
            entries[item]=e
            if e.key:hashes.setdefault(e.key,item)
            if other is not None:
                if not photo and e.key and entries[other].key==e.key:e.origin=entries[other].origin
                if preview:
                    prior=entries[other]
                    members=prior.group or [prior]
                    members.append(e)
                    prior.group=e.group=members
                    groups.found+=1
                    log.write(f'\n{folder} · {prior.path} ↔ {e.path}\n')
                    log.flush()
                else:groups.pair(entries[other],e,folder)

        def status(force=False):
            rows=list(active.values())
            ctx.file_rows=tuple(rows)
            ctx.file_percent=rows[0][0] if rows else 100
            auto=f' · Auto {adaptive.level}' if not limit() else ''
            extra=f' · Perechi cache {pairs.hits} · Calitate cache {getattr(ctx,"quality_hits",0)}' if pairs else ''
            ctx.progress(done,total,f'Analizate {done}/{total} · Rămase {total-done} · Duplicate {groups.found} · Mutate {groups.moved} · Erori {errors} · Erori memorate {len(remembered_errors)} · Din memorie {len(reused)} · Active {len(rows)}'+extra+auto,force=force)
        rows=iter(index.rows(kind))
        pairs=PairMemory(state) if not photo and not exact else None
        pool=ThreadPoolExecutor(max_workers=8)
        more=True
        def fill():
            nonlocal more
            requested=limit() or adaptive.choose(monotonic(),{'Economic':2,'Echilibrat':4}.get(ctx.profile.name,8))
            if not limit() and recovering and not photo and not exact:
                # One extra inventory/cache reader per blocked MP4 verification.
                ceiling={'Economic':2,'Echilibrat':4}.get(ctx.profile.name,8)
                requested=min(ceiling,requested+len(recovering))
            requested=max(1,min(8,requested))
            if requested>4:
                free=available_memory()
                if free is not None and free<2*1024**3:requested=4
            while more and len(pending)<requested:
                row=next(rows,None)
                if row is None:more=False;break
                pending[pool.submit(prepare,row)]=row
        def heartbeat():
            nonlocal last_tick
            now=monotonic()
            if now-last_tick>.4:
                last_tick=now
                fill()
                status()
        try:
            more=True
            while more or pending:
                ctx.check()
                fill()
                status()
                if not pending:break
                for future in wait(pending,timeout=.15,return_when=FIRST_COMPLETED).done:
                    row=pending.pop(future)
                    item=row[0]
                    fill()
                    e=None
                    try:
                        e=future.result()
                        if e:
                            error_memory.forget(failure_targets.get(item,(None,None))[0])
                            if not limit() and item not in reused:
                                adaptive.observe(min(60,e.rank[0]) if not photo and not exact else 1)
                            active[item]=(95,e.path.name+' · comparare')
                            status()
                            started_match=monotonic()
                            try:accept(item,e)
                            finally:match_seconds+=monotonic()-started_match
                    except (MediaError,ValueError,OSError) as exc:
                        errors+=1
                        stage=active.get(item,(0,'pregătire'))[1]
                        if isinstance(exc,CachedFailure):
                            remembered_errors.add(item)
                            from datetime import datetime
                            stage+=f' · diagnostic memorat la {datetime.fromtimestamp(exc.created):%Y-%m-%d %H:%M:%S}'
                        elif e is None and item in failure_targets:
                            try:
                                target,expected=failure_targets[item]
                                if identity(Path(row[1]))==expected:error_memory.remember(target,exc)
                            except (OSError,ValueError):pass
                        failed=failed_sources.pop(item,False)
                        from .media_health import unreadable_media
                        review=e is None and getattr(ctx,'quarantine_unreadable',False) and unreadable_media(exc)
                        if (failed or review) and not preview:
                            from .media_health import structural_damage
                            from .files import available
                            src=Path(row[1])
                            try:
                                current=identity(src)
                                if current==source_identities.get(item) and current[2:]==list(row[2:4]) and src.parent.name.casefold()!='corupte':
                                    proof=structural_damage(src,current)
                                    if proof or review:
                                        dest=available(root/'Corupte'/src.name)
                                        with move_lock,Journal(state/'journal.sqlite3') as journal:
                                            journal.move(src,dest,ctx,kind='corrupt-confirmed' if proof else 'media-unreadable',expected=current)
                                        damaged+=1
                                        stage+=f' · {proof or "Media neprocesabilă; corupție neconfirmată"} · mutat în {dest}'
                            except (OSError,ValueError,RuntimeError,MediaError) as problem:
                                stage+=f' · carantină neconfirmată {problem}'
                        report.record(row[1],stage,exc)
                        if isinstance(exc,OSError) and exc.errno==28:raise
                    finally:
                        if e:
                            if hasattr(e.data,'close'):e.data.close()
                            e.data=None
                        active.pop(item,None)
                        failure_targets.pop(item,None)
                        source_identities.pop(item,None)
                    done+=1
            status(True)
            report.finish('Finalizat',done,total)
            label='Simulare · ' if preview else ''
            return label+f'Analizate {done} · Duplicate {groups.found} · Fișiere mutate {groups.moved} · Corupte {damaged} · Erori {errors} · Erori memorate {len(remembered_errors)} · Din memorie {len(reused)} · Jurnal {log.name}'
        except Cancelled:
            report.finish('Anulat',done,total)
            raise
        except Exception as exc:
            report.record(root,'Oprire analiză',exc)
            report.finish('Întrerupt',done,total)
            raise
        finally:
            if pairs:pairs.close()
            log.write(f'\nComparare/confirmare/calitate: {match_seconds:.3f}s; din acestea citire cadre: {getattr(ctx,"frame_seconds",0):.3f}s; perechi reutilizate: {pairs.hits if pairs else 0}; măsurători calitate reutilizate: {getattr(ctx,"quality_hits",0)}\n')
            log.flush()
            stop.set()
            pool.shutdown(wait=True,cancel_futures=True)
            for future in pending:
                if not future.cancelled() and not future.exception():
                    data=getattr(future.result(),'data',None)
                    if hasattr(data,'close'):data.close()
