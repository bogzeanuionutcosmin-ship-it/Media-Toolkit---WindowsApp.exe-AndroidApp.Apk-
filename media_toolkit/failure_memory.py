"""Only deterministic decode failures, bound to a guarded source signature and runtime."""
import hashlib,json,os,tempfile,time,math
from pathlib import Path
from .engine import find_tool,MediaError

VERSION=1

class CachedFailure(MediaError):
    def __init__(self,message,created):
        super().__init__(message)
        self.created=created

def cacheable(error):
    if not isinstance(error,MediaError) or isinstance(error,CachedFailure):return False
    msg=str(error).lower()
    if any(t in msg for t in ('timp maxim','timeout','permission','access denied','winerror',
        'spațiu insuficient','no space','input/output','no such file','indisponibil')):return False
    return (('decode error rate' in msg and 'exceeds maximum' in msg) or
            'moov atom not found' in msg or 'ebml header parsing failed' in msg)

class FailureMemory:
    def __init__(self,state):
        self.directory=Path(state)/'decode-failures-v1'
        self.runtime=None
        try:
            self.runtime=[(str(p:=Path(find_tool(name)).resolve()),p.stat().st_size,p.stat().st_mtime_ns)
                          for name in ('ffmpeg','ffprobe')]
        except (OSError,MediaError):pass

    def target(self,signature,conditions=None):
        if self.runtime is None:return None
        payload=json.dumps([VERSION,signature.name,self.runtime,conditions])
        return self.directory/(hashlib.sha256(payload.encode()).hexdigest()+'.json')

    def recall(self,target):
        if target is None:return None
        try:
            with target.open('rb') as src:raw=src.read(8193)
            if len(raw)>8192:return None
            record=json.loads(raw)
            data=record['data']
            if hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()!=record['sha256']:return None
            if (data['version']!=VERSION or not isinstance(data['error'],str) or
                not isinstance(data['created'],(float,int)) or not math.isfinite(data['created']) or
                not 0<=data['created']<=time.time()+86400 or not cacheable(MediaError(data['error']))):return None
            return CachedFailure(data['error'],data['created'])
        except (OSError,ValueError,TypeError,KeyError):return None

    def remember(self,target,error):
        if target is None or not cacheable(error):return
        temporary=None
        try:
            self.directory.mkdir(parents=True,exist_ok=True)
            data=dict(version=VERSION,error=str(error)[-4096:],created=time.time())
            record=dict(data=data,sha256=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest())
            fd,name=tempfile.mkstemp(dir=self.directory,prefix='saving-',suffix='.tmp')
            temporary=Path(name)
            with os.fdopen(fd,'w',encoding='utf-8') as stream:
                json.dump(record,stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary,target)
        except OSError:pass
        finally:
            if temporary:temporary.unlink(missing_ok=True)

    def forget(self,target):
        if target:
            try:target.unlink(missing_ok=True)
            except OSError:pass

