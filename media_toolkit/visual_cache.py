"""Optional bounded, versioned cache of successfully decoded visual signatures.

Never substitutes for SHA-256 exact duplicate verification or journal identity.
Full SHA-256 binds signatures to file content, even after same-metadata edits.
Cache failure has no effect on source mutation logic.
"""
from contextlib import contextmanager
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import zlib

from .files import identity,_journal_lock,digest
from .jobs import Cancelled
from .visual_transforms import RGB_BYTES

VERSION=3  # sampling policy changed: do not mix legacy and batch signatures
MAX_BYTES=64*1024*1024
MAX_ROWS=8192
MAX_RAW=192*1024
def anchor(path,expected,ctx):
    ctx.check()
    if identity(path)!=expected:raise ValueError('Fișier schimbat')
    h=digest(path,ctx)
    if identity(path)!=expected:raise ValueError('Fișier schimbat')
    return h


def pack(pixels,duration,fps,sig):
    raw=json.dumps([pixels,duration,fps,[[t,format(h,'032x'),m,sp,base64.b64encode(rgb).decode('ascii')]
                                        for t,h,m,sp,rgb in sig]],separators=(',',':'),allow_nan=False).encode()
    if len(raw)>MAX_RAW:raise ValueError('Semnătură prea mare')
    return zlib.compress(raw,3)


def unpack(blob):
    if len(blob)>MAX_RAW:raise ValueError('Cache prea mare')
    decoder=zlib.decompressobj();raw=decoder.decompress(blob,MAX_RAW+1)
    if len(raw)>MAX_RAW or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:raise ValueError('Cache invalid')
    pixels,duration,fps,frames=json.loads(raw)
    if type(pixels) is not int or pixels<=0 or type(duration) not in (int,float) or type(fps) not in (int,float):
        raise ValueError('Metadate cache invalide')
    if not math.isfinite(duration) or duration<0 or not math.isfinite(fps) or fps<0 or not isinstance(frames,list) or len(frames)>30:
        raise ValueError('Metadate cache invalide')
    sig=[];last=-1.
    for t,h,m,sp,data in frames:
        rgb=base64.b64decode(data,validate=True)
        if (type(t) not in (int,float) or not math.isfinite(t) or t<=last or len(rgb)!=RGB_BYTES
            or not isinstance(h,str) or len(h)!=32 or type(m) is not int or not 0<=m<=255
            or type(sp) is not int or not 0<=sp<=255):
            raise ValueError('Cadru cache invalid')
        value=int(h,16)
        if not 0<=value<2**128:raise ValueError('Hash cache invalid')
        sig.append((t,value,m,sp,rgb));last=t
    return pixels,duration,fps,sig


class VisualCache:
    def __init__(self,state,tools,max_bytes=MAX_BYTES,max_rows=MAX_ROWS):
        self.path=Path(state)/'visual-cache.sqlite3';self.max_bytes=max_bytes;self.max_rows=max_rows
        self.tool_identity=[(str(Path(p).resolve()),identity(Path(p).resolve())) for p in tools]
        self.hits=self.misses=0;self.lease=_journal_lock(self.path);self.db=None
        try:
            self.db=sqlite3.connect(self.path,timeout=.1)
            self.db.execute('PRAGMA cache_size=-4096');self.db.execute('PRAGMA temp_store=FILE')
            self.db.execute('PRAGMA auto_vacuum=INCREMENTAL')
            self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=NORMAL')
            self.db.execute('PRAGMA wal_autocheckpoint=128')
            page_size=self.db.execute('PRAGMA page_size').fetchone()[0]
            self.db.execute(f'PRAGMA max_page_count={96*1024*1024//page_size}')
            self.db.executescript('''CREATE TABLE IF NOT EXISTS signatures(
                key TEXT PRIMARY KEY, anchor TEXT NOT NULL,payload BLOB NOT NULL,cost INTEGER NOT NULL,accessed INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS visual_cache_lru ON signatures(accessed,key);''')
            self.count,self.used=self.db.execute('SELECT COUNT(*),COALESCE(SUM(cost),0) FROM signatures').fetchone()
            # Single writer lease makes an increasing logical access order safe.
            # Reuse the existing INTEGER column, including old timestamp values.
            self.access_order=self.db.execute('SELECT COALESCE(MAX(accessed),0) FROM signatures').fetchone()[0]
            self._evict();self.db.commit()
        except BaseException:
            if self.db is not None:self.db.close()
            self.lease.close();raise

    def _next_access(self):
        self.access_order+=1
        return self.access_order

    def _key(self,path,expected,kind,level):
        data=json.dumps([VERSION,os.path.normcase(os.path.abspath(path)),expected,kind,level,self.tool_identity],separators=(',',':'))
        return hashlib.sha256(data.encode()).hexdigest()

    def _delete(self,key,cost):
        self.db.execute('DELETE FROM signatures WHERE key=?',(key,));self.count-=1;self.used-=cost

    def _evict(self):
        while self.used>self.max_bytes or self.count>self.max_rows:
            rows=self.db.execute('SELECT key,cost FROM signatures ORDER BY accessed,key LIMIT 64').fetchall()
            if not rows:break
            for key,cost in rows:
                self._delete(key,cost)
                if self.used<=self.max_bytes and self.count<=self.max_rows:break

    def _rollback(self):
        try:
            self.db.rollback()
            self.count,self.used=self.db.execute('SELECT COUNT(*),COALESCE(SUM(cost),0) FROM signatures').fetchone()
        except sqlite3.Error:pass

    def get(self,path,expected,kind,level,ctx,*,content_hash=None):
        key=self._key(path,expected,kind,level)
        try:
            row=self.db.execute('SELECT anchor,payload,cost FROM signatures WHERE key=?',(key,)).fetchone()
            if row:
                try:
                    if (content_hash if content_hash is not None else anchor(path,expected,ctx))!=row[0]:raise ValueError('Conținutul diferă')
                    value=unpack(row[1])
                except Cancelled:raise
                except Exception:
                    self._delete(key,row[2]);self.db.commit()
                else:
                    self.db.execute('UPDATE signatures SET accessed=? WHERE key=?',(self._next_access(),key));self.db.commit()
                    self.hits+=1;return value
        except Cancelled:raise
        except (OSError,sqlite3.Error,ValueError,TypeError,zlib.error):self._rollback()
        self.misses+=1;return None

    def put(self,path,expected,kind,level,pixels,duration,fps,sig,ctx,*,content_hash=None):
        key=self._key(path,expected,kind,level)
        try:
            content=content_hash if content_hash is not None else anchor(path,expected,ctx)
            if identity(path)!=expected:raise ValueError('Fișier schimbat')
            blob=pack(pixels,duration,fps,sig);cost=len(blob)+256
            if cost>self.max_bytes or self.max_rows<1:return
            old=self.db.execute('SELECT cost FROM signatures WHERE key=?',(key,)).fetchone()
            if old:self._delete(key,old[0])
            self.db.execute('INSERT INTO signatures VALUES(?,?,?,?,?)',(key,content,blob,cost,self._next_access()))
            self.count+=1;self.used+=cost;self._evict();self.db.commit()
        except Cancelled:raise
        except (OSError,sqlite3.Error,ValueError,TypeError,zlib.error):self._rollback()

    def close(self):
        try:self.db.close()
        finally:self.lease.close()


@contextmanager
def optional_cache(state,tools):
    try:cache=VisualCache(state,tools)
    except (OSError,RuntimeError,ValueError,sqlite3.Error):cache=None
    try:yield cache
    finally:
        if cache is not None:
            try:cache.close()
            except (OSError,sqlite3.Error):pass
