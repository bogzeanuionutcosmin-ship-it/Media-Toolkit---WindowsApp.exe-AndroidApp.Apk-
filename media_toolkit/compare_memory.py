"""Local verification cache, independent of paths and renaming file identifiers."""
import hashlib,json,sqlite3
from pathlib import Path
from functools import lru_cache
from fractions import Fraction
from .engine import find_tool,MediaError
from .files import identity
from .video_memory import stable_path

@lru_cache(maxsize=8)
def _binary(path,size,mtime):
    with open(path,'rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def runtime(path=None):
    tool=Path(path or find_tool('ffmpeg')).resolve();s=tool.stat()
    return _binary(str(tool),s.st_size,s.st_mtime_ns),s.st_size,s.st_mtime_ns

def register_runtime(path,state):
    import os,tempfile
    state=Path(state);state.mkdir(parents=True,exist_ok=True)
    checksum,size,mtime=runtime(path);target=state/'quality-runtime-aliases.json'
    try:data=json.loads(target.read_text('utf-8'))
    except (OSError,ValueError):data={}
    if not isinstance(data,dict):data={}
    aliases=data.setdefault(checksum,[])
    if not isinstance(aliases,list):aliases=[];data[checksum]=aliases
    if [size,mtime] not in aliases:aliases.append([size,mtime])
    fd,name=tempfile.mkstemp(dir=state,prefix='runtime-alias-',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:json.dump(data,stream)
        os.replace(name,target)
    finally:Path(name).unlink(missing_ok=True)
    return checksum

def entry_token(entry):
    before=identity(entry.path)
    if entry.before and before!=entry.before:raise MediaError('Fișier schimbat înaintea comparării')
    if getattr(entry,'_token_stamp',None)!=tuple(before[2:]):
        entry._token=stable_path(Path(),entry.path,before,'source-v2','shared').stem
        entry._token_stamp=tuple(before[2:])
    return entry._token

class IdentityHistory:
    def __init__(self,state):
        self.items={}
        try:
            with sqlite3.connect((Path(state)/'journal.sqlite3').absolute().as_uri()+'?mode=ro',uri=True) as db:
                for before,after in db.execute('SELECT before,after FROM operations'):
                    for value in (before,after):
                        try:
                            value=json.loads(value)
                            if len(value)==4 and all(isinstance(n,int) for n in value):
                                found=self.items.setdefault(tuple(value[2:]),set())
                                if len(found)<64:found.add(tuple(value))
                        except (ValueError,TypeError):pass
        except sqlite3.Error:pass
    def candidates(self,before):
        return {tuple(before),*self.items.get(tuple(before[2:]),())}

class PairMemory:
    def __init__(self,state):
        self.db=None;self.hits=0;self.misses=0
        try:
            self.runtime=runtime()[0]
            self.db=sqlite3.connect(Path(state)/'pair-checks-v1.sqlite3',timeout=.2)
            self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=NORMAL')
            self.db.execute('CREATE TABLE IF NOT EXISTS checks(k TEXT PRIMARY KEY,result INTEGER,checksum TEXT)')
        except (sqlite3.Error,OSError,MediaError):self.close()
    def key(self,a,b,shift,rate):
        offset=Fraction(shift,rate)
        data=[1,self.runtime,entry_token(a),entry_token(b),a.rank[0],b.rank[0],offset.numerator,offset.denominator]
        return hashlib.sha256(json.dumps(data).encode()).hexdigest()
    def get(self,a,b,shift,rate):
        if self.db is None:return None
        key=self.key(a,b,shift,rate)
        try:
            row=self.db.execute('SELECT result,checksum FROM checks WHERE k=?',(key,)).fetchone()
            if row and row[0] in (0,1) and row[1]==hashlib.sha256((key+str(row[0])).encode()).hexdigest():
                self.hits+=1;return bool(row[0])
        except sqlite3.Error:pass
        self.misses+=1;return None
    def put(self,a,b,shift,rate,result):
        if self.db is None:return
        try:
            for x,y,offset in ((a,b,shift),(b,a,-shift)):
                key=self.key(x,y,offset,rate);value=int(bool(result))
                checksum=hashlib.sha256((key+str(value)).encode()).hexdigest()
                self.db.execute('INSERT OR REPLACE INTO checks VALUES(?,?,?)',(key,value,checksum))
            self.db.commit()
        except sqlite3.Error:pass
    def close(self):
        if self.db is not None:
            try:self.db.commit();self.db.close()
            except sqlite3.Error:pass
            self.db=None

