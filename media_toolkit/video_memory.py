"""Atomic, versioned video signatures shared across completed and interrupted scans."""
from pathlib import Path
import hashlib,json,os,tempfile

def _samples(path,before):
    size=before[2];chunks=[]
    with path.open('rb') as src:
        for pos in sorted({0,max(0,size//2-16384),max(0,size-32768)}):
            src.seek(pos);chunks.append(src.read(32768))
    return b''.join(chunks)


def _path(directory,before,mode,speed,samples,stable=False):
    header=[before[2:],mode,speed,2] if stable else [before,mode,speed,1]
    h=hashlib.sha256(json.dumps(header).encode()+samples).hexdigest()
    return directory/(('v2-' if stable else '')+h+'.sig')


def memory_path(directory,path,identity,mode,speed):
    return _path(directory,identity,mode,speed,_samples(path,identity))


def stable_path(directory,path,before,mode,speed):
    """Content guard survives rename; modification time still invalidates edits."""
    return _path(directory,before,mode,speed,_samples(path,before),True)


def partial_from_total(data,duration,speed,ctx=None):
    from contextlib import ExitStack
    from .live_scan import rapid_windows
    from .duplicate_checks import windows
    rate={'Rapid':1,'Mediu':2,'Lent':4}[speed]
    parts=[(start*rate,(start+length)*rate) for start,length in (rapid_windows(duration) if speed=='Rapid' else windows(duration))]
    result=tempfile.TemporaryFile()
    try:
        with ExitStack() as stack:
            segments=[stack.enter_context(tempfile.TemporaryFile()) for _ in parts]
            cursor=0;active=[]
            while raw:=data.read(107):
                if ctx:ctx.check()
                if len(raw)!=107:raise ValueError('Semnătură incompletă')
                pos=int.from_bytes(raw[:8],'little')
                while cursor<len(parts) and parts[cursor][0]<=pos:
                    active.append(cursor);cursor+=1
                active=[i for i in active if pos<parts[i][1]]
                for i in active:segments[i].write(raw)
            for segment in segments:
                segment.seek(0)
                while block:=segment.read(1<<20):result.write(block)
        result.seek(0)
        return result
    except BaseException:
        result.close();raise


def lookup(directory,path,before,mode,speed,ctx):
    samples=_samples(path,before)
    def paths(m,s):
        return (_path(directory,before,m,s,samples,True),_path(directory,before,m,s,samples))
    target=paths(mode,speed)[0]
    complete=mode!='Totală' or all(any(p.is_file() for p in paths('Totală',s)) for s in ('Rapid','Mediu','Lent'))
    for candidate in paths(mode,speed) if complete else ():
        cached=recall(candidate)
        if cached:
            if candidate!=target:
                try:os.link(candidate,target)
                except FileExistsError:pass
                except OSError:pass
            return target,cached,'profil salvat'
    if mode=='Parțială':
        for candidate in paths('Totală',speed):
            cached=recall(candidate)
            if cached:
                rank,data=cached
                try:part=partial_from_total(data,rank[0],speed,ctx)
                finally:data.close()
                try:
                    remember(target,rank,part,ctx)
                    return target,(rank,part),'din analiza totală'
                except BaseException:
                    part.close();raise
    return target,None,None

def recall(target):
    try:
        f=target.open('rb')
    except FileNotFoundError:return None
    try:
        rank,length,checksum=json.loads(f.readline(512))
        start=f.tell()
        size=os.fstat(f.fileno()).st_size-start
        if size!=length or size%107 or len(rank)!=4 or not all(isinstance(n,(float,int)) for n in rank):
            raise ValueError()
        if hashlib.file_digest(f,'sha256').hexdigest()!=checksum:raise ValueError()
        f.seek(start)
        return tuple(rank),f
    except (ValueError,TypeError):
        f.close()
        return None

def remember(target,rank,data,ctx):
    fd,name=tempfile.mkstemp(dir=target.parent,prefix='building-',suffix='.tmp')
    try:
        with os.fdopen(fd,'wb') as out:
            checksum=hashlib.file_digest(data,'sha256').hexdigest()
            length=data.seek(0,2)
            data.seek(0)
            out.write(json.dumps([rank,length,checksum]).encode()+b'\n')
            while block:=data.read(1<<20):
                ctx.check()
                out.write(block)
        os.replace(name,target)
    finally:
        data.seek(0)
        Path(name).unlink(missing_ok=True)

