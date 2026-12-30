"""Only reuse complete, checksummed intervals on the same sampling grid."""
from pathlib import Path
import tempfile,hashlib,os

def location(base,start,length,rate):
    return base.with_suffix(f'.{start}-{length}-{rate}.frames')

def read_window(base,start,length,rate):
    for offset,span in dict.fromkeys([(start,length),(start//60*60,60),(0,60),(start-6,12),(start-3,12)]):
        if offset<0 or offset>start or offset+span<start+length:continue
        try:
            with location(base,offset,span,rate).open('rb') as src:
                digest=src.read(32)
                raw=src.read(2187*span*rate+1)
            if len(raw)==2187*span*rate and hashlib.sha256(raw).digest()==digest:
                first=(start-offset)*2187*rate
                return raw[first:first+length*2187*rate]
        except OSError:continue
    return None

def write_window(base,start,length,rate,raw):
    if len(raw)!=2187*length*rate:return
    tmp=None
    try:
        if not base.parent.is_dir():return
        with tempfile.NamedTemporaryFile(dir=base.parent,delete=False) as out:
            tmp=Path(out.name)
            out.write(hashlib.sha256(raw).digest())
            out.write(raw)
        os.replace(tmp,location(base,start,length,rate))
    except OSError:pass
    finally:
        if tmp:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass
