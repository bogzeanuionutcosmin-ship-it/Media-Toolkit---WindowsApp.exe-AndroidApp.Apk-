"""Frame-indexed, read-only-source video cuts with bounded RAM and staged output.

Frame positions are zero-based, end-exclusive. Seconds are relative to the
first decoded video frame, not an assumed constant frame rate.
"""
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from contextlib import closing
import csv
import json
import math
import os
import sqlite3
import subprocess
import tempfile
from time import monotonic, sleep

from .catalog import Catalog
from .converter import direct_directory, disk_guard, inspect
from .engine import ffmpeg, run_tool, find_tool, stop_process, MediaError
from .files import available, identity, publish_file
from .jobs import Cancelled
from .playback import WIDTH, HEIGHT, PPM_HEADER, FRAME_BYTES


@dataclass
class FrameIndex:
    source: Path
    before: list
    temp: tempfile.TemporaryDirectory
    video: int
    audio: tuple
    time_base: Fraction
    first: int
    end: int
    count: int
    origin: float

    @property
    def path(self): return Path(self.temp.name)/'frames.sqlite3'
    @property
    def duration(self): return float((self.end-self.first)*self.time_base)
    def check(self):
        if identity(self.source)!=self.before:raise MediaError('Sursa s-a schimbat; reîncarcă indexul de cadre')
    def pts(self,n):
        if n==self.count:return self.end
        if not isinstance(n,int) or not 0<=n<self.count:raise ValueError('Număr de cadru invalid')
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT pts FROM frames WHERE n=?',(n,)).fetchone()[0]
    def seconds(self,n):return float((self.pts(n)-self.first)*self.time_base)
    def frame_at(self,t):
        t=float(t)
        if not math.isfinite(t) or not 0<=t<=self.duration+.000001:raise ValueError('Timp în afara clipului')
        # Decimal seconds rounded only at the source time-base tick.
        target=self.first+math.ceil(t/float(self.time_base)-1e-7)
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute('SELECT n FROM frames WHERE pts>=? ORDER BY pts LIMIT 1',(target,)).fetchone()
        return row[0] if row else self.count
    def seek_args(self,n):
        # Seek slightly before the preceding keyframe, preserve original PTS.
        # Fallback to no seek for containers where accurate seek is unavailable.
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute('SELECT pts FROM frames WHERE n<=? AND keyframe=1 ORDER BY n DESC LIMIT 1',(n,)).fetchone()
        if not row:return []
        seconds=float(row[0]*self.time_base)-self.origin-.25
        return ['-ss',f'{seconds:.6f}'] if seconds>0 else []
    def close(self):self.temp.cleanup()


def _frame_dump(source,video,folder,ctx):
    """Spool ffprobe's line records to disk, not a JSON list in RAM."""
    dump=Path(folder)/'probe.txt';guard=disk_guard(folder)
    args=[find_tool('ffprobe'),'-v','error','-threads',str(ctx.profile.threads),'-protocol_whitelist','file,pipe',
          '-select_streams',str(video),'-show_frames','-show_entries','frame=best_effort_timestamp,key_frame,duration,pkt_duration',
          '-of','compact=p=0:nk=0','-i',str(source)]
    flags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name=='nt' else 0
    with dump.open('wb') as out,tempfile.TemporaryFile() as err:
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=out,stderr=err,creationflags=flags)
        try:
            while p.poll() is None:
                ctx.check();guard()
                if os.fstat(err.fileno()).st_size>256*1024:raise MediaError('Prea multe erori de decodare')
                ctx.progress(os.fstat(out.fileno()).st_size//1024,None,'Indexare cadre (KiB metadate temporare)')
                sleep(.07)
            if p.returncode or os.fstat(err.fileno()).st_size:
                err.seek(0,2);size=err.tell();err.seek(max(0,size-2048))
                raise MediaError('Indexare nesigură: '+err.read(2048).decode('utf-8','replace'))
        finally:stop_process(p)
    return dump


def make_index(source,ctx,state=None):
    source=Path(source).absolute();before=identity(source)
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-show_entries',
        'stream=index,codec_type,time_base,start_time,duration:stream_disposition=attached_pic:format=start_time,duration',
        '-of','json','-i',source],ctx,timeout=30)
    info=json.loads(raw);streams=info.get('streams',[])
    videos=[s for s in streams if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')]
    if not videos:raise MediaError('Niciun flux video real')
    video=videos[0];audio=tuple(s['index'] for s in streams if s['codec_type']=='audio')
    try:
        tb=Fraction(video['time_base'])
        origin=float(info.get('format',{}).get('start_time',video.get('start_time',0)))
        if tb<=0 or not math.isfinite(origin):raise ValueError
    except (ValueError,TypeError,KeyError,ZeroDivisionError):raise MediaError('Bază de timp necunoscută')
    if state is not None:state=direct_directory(state)
    temp=tempfile.TemporaryDirectory(prefix='mt-cut-index-',dir=state)
    try:
        dump=_frame_dump(source,video['index'],temp.name,ctx);guard=disk_guard(temp.name)
        first=previous=last_duration=None;count=0;batch=[]
        with closing(sqlite3.connect(Path(temp.name)/'frames.sqlite3')) as db,dump.open('rb') as f:
            db.execute('PRAGMA cache_size=-2048');db.execute('PRAGMA temp_store=FILE')
            db.execute('CREATE TABLE frames(n INTEGER PRIMARY KEY,pts INTEGER NOT NULL,keyframe INTEGER NOT NULL)')
            db.execute('CREATE UNIQUE INDEX frame_pts ON frames(pts)')
            db.execute('CREATE INDEX frame_key ON frames(n) WHERE keyframe=1')
            while line:=f.readline(16384):
                ctx.check()
                if len(line)==16384 and not line.endswith(b'\n'):raise MediaError('Metadate cadru prea mari')
                # ffprobe versions append side-data lines; only frame records
                # carrying a timestamp/key_frame are accepted.
                fields=dict(part.split(b'=',1) for part in line.strip().split(b'|') if b'=' in part)
                if b'key_frame' not in fields:continue
                try:
                    pts=int(fields[b'best_effort_timestamp']);key=int(fields[b'key_frame'])
                    if previous is not None and pts<=previous:raise ValueError
                    value=fields.get(b'duration',fields.get(b'pkt_duration',b'0'))
                    last_duration=int(value) if value not in (b'N/A',b'') else 0
                except (ValueError,KeyError):raise MediaError('Timestamp de cadru lipsă sau neordonat; tăierea exactă oprită')
                if first is None:first=pts
                batch.append((count,pts,key));previous=pts;count+=1
                if len(batch)>=ctx.profile.scan_batch:
                    db.executemany('INSERT INTO frames VALUES(?,?,?)',batch);db.commit();batch.clear();guard()
                    ctx.progress(count,None,'Indexare pe disc')
            if batch:db.executemany('INSERT INTO frames VALUES(?,?,?)',batch);db.commit()
        dump.unlink()
        if not count:raise MediaError('Niciun cadru decodabil')
        if not last_duration or last_duration<0:
            try:
                duration=Fraction(video['duration']);start=Fraction(video.get('start_time',str(first*tb)))
                last_duration=round((start+duration)/tb)-previous
            except (ValueError,KeyError,ZeroDivisionError):last_duration=0
        if not last_duration or last_duration<1:
            raise MediaError('Durata ultimului cadru necunoscută; nu estimez limita')
        index=FrameIndex(source,before,temp,video['index'],audio,tb,first,previous+last_duration,count,origin)
        index.check();return index
    except BaseException:temp.cleanup();raise


def preview_frame(index,n,ctx):
    index.check()
    if not 0<=n<index.count:raise ValueError('Cadru invalid')
    pts=index.pts(n)
    filt=f'select=eq(pts\\,{pts}),scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2'
    def decode(seek):
        return ffmpeg(['-xerror','-copyts',*seek,'-i',index.source,'-map',f'0:{index.video}','-an','-sn',
            '-vf',filt,'-frames:v','1','-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-'],ctx,timeout=120)
    seek=index.seek_args(n)
    try:data=decode(seek)
    except MediaError:
        if not seek:raise
        data=b''
    if len(data)!=FRAME_BYTES and seek:data=decode([])
    if len(data)!=FRAME_BYTES:raise MediaError('Cadrul solicitat nu a putut fi confirmat')
    index.check();return PPM_HEADER+data


def frame_ranges(index,start,end,mode):
    if not isinstance(start,int) or not isinstance(end,int) or not 0<=start<end<=index.count:
        raise ValueError('Interval cadre invalid (capătul este exclus)')
    if mode=='keep':return [(start,end)]
    if mode=='remove':
        ranges=[(a,b) for a,b in ((0,start),(end,index.count)) if a<b]
        if ranges:return ranges
        raise ValueError('Eliminarea ar lăsa clipul gol')
    raise ValueError('Mod de tăiere necunoscut')


def _encode_segment(index,start,end,output,ctx,guard):
    a,b=index.pts(start),index.pts(end);span=float((b-a)*index.time_base)
    absolute_a=float(a*index.time_base);absolute_b=float(b*index.time_base)
    graph=[f'[0:{index.video}]trim=start_pts={a}:end_pts={b},setpts=PTS-STARTPTS,scale=trunc(iw/2)*2:trunc(ih/2)*2[v]']
    maps=['-map','[v]']
    # Preserve timestamp-relative audio alignment; pad a delayed track with
    # silence and trim padding at the actual video boundary, per audio track.
    for i,stream in enumerate(index.audio):
        graph.append(f'[0:{stream}]atrim=start={absolute_a:.9f}:end={absolute_b:.9f},asetpts=PTS-({absolute_a:.9f})/TB,aresample=async=1:first_pts=0,apad,atrim=duration={span:.9f}[a{i}]')
        maps+=['-map',f'[a{i}]']
    # Disable reordered output packets, explicitly supply the final video packet
    # duration (otherwise an MP4 muxer may mark that frame discarded).
    args=['-xerror','-copyts',*index.seek_args(start),'-i',index.source,'-filter_complex',';'.join(graph),*maps,
          '-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-threads',str(ctx.profile.threads),
          '-bf','0','-fps_mode','passthrough','-enc_time_base',str(index.time_base),
          '-bsf:v',f'setts=duration=if(eq(N\\,{end-start-1})\\,{b-index.pts(end-1)}\\,DURATION)','-c:a','pcm_s16le' if output.suffix=='.mov' else 'aac',
          *([] if output.suffix=='.mov' else ['-b:a','160k']),'-movflags','+faststart',output]
    ffmpeg(args,ctx,guard=guard)


def _verify(index,ranges,output,ctx,folder):
    ctx.progress(0,None,'Verificare integrală cadre și audio',force=True)
    # A complete output decode and exact decoded frame count. Check per-segment
    # relative PTS too: VFR frames must not be manufactured/dropped.
    expected=sum(b-a for a,b in ranges)
    with closing(make_index(output,ctx,folder)) as result:
        if result.count!=expected:raise MediaError(f'Număr de cadre diferit: {result.count} în loc de {expected}')
        if len(result.audio)!=len(index.audio):raise MediaError('Număr fluxuri audio diferit')
        with closing(sqlite3.connect(index.path)) as src,closing(sqlite3.connect(result.path)) as dst:
            offset=0;elapsed=0.
            for a,b in ranges:
                base=index.pts(a);actual=result.pts(offset)
                if abs(result.seconds(offset)-elapsed)>.003:raise MediaError('Îmbinarea segmentelor a schimbat timestamp-ul')
                source_rows=src.execute('SELECT pts FROM frames WHERE n>=? AND n<? ORDER BY n',(a,b))
                output_rows=dst.execute('SELECT pts FROM frames WHERE n>=? AND n<? ORDER BY n',(offset,offset+b-a))
                for (p,),(q,) in zip(source_rows,output_rows):
                    ctx.check()
                    if abs(float((p-base)*index.time_base-(q-actual)*result.time_base))>.002:
                        raise MediaError('Timestamp-uri VFR modificate peste toleranță')
                offset+=b-a;elapsed+=index.seconds(b)-index.seconds(a)
        expected_duration=sum(index.seconds(b)-index.seconds(a) for a,b in ranges)
        # Last-frame duration/container rounding and AAC delay differ slightly.
        if abs(result.duration-expected_duration)>.004:
            raise MediaError('Durata tăieturii diferă de selecție')
    metadata=inspect(output,ctx)
    for audio in metadata['audio']:
        try:duration=float(audio['duration'])
        except (ValueError,TypeError,KeyError):raise MediaError('Durata audio rezultat necunoscută')
        if abs(duration-expected_duration)>.12:raise MediaError('Durata audio diferă de selecția video')
    ffmpeg(['-xerror','-err_detect','explode','-i',output,'-map','0:v:0','-map','0:a?','-f','null','-'],ctx)


def cut_indexed(index,destination,start,end,ctx,mode='keep'):
    index.check();ranges=frame_ranges(index,start,end,mode)
    destination=direct_directory(destination);guard=disk_guard(destination)
    out=available(destination/(index.source.stem+'_Cut.mp4'))
    with tempfile.TemporaryDirectory(prefix='.mt-cut-',dir=destination) as folder:
        folder=Path(folder);stage=folder/'result.mp4'
        for i,(a,b) in enumerate(ranges):
            ctx.progress(i,len(ranges),'Tăiere exactă prin recodare segment',force=True)
            segment=stage if len(ranges)==1 else folder/f'part{i}.mov'
            _encode_segment(index,a,b,segment,ctx,guard)
        if len(ranges)>1:
            listing=folder/'parts.txt'
            listing.write_text(''.join(f'file part{i}.mov\nduration {index.seconds(b)-index.seconds(a):.9f}\n' for i,(a,b) in enumerate(ranges)),encoding='ascii')
            ffmpeg(['-xerror','-f','concat','-safe','1','-i',listing,'-map','0:v:0','-map','0:a?','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart',stage],ctx,guard=guard)
        _verify(index,ranges,stage,ctx,folder);index.check();ctx.check();publish_file(stage,out)
    return out


def cut(source,destination,start,end,ctx,mode='keep'):
    with closing(make_index(source,ctx)) as index:
        return str(cut_indexed(index,destination,index.frame_at(start),index.frame_at(end),ctx,mode))


def auto_trim(source,destination,head,tail,ctx,state):
    head,tail=float(head),float(tail)
    if not all(math.isfinite(x) and x>=0 for x in (head,tail)) or head+tail<=0:
        raise ValueError('Durate început/sfârșit invalide')
    state=direct_directory(state);source=Path(source).absolute()
    if not (source.is_file() or source.is_dir()) or source.is_symlink():raise ValueError('Sursă indisponibilă sau redirecționată')
    fd,name=tempfile.mkstemp(prefix='cut-batch-',suffix='.csv',dir=state)
    success=failed=0
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['sursă','rezultat','stare','detalii'])
        def one(path,expected=None):
            nonlocal success,failed
            try:
                from .media_health import route_damaged
                before=identity(path)
                if expected is not None and before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
                try:
                    frames=make_index(path,ctx,state)
                except MediaError:
                    moved=route_damaged(path,before,state,ctx)
                    if moved:raise MediaError(f'Original în {moved}')
                    raise
                with closing(frames) as index:
                    if expected is not None and index.before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
                    if head+tail>=index.duration:raise ValueError('Tăierea ar lăsa clipul gol')
                    out=cut_indexed(index,destination,index.frame_at(head),index.frame_at(index.duration-tail),ctx)
                success+=1;writer.writerow([path,out,'ok',''])
            except Cancelled:
                writer.writerow([path,'','anulat','Original păstrat']);stream.flush();raise
            except (OSError,ValueError,RuntimeError,MediaError) as e:
                failed+=1;writer.writerow([path,'','eroare',str(e)[:1000]])
            stream.flush()
        if source.is_file():one(source)
        else:
            with Catalog(state) as index:
                total=index.scan(source,ctx,False,'video')
                for i,row in enumerate(index.rows('video'),1):
                    ctx.batch_file=(i-1,total,Path(row[1]).name)
                    try:
                        ctx.progress(0,None,'Indexare',force=True)
                        one(row[1],row[2:4])
                    finally:ctx.batch_file=None
                    ctx.file_percent=100
                    ctx.progress(i,total,f'Rezultate {success}; erori {failed}')
    return f'Tăiate: {success}; erori: {failed}; Raport: {name}'
