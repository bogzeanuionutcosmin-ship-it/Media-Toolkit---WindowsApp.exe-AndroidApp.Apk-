"""Disk-backed serial conversion jobs, immutable source identities and safe restart.

A verified output is journaled before no-clobber publication; moving the source
has a second intent bound to the existing shared file journal. Recovery never
re-encodes a published output or guesses the outcome of an ambiguous move.
"""
from dataclasses import asdict
import csv
import json
from pathlib import Path
import os
import sqlite3
import tempfile

from .catalog import entries
from .converter import Options,validate_options,convert_item,PartialConversion
from .engine import MediaError
from .files import Journal,identity,available,verified_presence,_journal_lock,direct_directory_identity
from .jobs import Cancelled,PROFILES

TERMINAL=('converted','corrupt-empty','corrupt-confirmed','output-only','failed','held')
OPEN=('running','prepared','moving','quarantining')


def _matches(path,encoded):
    try:return bool(path and encoded and Path(path).is_file() and identity(path)==json.loads(encoded))
    except (OSError,ValueError,TypeError):return False


class ConversionQueue:
    def __init__(self,state):
        self.state=Path(state).absolute();self.state.mkdir(parents=True,exist_ok=True)
        self.path=self.state/'conversion-queue.sqlite3'
        self.db=sqlite3.connect(self.path,timeout=.25)
        try:
            self.db.row_factory=sqlite3.Row
            self.db.execute('PRAGMA cache_size=-8192');self.db.execute('PRAGMA temp_store=FILE');self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
            self.db.executescript('''CREATE TABLE IF NOT EXISTS jobs(
                id INTEGER PRIMARY KEY,source TEXT NOT NULL,destination TEXT NOT NULL,ext TEXT NOT NULL,options TEXT NOT NULL,
                profile TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'queued',inventory INTEGER NOT NULL DEFAULT 0,
                report TEXT,detail TEXT DEFAULT '',inventory_errors INTEGER NOT NULL DEFAULT 0,created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS items(
                id INTEGER PRIMARY KEY,job INTEGER NOT NULL,path TEXT NOT NULL,ident TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',output TEXT,output_ident TEXT,original TEXT,floor INTEGER,
                mode TEXT DEFAULT '',size INTEGER DEFAULT 0,detail TEXT DEFAULT '',UNIQUE(job,path));
                CREATE INDEX IF NOT EXISTS conversion_item_state ON items(job,status,id);
                CREATE INDEX IF NOT EXISTS conversion_item_order ON items(job,id);''')
        except BaseException:
            self.db.close();raise

    def create(self,source,destination,ext,options,profile='Echilibrat'):
        if profile not in PROFILES:raise ValueError('Profil invalid')
        validate_options(ext,options)
        row=self.db.execute('INSERT INTO jobs(source,destination,ext,options,profile) VALUES(?,?,?,?,?)',
           (str(Path(source).absolute()),str(Path(destination).absolute()),ext,json.dumps(asdict(options)),profile))
        self.db.commit();return row.lastrowid

    def job(self,job):
        r=self.db.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
        if r is None:raise ValueError('Lucrare inexistentă')
        return r

    def recent(self,before=None,limit=100):
        return [dict(r) for r in self.db.execute('SELECT id,source,destination,ext,profile,status,detail,report FROM jobs WHERE id<? ORDER BY id DESC LIMIT ?',
            (before if before is not None else 2**63-1,min(100,max(1,limit))))]

    def _job_state(self,job,state,detail='',report=None):
        self.db.execute('UPDATE jobs SET status=?,detail=?,report=COALESCE(?,report) WHERE id=?',(state,detail,report,job));self.db.commit()

    def cancel_waiting(self,job):
        # If run() has already claimed the job, only cooperative cancellation
        # through Worker is allowed. Atomic condition avoids a start race.
        row=self.db.execute("UPDATE jobs SET status='cancelled',detail='Anulat înainte de reluare; fișiere păstrate' WHERE id=? AND status IN ('queued','paused','interrupted','failed')",(job,))
        self.db.commit()
        return row.rowcount==1

    def _update(self,item,status,**values):
        valid={'output','output_ident','original','floor','mode','size','detail'}
        if set(values)-valid:raise ValueError('Câmp de checkpoint invalid')
        args=[status,*values.values(),item]
        self.db.execute('UPDATE items SET status=?'+''.join(','+k+'=?' for k in values)+' WHERE id=?',args);self.db.commit()

    def _reset(self,item):
        self._update(item,'pending',output=None,output_ident=None,original=None,floor=None,mode='',size=0,detail='Reluare sigură înainte de publicare')

    def _item(self,item):return self.db.execute('SELECT * FROM items WHERE id=?',(item,)).fetchone()

    def _inventory(self,r,ctx,pause):
        source=Path(r['source']);job=r['id'];batch=[];errors=0;seen=0
        def error(path,exc):
            nonlocal errors
            if Path(path).absolute()==source.absolute():
                raise ValueError(f'Folder sursă inaccesibil: {source}') from exc
            errors+=1
        def flush():
            self.db.executemany('INSERT OR IGNORE INTO items(job,path,ident) VALUES(?,?,?)',batch);self.db.commit();batch.clear()
        class InventoryPaused(Exception):pass
        def check():
            ctx.check()
            if pause.is_set():raise InventoryPaused()
        try:
            if source.is_file():
                files=(source,)
            else:
                direct_directory_identity(source)
                files=(Path(row[0]) for row in entries(source,False,error,check=check) if row[3]=='video')
            for path in files:
                check()
                try:
                    expected=identity(path)
                    batch.append((job,str(path.absolute()),json.dumps(expected)));seen+=1
                except (OSError,ValueError):errors+=1
                if len(batch)>=ctx.profile.scan_batch:flush();ctx.progress(seen,None,'Inventar conversie salvat')
            check()
        except InventoryPaused:
            flush();return False
        flush()
        self.db.execute('UPDATE jobs SET inventory=1,detail=?,inventory_errors=? WHERE id=?',(f'Inventar: {seen}, erori acces: {errors}',errors,job));self.db.commit()
        return True

    def _counts(self,job):
        return dict(self.db.execute('SELECT status,COUNT(*) FROM items WHERE job=? GROUP BY status',(job,)).fetchall())

    def _report(self,job,ctx):
        fd,name=tempfile.mkstemp(prefix=f'conversion-{job}-',suffix='.csv',dir=self.state)
        try:
            with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f);w.writerow(['sursă','rezultat','original / destinație planificată','stare','mod','octeți rezultat','detalii'])
                for row in self.db.execute('SELECT path,output,original,status,mode,size,detail FROM items WHERE job=? ORDER BY id',(job,)):
                    ctx.check();w.writerow(row)
            return name
        except BaseException:
            Path(name).unlink(missing_ok=True);raise

    def export_report(self,job,ctx):
        self.job(job)
        name=self._report(job,ctx)
        self.db.execute('UPDATE jobs SET report=? WHERE id=?',(name,job));self.db.commit();return name

    def _complete_original(self,r,job,ctx,journal):
        """Only after the exact previously verified output is still present."""
        src=Path(r['path']);desired=Path(job['destination'])/src.name
        if not _matches(r['output'],r['output_ident']) or not _matches(src,r['ident']):
            self._update(r['id'],'held',detail='Rezultat/sursă schimbată; nu se repetă și nu se mută nimic');return
        if desired==src:
            self._update(r['id'],'converted',original=str(src),detail='Rezultat recuperat; original în destinație');return
        original=available(desired);floor=journal.db.execute('SELECT COALESCE(MAX(id),0) FROM operations').fetchone()[0]
        self._update(r['id'],'moving',original=str(original),floor=floor)
        journal.move(src,original,ctx,kind='converter-original',expected=json.loads(r['ident']))
        self._update(r['id'],'converted',detail='Rezultat verificat anterior; original mutat la reluare')

    def _recover(self,r,job,ctx):
        item=r['id'];status=r['status'];src=r['path'];intact=_matches(src,r['ident'])
        if status=='running':
            if intact:self._reset(item)
            else:self._update(item,'held',detail='Sursă schimbată/lipsă în timpul întreruperii')
            return
        if status=='prepared':
            if not verified_presence(r['output']) and intact:self._reset(item);return
            if not _matches(r['output'],r['output_ident']) or not intact:
                self._update(item,'held',detail='Publicare neconcludentă; verifică fișierele');return
            with Journal(self.state/'journal.sqlite3') as journal:self._complete_original(r,job,ctx,journal)
            return
        with Journal(self.state/'journal.sqlite3') as journal:
            journal.reconcile(ctx)
            kind='converter-original' if status=='moving' else ('corrupt-confirmed' if json.loads(r['ident'])[2] else 'corrupt-empty')
            record=journal.db.execute('SELECT id,state FROM operations WHERE id>? AND src=? AND dst=? AND before=? AND kind=? ORDER BY id DESC LIMIT 1',
                                      (r['floor'],src,r['original'],r['ident'],kind)).fetchone()
            if status=='moving' and not _matches(r['output'],r['output_ident']):
                self._update(item,'held',detail='Rezultat publicat schimbat/lipsă; nu se reia mutarea');return
            if record and record[1]=='confirmed' and journal.confirmed_at(record[0],src,r['original'],r['ident'],kind):
                self._update(item,'converted' if status=='moving' else kind,detail='Confirmat din jurnal după întrerupere');return
            if intact and (record is None or record[1]=='aborted'):
                if status=='quarantining':self._reset(item)
                else:self._complete_original(r,job,ctx,journal)
                return
            self._update(item,'held',detail='Mutare întreruptă neconcludentă; verifică jurnalul. Fără reluare automată.')

    def _convert(self,r,job,ctx,options):
        item=r['id'];src=Path(r['path'])
        if not _matches(src,r['ident']):
            self._update(item,'held',detail='Identitate diferită de inventar; fișier nemodificat');return
        self._update(item,'running')
        def checkpoint(phase,**values):self._update(item,phase,**values)
        try:
            result=convert_item(src,job['destination'],job['ext'],ctx,self.state,options,src.parent,
                                json.loads(r['ident']),checkpoint=checkpoint)
            original=str(result.original) if result.original else self._item(item)['original']
            self._update(item,result.status,output=str(result.output) if result.output else None,original=original,
                         mode=result.mode,size=result.size,detail=result.detail)
        except PartialConversion as e:
            result=e.result
            # A verified output exists, but the original-move outcome may be
            # uncertain; retain checkpoint and explicit partial status.
            self._update(item,'output-only',detail=result.detail)
        except Cancelled:raise
        except (OSError,ValueError,MediaError,RuntimeError) as e:
            row=self._item(item)
            phase=row['status']
            if phase in ('moving','quarantining'):
                self._update(item,'held',detail=str(e)[:1000])
            elif phase=='prepared':
                if _matches(row['output'],row['output_ident']):
                    self._update(item,'output-only',detail=str(e)[:1000])
                else:self._update(item,'held',detail='Publicare neconfirmată: '+str(e)[:900])
            else:self._update(item,'failed',detail=str(e)[:1000])

    def run(self,job_id,ctx,pause):
        # Exclusive conversion lease across application instances; ordinary
        # queue reads and enqueues use short SQLite commits without this lock.
        lease=_journal_lock(self.path)
        try:
            job=self.job(job_id)
            if job['status'] in ('completed','completed-with-issues','cancelled'):return 'Lucrare deja închisă.'
            if job['profile']!=ctx.profile.name:raise ValueError('Profilul lucrării salvate diferă')
            # Claim against a concurrent cancellation of a waiting job.
            claimed=self.db.execute("UPDATE jobs SET status='running' WHERE id=? AND status NOT IN ('completed','completed-with-issues','cancelled')",(job_id,))
            self.db.commit()
            if not claimed.rowcount:return 'Lucrare anulată.'
            try:
                if pause.is_set() or not job['inventory'] and not self._inventory(job,ctx,pause):
                    self._job_state(job_id,'paused','Inventar în așteptare');return 'Coadă în pauză.'
                options=Options(**json.loads(job['options']))
                # Normally only the most recent item is in flight. Iterate in
                # bounded pages and reconcile before processing new files.
                while not pause.is_set():
                    ctx.check()
                    r=self.db.execute("SELECT * FROM items WHERE job=? AND status IN ('running','prepared','moving','quarantining') ORDER BY id LIMIT 1",(job_id,)).fetchone()
                    if not r:break
                    try:self._recover(r,job,ctx)
                    except Cancelled:raise
                    except (OSError,ValueError,MediaError,RuntimeError) as e:self._update(r['id'],'held',detail='Recuperare neconcludentă: '+str(e)[:900])
                counts=self._counts(job_id);total=sum(counts.values());done=sum(counts.get(s,0) for s in TERMINAL)
                while not pause.is_set():
                    ctx.check()
                    r=self.db.execute("SELECT * FROM items WHERE job=? AND status='pending' ORDER BY id LIMIT 1",(job_id,)).fetchone()
                    if not r:break
                    ctx.batch_file=(done,total,Path(r['path']).name)
                    try:self._convert(r,job,ctx,options)
                    finally:ctx.batch_file=None
                    ctx.file_percent=100
                    done+=1
                    ctx.progress(done,total,f'Conversii procesate: {done}/{total}')
                counts=self._counts(job_id);detail='; '.join(f'{k}: {v}' for k,v in sorted(counts.items())) or 'Niciun fișier eligibil'
                remaining=sum(counts.get(s,0) for s in ('pending',*OPEN))
                errors=self.job(job_id)['inventory_errors']
                if errors:detail+=f'; erori inventar: {errors}'
                status='paused' if remaining else 'completed-with-issues' if errors or any(counts.get(s,0) for s in ('held','failed','output-only','corrupt-empty','corrupt-confirmed')) else 'completed'
                report=self._report(job_id,ctx)
                self._job_state(job_id,status,detail,report)
                return f'Lucrare {job_id}: {status}; {detail}. Raport: {report}'
            except Cancelled:
                self._job_state(job_id,'interrupted','Întrerupt; starea activă se verifică la reluare');raise
            except Exception as e:
                self._job_state(job_id,'failed',str(e)[:1000]);raise
        finally:lease.close()

    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
