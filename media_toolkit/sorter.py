"""Persistent, indexed sort sessions. At most one preview buffer is retained by the UI."""
from pathlib import Path
import hashlib
import json
import math
import uuid
import os
import sqlite3
from .catalog import entries
from .files import Journal, available, identity, verified_presence
from .engine import ffmpeg, probe
from .jobs import Cancelled
from .sorter_folders import FolderActions,plain_folder_name,same_path
from .files import direct_directory_identity


class SortSession(FolderActions):
    def __init__(self,state,root):
        self.state=Path(state);self.root=Path(root).absolute();self.state.mkdir(parents=True,exist_ok=True)
        key=hashlib.sha256(os.path.normcase(str(self.root)).encode()).hexdigest()
        self.db=sqlite3.connect(self.state/f'sorter-{key}.sqlite3')
        self.db.execute('PRAGMA cache_size=-8192');self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,path TEXT UNIQUE,kind TEXT,state TEXT DEFAULT 'pending',op INTEGER);
        CREATE INDEX IF NOT EXISTS pending ON items(state,id); CREATE INDEX IF NOT EXISTS processed ON items(id) WHERE state!='pending';
        CREATE INDEX IF NOT EXISTS processed_op ON items(op) WHERE state='processed';
        CREATE INDEX IF NOT EXISTS browsable_items ON items(id) WHERE state IN ('pending','skipped');
        CREATE TABLE IF NOT EXISTS destinations(key TEXT PRIMARY KEY,path TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS config(name TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS intent(slot INTEGER PRIMARY KEY CHECK(slot=1),item INTEGER,action TEXT,
          src TEXT,dst TEXT,ident TEXT,floor INTEGER,op INTEGER);''')

        self.init_folder_actions()

    def load(self,ctx,sync_folders=True):
        direct_directory_identity(self.root)
        if self.db.execute("SELECT 1 FROM config WHERE name='scan_complete'").fetchone():
            if not self.db.execute("SELECT 1 FROM config WHERE name='total'").fetchone():self._initialize_counts()
            self.recover(ctx);self.recover_folders(ctx,sync=sync_folders)
            return
        count=errors=0;batch=[]
        def fail(path,error):
            nonlocal errors
            if same_path(path,self.root):raise RuntimeError('Folder sursă inaccesibil; repetă inventarul') from error
            errors+=1
        for path,_,_,kind,_ in entries(self.root,False,fail,check=ctx.check):
            ctx.check();batch.append((path,kind));count+=1
            if len(batch)>=ctx.profile.scan_batch:
                self.db.executemany('INSERT OR IGNORE INTO items(path,kind) VALUES(?,?)',batch);self.db.commit();batch.clear();ctx.progress(count,None,f'Sortare: inventar {count}')
        self.db.executemany('INSERT OR IGNORE INTO items(path,kind) VALUES(?,?)',batch)
        self.db.execute("INSERT OR REPLACE INTO config VALUES('scan_complete','1')");self._initialize_counts()
        ctx.progress(count,None,f'Inventar Sorter: {count} fișiere, {errors} erori acces',force=True)

    def refresh_inventory(self,ctx):
        """Add unseen paths incrementally; preserve history and never replay a
        path previously sorted/skipped, even if an external program reused it.
        Missing/inaccessible entries remain reviewable rather than being
        silently classified as deleted."""
        direct_directory_identity(self.root)
        self.recover(ctx);self.recover_folders(ctx,sync=True)
        batch=[];seen=added=errors=0
        def fail(*_):
            nonlocal errors
            errors+=1
        def flush():
            nonlocal added
            if not batch:return
            row=self.db.executemany('INSERT OR IGNORE INTO items(path,kind) VALUES(?,?)',batch)
            new=row.rowcount
            self.db.execute("UPDATE config SET value=CAST(value AS INTEGER)+? WHERE name='total'",(new,))
            self.db.commit();added+=new;batch.clear()
        for path,_,_,kind,_ in entries(self.root,False,fail,check=ctx.check):
            ctx.check();batch.append((path,kind));seen+=1
            if len(batch)>=ctx.profile.scan_batch:
                flush();ctx.progress(seen,None,f'Inventar Sorter: {added} noi')
        flush()
        return f'Inventar: {added} fișiere noi; {seen-added} căi deja cunoscute; {errors} erori acces.'

    @staticmethod
    def _key(value):
        value=value.lower().strip()
        if len(value)!=1 or not value.isascii() or not value.isalnum():raise ValueError('Alege o singură literă A–Z sau cifră')
        return value

    def shortcuts(self):
        defaults={'skip':'s','delete':'x','undo':'z'}
        for name,value in self.db.execute("SELECT name,value FROM config WHERE name IN ('shortcut-skip','shortcut-delete','shortcut-undo')"):
            defaults[name.removeprefix('shortcut-')]=value
        return defaults

    def set_shortcuts(self,skip,delete,undo):
        keys={name:self._key(value) for name,value in (('skip',skip),('delete',delete),('undo',undo))}
        if len(set(keys.values()))!=3:raise ValueError('Tastele acțiunilor trebuie să fie diferite')
        if set(keys.values()) & {key for key,path in self.destinations()}:raise ValueError('Tastă folosită de un folder')
        self.db.executemany('INSERT OR REPLACE INTO config(name,value) VALUES(?,?)',
                           [('shortcut-'+name,value) for name,value in keys.items()]);self.db.commit()

    def current(self):
        # A manually selected item persists per source, including skipped
        # originals. Processed/moved/deleted items require explicit Undo.
        row=self.db.execute("""SELECT i.id,i.path,i.kind FROM items i JOIN config c
            ON i.id=CAST(c.value AS INTEGER) WHERE c.name='cursor'
            AND i.state IN ('pending','skipped')""").fetchone()
        return row or self.db.execute("SELECT id,path,kind FROM items WHERE state='pending' ORDER BY id LIMIT 1").fetchone()

    def item_state(self,item):
        row=self.db.execute('SELECT state FROM items WHERE id=?',(item,)).fetchone()
        return row[0] if row else None

    def navigate(self,direction,ctx):
        """Review still-present inventory entries without changing history.

        Missing entries remain visible for review. Actual mutation still
        requires the ordinary identity and journal checks.
        """
        if direction not in (-1,1):raise ValueError('Direcție invalidă')
        ctx.check();self.recover(ctx);self.recover_folders(ctx,sync=False)
        row=self.current()
        if row:
            query=("SELECT id FROM items WHERE state IN ('pending','skipped') AND id<? ORDER BY id DESC LIMIT 1"
                   if direction==-1 else
                   "SELECT id FROM items WHERE state IN ('pending','skipped') AND id>? ORDER BY id LIMIT 1")
            target=self.db.execute(query,(row[0],)).fetchone()
        elif direction==-1:
            target=self.db.execute("SELECT id FROM items WHERE state IN ('pending','skipped') ORDER BY id DESC LIMIT 1").fetchone()
        else:target=None
        if not target:return 'Nu există alt fișier disponibil în această direcție.'
        ctx.check()
        self.db.execute("INSERT OR REPLACE INTO config VALUES('cursor',?)",(str(target[0]),));self.db.commit()
        return 'Navigare fără mutare sau Undo.'

    def next_pending(self,item):
        return self.db.execute("SELECT id,path,kind FROM items WHERE state='pending' AND id>? ORDER BY id LIMIT 1",(item,)).fetchone()
    def _initialize_counts(self):
        total,done=self.db.execute("SELECT COUNT(*),COALESCE(SUM(CASE WHEN state!='pending' THEN 1 ELSE 0 END),0) FROM items").fetchone()
        self.db.executemany('INSERT OR REPLACE INTO config VALUES(?,?)',[('total',str(total)),('done',str(done))]);self.db.commit()
    def totals(self):
        values=dict(self.db.execute("SELECT name,value FROM config WHERE name IN ('total','done')"))
        return int(values.get('total','0')),int(values.get('done','0'))
    def destinations(self):return self.db.execute('SELECT key,path FROM destinations ORDER BY key').fetchall()
    def add_destination(self,key,path,create=False):
        key=self._key(key);path=Path(path).absolute()
        if key in self.shortcuts().values():raise ValueError('Tastă rezervată pentru acțiunile Sorter')
        if same_path(path,self.root):raise ValueError('Destinația nu poate fi folderul sursă')
        if create:
            if not same_path(path.parent,self.root):raise ValueError('Creează doar subfolder direct al sursei')
            plain_folder_name(path.name);direct_directory_identity(self.root)
        if any(same_path(raw,path) for _,raw in self.destinations()):raise ValueError('Destinație existentă')
        if self.db.execute('SELECT 1 FROM destinations WHERE key=? OR path=?',(key,str(path))).fetchone():
            raise ValueError('Tasta sau destinația există deja')
        if create:path.mkdir(parents=False,exist_ok=False)
        direct_directory_identity(path)
        self.db.execute('INSERT INTO destinations VALUES(?,?)',(key,str(path)));self.db.commit()
    def reassign_destination(self,old,new,ctx):
        """Change only a saved keyboard mapping, never a media path."""
        old,new=self._key(old),self._key(new)
        ctx.check();self.recover(ctx);self.recover_folders(ctx)
        row=self.db.execute('SELECT path FROM destinations WHERE key=?',(old,)).fetchone()
        if row is None:raise ValueError('Tastă fără destinație')
        if new in self.shortcuts().values():raise ValueError('Tastă rezervată pentru acțiunile Sorter')
        if old==new:return 'Tasta este deja asociată.'
        if self.db.execute('SELECT 1 FROM destinations WHERE key=?',(new,)).fetchone():
            raise ValueError('Noua tastă este deja asociată unui folder')
        direct_directory_identity(row[0]);ctx.check()
        with self.db:
            changed=self.db.execute('UPDATE destinations SET key=? WHERE key=? AND path=?',(new,old,row[0]))
            if changed.rowcount!=1:raise ValueError('Asocierea s-a schimbat; reîncarcă sesiunea')
        return f'Tasta {old.upper()} schimbată în {new.upper()}; nicio mutare.'

    def remove_destination(self,key):self.db.execute('DELETE FROM destinations WHERE key=?',(key,));self.db.commit()
    def _change_state(self,item,status,op=None):
        previous=self.db.execute('SELECT state FROM items WHERE id=?',(item,)).fetchone()
        if previous is None:raise ValueError('Fișierul nu mai aparține sesiunii')
        delta=int(status!='pending')-int(previous[0]!='pending')
        self.db.execute('UPDATE items SET state=?,op=? WHERE id=?',(status,op,item))
        self.db.execute("UPDATE config SET value=CAST(value AS INTEGER)+? WHERE name='done'",(delta,))
        self.db.execute('DELETE FROM intent WHERE slot=1')
        # After an actual operation return to the first pending item; an
        # explicit Undo selects its restored original for inspection.
        if status=='pending':
            self.db.execute("INSERT OR REPLACE INTO config VALUES('cursor',?)",(str(item),))
        else:
            self.db.execute("DELETE FROM config WHERE name='cursor'")
        self.db.commit()

    def _intent(self,item,action,src,dst,expected,floor,op=None):
        self.db.execute('INSERT INTO intent VALUES(1,?,?,?,?,?,?,?)',
                        (item,action,str(src),str(dst),json.dumps(expected),floor,op))
        self.db.commit()

    def recover(self,ctx):
        record=self.db.execute('SELECT item,action,src,dst,ident,floor,op FROM intent WHERE slot=1').fetchone()
        if record is None:return
        item,action,src,dst,ident,floor,op=record
        with Journal(self.state/'journal.sqlite3') as journal:
            journal.reconcile(ctx)
            expected=json.loads(ident)
            if action=='undo':
                row=journal.db.execute('SELECT before,after,state FROM operations WHERE id=?',(op,)).fetchone()
                if row and row[2]=='undone' and Path(src).is_file() and not verified_presence(dst) and identity(src)==expected:
                    self._change_state(item,'pending');return
                if row and row[2]=='confirmed' and journal.confirmed_at(op,src,dst,row[0]):
                    # Undo never took effect. Preserve the existing processed item.
                    self.db.execute('DELETE FROM intent');self.db.commit();return
            else:
                row=journal.db.execute('SELECT id,state FROM operations WHERE id>? AND src=? AND dst=? AND before=? AND kind=? ORDER BY id DESC LIMIT 1',
                    (floor,src,dst,ident,action)).fetchone()
                if row and row[1]=='confirmed' and journal.confirmed_at(row[0],src,dst,ident,action):
                    self._change_state(item,'processed',row[0]);return
                if (row is None or row[1] in ('aborted','undone')) and Path(src).is_file() and identity(src)==expected:
                    # No verified mutation took place (or it was undone). No replay.
                    self.db.execute('DELETE FROM intent');self.db.commit();return
        raise ValueError('Acțiune Sorter întreruptă și neclară. Verifică jurnalul și fișierele; nu se repetă automat.')

    def apply(self,item_id,action,ctx,expected=None):
        self.recover(ctx);self.recover_folders(ctx,sync=False)
        row=self.current()
        if not row or row[0]!=item_id:raise ValueError('Selecția s-a schimbat; reîncarcă preview')
        _,path,_=row;src=Path(path)
        # Canonical action tokens cannot collide with configurable destination
        # keys; legacy callers using s/x remain compatible when unassigned.
        if action in ('s','x') and not self.db.execute('SELECT 1 FROM destinations WHERE key=?',(action,)).fetchone():
            action={'s':'skip','x':'delete'}[action]
        if action=='skip':
            self._change_state(item_id,'skipped');return
        before=identity(src)
        if expected is not None and before!=expected:
            raise ValueError('Fișierul s-a schimbat după preview; reîncarcă înainte de mutare')
        if action=='delete':
            kind='delete';dest=self.root/'.media-toolkit-trash'/uuid.uuid4().hex/src.name
        else:
            target=self.db.execute('SELECT path FROM destinations WHERE key=?',(action,)).fetchone()
            if not target:raise ValueError('Tastă fără destinație')
            folder=Path(target[0])
            if not folder.is_dir() or folder.is_symlink() or (hasattr(os.path,'isjunction') and os.path.isjunction(folder)):
                raise ValueError('Folderul destinație nu mai este disponibil')
            kind='move';dest=available(folder/src.name)
        with Journal(self.state/'journal.sqlite3') as journal:
            if self.current()!=row or identity(src)!=before:
                raise ValueError('Selecția s-a schimbat înaintea mutării')
            floor=journal.db.execute('SELECT COALESCE(MAX(id),0) FROM operations').fetchone()[0]
            self._intent(item_id,kind,src,dest,before,floor)
            op=journal.move(src,dest,ctx,kind=kind,expected=before)
            self._change_state(item_id,'processed',op)

    def undo(self,ctx,kind=None):
        self.recover(ctx);self.recover_folders(ctx,sync=False)
        if kind not in (None,'move','delete','skip'):raise ValueError('Tip Undo invalid')
        if kind=='skip':
            row=self.db.execute("SELECT id FROM items WHERE state='skipped' ORDER BY id DESC LIMIT 1").fetchone()
            if row:self._change_state(row[0],'pending')
            return
        with Journal(self.state/'journal.sqlite3') as journal:
            if kind:
                # Indexed lookup of the latest operation of the requested type,
                # not a full list of processed media in memory.
                self.db.execute('ATTACH DATABASE ? AS undo_journal',(str(self.state/'journal.sqlite3'),))
                try:
                    row=self.db.execute("SELECT i.id,i.path,i.state,i.op FROM items i JOIN undo_journal.operations o ON i.op=o.id WHERE i.state='processed' AND o.kind=? ORDER BY i.op DESC LIMIT 1",(kind,)).fetchone()
                finally:self.db.execute('DETACH DATABASE undo_journal')
            else:
                row=self.db.execute("SELECT id,path,state,op FROM items WHERE state!='pending' ORDER BY id DESC LIMIT 1").fetchone()
            if not row:return
            item,path,status,op=row
            if op is not None:
                record=journal.db.execute('SELECT src,dst,before,after,state FROM operations WHERE id=?',(op,)).fetchone()
                if record and record[0]==path and record[4]=='undone' and Path(path).is_file() and identity(path)==json.loads(record[3]):
                    self._change_state(item,'pending');return
                if not record or record[0]!=path or record[4]!='confirmed' or not journal.confirmed_at(op,record[0],record[1],record[2]):
                    raise ValueError('Operațiunea nu mai poate fi anulată în siguranță; pentru un folder redenumit, anulează mai întâi redenumirea.')
                self._intent(item,'undo',record[0],record[1],json.loads(record[3]),0,op)
                journal.undo(ctx,op)
                self._change_state(item,'pending')
            else:self._change_state(item,'pending')

    def preview_exact(self,cache,item_id,expected,position,ctx,*,number=None,step=0):
        row=self.current()
        if not row or row[0]!=item_id or row[2]!='video':
            raise ValueError('Selecția video s-a schimbat; reîncarcă preview')
        data=cache.render(row[1],expected,position,ctx,number=number,step=step)
        total,done=self.totals()
        return dict(data,row=row,error='',total=total,done=done,destinations=self.destinations(),shortcuts=self.shortcuts(),item_state=self.item_state(item_id))

    def preview(self,ctx,seconds=0.,zoom=1.,metadata=None,*,row=None,cached=None):
        row=self.current() if row is None else row
        if row and cached and cached.get('row')==row and seconds==0 and zoom==1 and cached.get('image') and not cached.get('error'):
            ctx.check()
            try:
                if identity(row[1])==cached.get('identity'):
                    total,done=self.totals()
                    return dict(cached,total=total,done=done,destinations=self.destinations(),shortcuts=self.shortcuts(),item_state=self.item_state(row[0]))
            except (OSError,ValueError):pass
        data=None;error='';expected=None;duration=0.;fps=0.;position=0.
        if row:
            try:
                ctx.check();expected=identity(row[1])
                if row[2]=='video':
                    if metadata and metadata.get('identity')==expected:
                        duration,fps=metadata['duration'],metadata['fps']
                    else:
                        meta=probe(row[1],ctx)
                        duration=float(meta.get('duration') or 0);fps=float(meta.get('fps') or 0)
                    if not math.isfinite(duration) or duration<=0:duration=0.
                    if not math.isfinite(fps) or fps<=0:fps=0.
                    seconds=float(seconds)
                    if not math.isfinite(seconds):raise ValueError('Poziție invalidă')
                    position=max(0.,min(seconds,max(0.,duration-(1/fps if fps else .05))))
                zoom=float(zoom)
                if not math.isfinite(zoom):raise ValueError('Zoom invalid')
                zoom=max(1.,min(zoom,4.))
                filters='scale=420:320:force_original_aspect_ratio=decrease'
                if row[2]=='photo' and zoom>1:
                    filters=rf'format=rgb24,crop=max(1\,trunc(iw/{zoom})):max(1\,trunc(ih/{zoom})),'+filters
                seek=['-ss',f'{position:.6f}'] if position else []
                data=ffmpeg([*seek,'-i',row[1],'-map','0:V:0' if row[2]=='video' else '0:v:0','-frames:v','1','-vf',filters,'-f','image2pipe','-c:v','png','-'],ctx,timeout=20)
                if not data:raise ValueError('Cadrul nu a putut fi decodat')
                if identity(row[1])!=expected:
                    expected=None;data=None;raise ValueError('Fișier schimbat în timpul preview')
            except Cancelled:raise
            except Exception as e:
                error=str(e)[:250]
                # Permit explicit sorting by filename when decode fails, but
                # never authorize movement of a changed/missing preview file.
                try:
                    if expected is not None and identity(row[1])!=expected:expected=None
                except (OSError,ValueError):expected=None
                if expected is None:data=None
        total,done=self.totals()
        return {'row':row,'image':data,'error':error,'total':total,'done':done or 0,'destinations':self.destinations(),
                'identity':expected,'duration':duration,'fps':fps,'position':position,'zoom':zoom,'shortcuts':self.shortcuts(),
                'item_state':self.item_state(row[0]) if row else None}
    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
