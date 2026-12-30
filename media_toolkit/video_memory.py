"""Atomic, versioned video signatures shared across completed and interrupted scans."""
from pathlib import Path
import hashlib,json,os,tempfile

def memory_path(directory,path,identity,mode,speed):
    # Guard timestamp-preserving external edits with distributed content samples.
    size=identity[2]
    h=hashlib.sha256(json.dumps([identity,mode,speed,1]).encode())
    with path.open('rb') as src:
        for pos in sorted({0,max(0,size//2-16384),max(0,size-32768)}):
            src.seek(pos)
            h.update(src.read(32768))
    return directory/(h.hexdigest()+'.sig')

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

