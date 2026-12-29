"""Incremental, non-destructive image extraction, including tolerant decoding."""
from dataclasses import dataclass
from pathlib import Path
import csv
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from time import monotonic,sleep

from .catalog import Catalog
from .converter import direct_directory,disk_guard,inspect,RESERVE
from .engine import ffmpeg,find_tool,stop_process,MediaError
from .files import available,identity
from .jobs import Cancelled
from .media_health import route_damaged

CODECS={'png':('png',), 'jpg':('mjpeg','-q:v','2'), 'webp':('libwebp','-quality','90','-compression_level','3')}
STAMP=re.compile(r'\bn:\s*\d+\s+pts:\s*(-?\d+|NOPTS)\s+pts_time:\s*(\S+)')


@dataclass(frozen=True)
class Extraction:
    folder:Path
    count:int
    status:str
    errors:int=0
    warnings:int=0


def options(fmt,interval,start,end):
    if fmt not in CODECS:raise ValueError('Format imagine invalid')
    interval=None if interval is None else float(interval)
    start=0. if start is None else float(start)
    end=None if end is None else float(end)
    if not math.isfinite(start) or start<0 or (end is not None and (not math.isfinite(end) or end<=start)):
        raise ValueError('Interval de timp invalid')
    if interval is not None and (not math.isfinite(interval) or interval<.01 or interval>86400):
        raise ValueError('Interval eșantionare 0,01–86400 secunde')
    return interval,start,end


def input_args(path,recovery,start):
    flags=['-fflags','+discardcorrupt+genpts','-err_detect','ignore_err'] if recovery else ['-xerror','-err_detect','explode']
    return [*flags,*(['-ss',f'{start:.9f}'] if start else []),'-i',str(path),'-map','0:V:0','-an','-sn','-dn']


def estimate(path,folder,fmt,interval,start,end,recovery,ctx):
    """Approximate space from actual encoded sample and reported duration/FPS."""
    try:meta=inspect(path,ctx)
    except MediaError:return None,None
    duration=meta['duration'];fps=meta['fps']
    if not duration or (interval is None and not fps):return None,None
    span=min(duration,end if end is not None else duration)-start
    if span<=0:raise ValueError('Început după sfârșitul clipului')
    count=max(1,math.ceil(span/(interval or 1/fps)))
    if count>2_000_000_000:raise ValueError('Număr de cadre estimat prea mare')
    try:
        with tempfile.TemporaryDirectory(prefix='.mt-estimate-',dir=folder) as temp:
            sample=Path(temp)/('sample.'+fmt)
            ffmpeg([*input_args(path,recovery,start),'-frames:v','1','-c:v',*CODECS[fmt],'-threads',str(ctx.profile.threads),sample],ctx,timeout=60,guard=disk_guard(folder))
            size=sample.stat().st_size
    except (OSError,MediaError):return count,None
    return count,math.ceil(count*(size*1.25+512))


def valid_image(path,fmt):
    """Cheap container completeness check, not pixel-exact validation."""
    try:
        if path.is_symlink():return False
        with path.open('rb') as f:
            head=f.read(12);size=f.seek(0,2)
            if fmt=='png':
                if size<20 or head[:8]!=b'\x89PNG\r\n\x1a\n':return False
                f.seek(-12,2);return f.read()==b'\x00\x00\x00\x00IEND\xaeB\x60\x82'
            if fmt=='jpg':
                if size<4 or head[:2]!=b'\xff\xd8':return False
                f.seek(-2,2);return f.read()==b'\xff\xd9'
            return size>=12 and head[:4]==b'RIFF' and head[8:12]==b'WEBP' and int.from_bytes(head[4:8],'little')+8==size
    except OSError:return False


def inventory(folder,fmt,ctx):
    pat=re.compile(r'Cadru_(\d{8,})\.'+fmt+'$')
    count=maximum=0
    with os.scandir(folder) as entries:
        for i,entry in enumerate(entries):
            if i%256==0:ctx.check()
            m=pat.fullmatch(entry.name)
            if m and entry.is_file(follow_symlinks=False):
                count+=1;maximum=max(maximum,int(m[1]))
    return count,maximum


def manifest(folder,fmt,ctx):
    count,maximum=inventory(folder,fmt,ctx);valid=errors=warnings=0;number=0
    if maximum>count+1024:raise MediaError('Secvență de nume modificată extern; păstrez fișierele')
    guard=disk_guard(folder)
    path=folder/'cadre.csv'
    with (folder/'decodare.log').open(encoding='utf-8',errors='replace') as log,path.open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['fișier','PTS filtru','secunde relative selecției','integritate container'])
        for line in log:
            ctx.check()
            errors+=int('[error]' in line or '[fatal]' in line);warnings+=int('[warning]' in line)
            if 'showinfo' not in line:continue
            m=STAMP.search(line)
            if not m:continue
            number+=1
            if number%256==0:guard()
            if number>maximum:continue # filter may see one extra frame at output limit
            name=f'Cadru_{number:08d}.{fmt}';file=folder/name;ok=valid_image(file,fmt)
            valid+=int(ok);writer.writerow([name,m[1],m[2],'ok' if ok else 'lipsă/incomplet'])
        # Atomic image writer normally produces a contiguous sequence; if a
        # decoder omitted timestamps, retain the file but report the unknown time.
        for n in range(number+1,maximum+1):
            ctx.check()
            if n%256==0:guard()
            name=f'Cadru_{n:08d}.{fmt}';ok=valid_image(folder/name,fmt)
            valid+=int(ok);writer.writerow([name,'','','timestamp lipsă' if ok else 'lipsă/incomplet'])
    return count,valid,errors,warnings,number


def decode(path,folder,fmt,interval,start,end,recovery,ctx,expected_count):
    progress=folder/'progres.txt';log=folder/'decodare.log'
    filters=[]
    if end is not None:filters.append(f'trim=duration={end-start:.9f}')
    if interval is not None:filters.append(f'fps=1/{interval:.9f}')
    filters.append('showinfo')
    # image2 pattern accepts %% for a literal percent in the directory.
    pattern=str(folder).replace('%','%%')+os.sep+f'Cadru_%08d.{fmt}'
    args=[find_tool('ffmpeg'),'-hide_banner','-nostdin','-n','-loglevel','repeat+level+info','-nostats',
        '-stats_period','1','-progress',str(progress),'-protocol_whitelist','file,pipe',
        '-threads',str(ctx.profile.threads),'-filter_threads',str(ctx.profile.threads),
        *input_args(path,recovery,start),'-vf',','.join(filters),'-fps_mode','passthrough',
        '-c:v',*CODECS[fmt],'-threads',str(ctx.profile.threads),'-atomic_writing','1','-start_number','1',pattern]
    guard=disk_guard(folder);flags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name=='nt' else 0
    with log.open('wb') as err:
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err,creationflags=flags)
        try:
            last=0.
            while p.poll() is None:
                ctx.check();guard()
                if monotonic()-last>=.5:
                    last=monotonic()
                    try:
                        with progress.open('rb') as f:
                            f.seek(0,2);f.seek(max(0,f.tell()-4096));tail=f.read(4096)
                        nums=re.findall(rb'(?:^|\n)frame=(\d+)',tail)
                        if nums:
                            ctx.file_percent=min(99,int(nums[-1])*100//max(1,expected_count or 1))
                            ctx.progress(int(nums[-1]),expected_count,'Extragere cadre pe disc (total estimat)')
                    except OSError:pass
                sleep(.07)
            guard();return p.returncode
        finally:stop_process(p)


def extract(path,destination,fmt,interval,ctx,start=None,end=None,recovery=False,allow_estimate=False,expected=None,*,state=None):
    interval,start,end=options(fmt,interval,start,end);path=Path(path).absolute();before=identity(path)
    if expected is not None and before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
    destination=direct_directory(destination);disk_guard(destination)
    ctx.progress(0,None,'Estimare spațiu',force=True)
    total,estimated=estimate(path,destination,fmt,interval,start,end,recovery,ctx)
    free=shutil.disk_usage(destination).free
    if estimated is not None and estimated>free-RESERVE and not allow_estimate:
        raise MediaError(f'Estimare {estimated/1024**3:.2f} GiB > spațiu utilizabil {(free-RESERVE)/1024**3:.2f} GiB. Alege alt disc sau permite explicit depășirea estimării.')
    ctx.check();folder=available(destination/path.stem);folder.mkdir(exist_ok=False)
    summary={'source':str(path),'identity':before,'format':fmt,'interval':interval,'start':start,'end':end,
        'mode':'recovery' if recovery else 'strict','estimated_frames':total,'estimated_bytes':estimated,
        'status':'running','count':None,'valid':None,'detail':''}
    report=folder/'rezumat.json'
    def save():
        temporary=folder/'rezumat.tmp'
        temporary.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temporary,report)
    save()
    try:
        code=decode(path,folder,fmt,interval,start,end,recovery,ctx,total)
        ctx.progress(0,None,'Verificare fișiere și timestamp-uri',force=True)
        count,valid,errors,warnings,n=manifest(folder,fmt,ctx)
        changed=identity(path)!=before
        status='failed' if not valid else 'partial' if changed or code or errors or valid!=count or n<count else 'recovered-uncertain' if recovery else 'complete'
        summary.update(status=status,count=count,valid=valid,errors=errors,warnings=warnings,decoder_exit=code,
            detail='Sursă schimbată în timpul extragerii' if changed else 'Număr total real necunoscut pentru date pierdute; timestamp-uri relative selecției.')
        save()
        if not changed and (code or errors or not valid or recovery):
            moved=route_damaged(path,before,state,ctx)
            if moved:
                summary['original']=str(moved)
                save()
        return Extraction(folder,valid,status,errors,warnings)
    except Cancelled:
        summary.update(status='cancelled',detail='Cadrele publicate atomic și jurnalul se păstrează; manifestul poate fi incomplet.')
        try:save()
        except OSError:pass
        raise
    except (OSError,MediaError,ValueError) as e:
        summary.update(status='partial-or-failed',detail=str(e)[:1000])
        try:save()
        except OSError:pass
        # Guard/disk failure can prevent further writing; preserve all completed images.
        raise


def frames(source,destination,image_format,interval,ctx,start=None,end=None,*,recovery=False,allow_estimate=False,state=None):
    source=Path(source).absolute();options(image_format,interval,start,end)
    if source.is_file():
        r=extract(source,destination,image_format,interval,ctx,start,end,recovery,allow_estimate,state=state)
        return f'{r.count} cadre → {r.folder}; {r.status}; erori decodor: {r.errors}. Raport în folder.'
    if not source.is_dir() or state is None:raise ValueError('Alege un fișier sau folder valid')
    state=direct_directory(state);fd,report=tempfile.mkstemp(prefix='extract-batch-',suffix='.csv',dir=state)
    success=partial=failed=total_frames=0
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream,Catalog(state) as index:
        writer=csv.writer(stream);writer.writerow(['sursă','folder','cadre','stare','detalii'])
        total=index.scan(source,ctx,False,'video')
        for done,row in enumerate(index.rows('video'),1):
            ctx.check()
            ctx.batch_file=(done-1,total,Path(row[1]).name)
            try:
                r=extract(row[1],destination,image_format,interval,ctx,start,end,recovery,allow_estimate,row[2:4],state=state)
                total_frames+=r.count
                if r.status=='complete':success+=1
                elif r.count:partial+=1
                else:failed+=1
                writer.writerow([row[1],r.folder,r.count,r.status,r.errors])
            except Cancelled:writer.writerow([row[1],'','','anulat','Vezi folderul de rezultate']);stream.flush();raise
            except (OSError,MediaError,ValueError,RuntimeError) as e:
                failed+=1;writer.writerow([row[1],'','','eroare',str(e)[:1000]])
            finally:ctx.batch_file=None
            ctx.file_percent=100
            stream.flush();ctx.progress(done,total,f'Cadre {total_frames}; clipuri complete {success}; parțiale {partial}; erori {failed}')
    return f'{total_frames} cadre; complete {success}; parțiale/incerte {partial}; erori {failed}. Raport: {report}'
