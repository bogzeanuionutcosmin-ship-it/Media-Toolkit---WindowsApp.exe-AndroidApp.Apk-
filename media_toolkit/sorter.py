"""Persistent, indexed sort sessions. At most one preview buffer is retained by the UI."""
from pathlib import Path
import hashlib
import os
import sqlite3
from .catalog import entries
from .files import Journal, available, identity
from .engine import ffmpeg


class SortSession:
    def __init__(self,state,root):
        self.state=Path(state);self.root=Path(root).absolute();self.state.mkdir(parents=True,exist_ok=True)
        key=hashlib.sha256(os.path.normcase(str(self.root)).encode()).hexdigest()
        self.db=sqlite3.connect(self.state/f'sorter-{key}.sqlite3')
        self.db.execute('PRAGMA cache_size=-8192');self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,path TEXT UNIQUE,kind TEXT,state TEXT DEFAULT 'pending',op INTEGER);
        CREATE INDEX IF NOT EXISTS pending ON items(state,id); CREATE INDEX IF NOT EXISTS processed ON items(id) WHERE state!='pending';
        CREATE TABLE IF NOT EXISTS destinations(key TEXT PRIMARY KEY,path TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS config(name TEXT PRIMARY KEY,value TEXT);''')

    def load(self,ctx):
        if self.db.execute("SELECT 1 FROM config WHERE name='scan_complete'").fetchone():
            if not self.db.execute("SELECT 1 FROM config WHERE name='total'").fetchone():self._initialize_counts()
            return
        count=0;batch=[]
        for path,_,_,kind,_ in entries(self.root):
            ctx.check();batch.append((path,kind));count+=1
            if len(batch)>=ctx.profile.scan_batch:
                self.db.executemany('INSERT OR IGNORE INTO items(path,kind) VALUES(?,?)',batch);self.db.commit();batch.clear();ctx.progress(count,None,f'Sortare: inventar {count}')
        self.db.executemany('INSERT OR IGNORE INTO items(path,kind) VALUES(?,?)',batch)
        self.db.execute("INSERT OR REPLACE INTO config VALUES('scan_complete','1')");self._initialize_counts()

    def current(self):return self.db.execute("SELECT id,path,kind FROM items WHERE state='pending' ORDER BY id LIMIT 1").fetchone()
    def _initialize_counts(self):
        total,done=self.db.execute("SELECT COUNT(*),COALESCE(SUM(CASE WHEN state!='pending' THEN 1 ELSE 0 END),0) FROM items").fetchone()
        self.db.executemany('INSERT OR REPLACE INTO config VALUES(?,?)',[('total',str(total)),('done',str(done))]);self.db.commit()
    def totals(self):
        values=dict(self.db.execute("SELECT name,value FROM config WHERE name IN ('total','done')"))
        return int(values.get('total','0')),int(values.get('done','0'))
    def destinations(self):return self.db.execute('SELECT key,path FROM destinations ORDER BY key').fetchall()
    def add_destination(self,key,path,create=False):
        key=key.lower().strip();path=Path(path).absolute()
        if len(key)!=1 or not key.isalnum():raise ValueError('Alege o singură literă/cifră pentru tastă')
        if key in ('x','z','s'):raise ValueError('X, Z, S sunt rezervate pentru delete, undo, skip')
        if path==self.root:raise ValueError('Destinația nu poate fi folderul sursă')
        if create:path.mkdir(parents=False,exist_ok=False)
        if not path.is_dir() or path.is_symlink():raise NotADirectoryError(path)
        self.db.execute('INSERT INTO destinations VALUES(?,?)',(key,str(path)));self.db.commit()
    def remove_destination(self,key):self.db.execute('DELETE FROM destinations WHERE key=?',(key,));self.db.commit()
    def apply(self,item_id,action,ctx):
        row=self.current()
        if not row or row[0]!=item_id:raise ValueError('Selecția s-a schimbat; reîncarcă preview')
        _,path,_=row;src=Path(path);op=None
        # Remember planned action in journal before moving a file; never implicitly delete.
        with Journal(self.state/'journal.sqlite3') as journal:
            if action=='x':op=journal.delete(src,self.root,ctx)
            elif action!='s':
                dest=self.db.execute('SELECT path FROM destinations WHERE key=?',(action,)).fetchone()
                if not dest:raise ValueError('Tastă fără destinație')
                op=journal.move(src,available(Path(dest[0])/src.name),ctx)
        self.db.execute("UPDATE items SET state=?,op=? WHERE id=?",('skipped' if action=='s' else 'processed',op,item_id));self.db.execute("UPDATE config SET value=CAST(value AS INTEGER)+1 WHERE name='done'");self.db.commit()
    def undo(self,ctx):
        row=self.db.execute("SELECT id,path,state,op FROM items WHERE state!='pending' ORDER BY id DESC LIMIT 1").fetchone()
        if not row:return
        item,path,status,op=row
        if op is not None:
            with Journal(self.state/'journal.sqlite3') as journal:
                if journal.undo(ctx,op)=='Nicio operațiune de anulat.' and not Path(path).exists():raise ValueError('Operațiunea nu mai poate fi anulată')
        self.db.execute("UPDATE items SET state='pending',op=NULL WHERE id=?",(item,));self.db.execute("UPDATE config SET value=CAST(value AS INTEGER)-1 WHERE name='done'");self.db.commit()
    def preview(self,ctx):
        row=self.current(); data=None;error=''
        if row:
            try:
                ctx.check();data=ffmpeg(['-i',row[1],'-frames:v','1','-vf','scale=640:480:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','png','-'],ctx,timeout=20)
            except Exception as e:
                from .jobs import Cancelled
                if isinstance(e,Cancelled):raise
                error=str(e)[:250]
        total,done=self.totals()
        return {'row':row,'image':data,'error':error,'total':total,'done':done or 0,'destinations':self.destinations()}
    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
