"""Recoverable, no-overwrite file operations. Never remove originals without verified destination."""
from pathlib import Path
import errno
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
from .windows_sharing import retry_rename


def identity(path):
    p = Path(path)
    if p.is_symlink():
        raise ValueError(f'Link neacceptat: {p}')
    s = p.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def occupied(path):
    return os.path.lexists(path)


def verified_presence(path):
    # Unlike lexists, preserve permission and I/O errors as uncertainty.
    try:os.lstat(path);return True
    except FileNotFoundError:return False


def digest(path, ctx):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(1024 * 1024):
            ctx.check(); h.update(block)
    return h.hexdigest()


def publish_file(source, dest):
    """No-clobber publication, even if another file appears after the initial check."""
    if os.name == 'nt':
        os.rename(source, dest)  # Windows rename fails when dest exists.
    else:
        os.link(source, dest, follow_symlinks=False)
        os.unlink(source)


def move_file(source, dest, ctx, expected):
    source, dest = Path(source), Path(dest)
    ctx.check()
    if not source.is_file() or identity(source) != expected:
        raise ValueError(f'Fișier schimbat sau indisponibil: {source}')
    if occupied(dest):
        raise FileExistsError(dest)
    # Reject redirecting destination parents; user-selected root must be direct.
    for parent in (dest.parent, *dest.parent.parents):
        if parent.is_symlink() or (hasattr(os.path, 'isjunction') and os.path.isjunction(parent)):
            raise ValueError(f'Destinație redirecționată: {parent}')
    direct_directory_identity(source.absolute().parent)
    dest.parent.mkdir(parents=True, exist_ok=True)
    def recheck():
        ctx.check()
        direct_directory_identity(source.absolute().parent)
        if identity(source)!=expected:raise ValueError('Fișierul s-a schimbat înaintea mutării')
        if occupied(dest):raise FileExistsError(dest)
        for parent in (dest.parent,*dest.parent.parents):
            if parent.is_symlink() or (hasattr(os.path,'isjunction') and os.path.isjunction(parent)):
                raise ValueError(f'Destinație redirecționată: {parent}')
    try:
        retry_rename(lambda:publish_file(source,dest),recheck)
        return identity(dest)
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, 'winerror', None) != 17:
            raise
    # Across volumes: verified staged copy, then publish, then remove old file.
    fd, temp = tempfile.mkstemp(prefix='.mt-copy-', dir=dest.parent)
    temp = Path(temp)
    try:
        h = hashlib.sha256()
        with os.fdopen(fd, 'wb') as out, source.open('rb') as inp:
            while block := inp.read(1024 * 1024):
                ctx.check(); out.write(block); h.update(block)
            out.flush(); os.fsync(out.fileno())
        if digest(temp, ctx) != h.hexdigest() or identity(source) != expected:
            raise ValueError('Verificarea copiei a eșuat sau sursa s-a schimbat')
        shutil.copystat(source, temp)
        recheck()
        staged = identity(temp)
        publish_file(temp, dest)
        ctx.check()
        if identity(dest) != staged or identity(source) != expected:
            raise ValueError('Sursa s-a schimbat; am păstrat ambele exemplare')
        source.unlink()
        return staged
    finally:
        temp.unlink(missing_ok=True)


FOLDER_KINDS=frozenset(('folder-rename','folder-delete'))


def direct_directory_identity(path):
    """Stable directory ID; all path components must be real directories."""
    path=Path(path).absolute()
    for part in (path,*path.parents):
        if not part.is_dir() or part.is_symlink() or (hasattr(os.path,'isjunction') and os.path.isjunction(part)):
            raise ValueError(f'Folder indisponibil sau redirecționat: {part}')
    stat=path.stat()
    if not stat.st_ino:raise ValueError('Identitate folder indisponibilă')
    # NTFS creation time is unchanged by rename/content additions; helps
    # distinguish a reused file identifier from the original directory.
    created=getattr(stat,'st_birthtime_ns',None)
    if created is None and os.name=='nt':created=stat.st_ctime_ns
    return [stat.st_dev,stat.st_ino]+([created] if created is not None else [])


def _rename_directory_noreplace(src,dst):
    if os.name=='nt':
        os.rename(src,dst) # Windows fails when the destination exists
    elif __import__('sys').platform.startswith('linux'):
        # Never use POSIX rename() which can silently replace an empty folder.
        import ctypes
        libc=ctypes.CDLL(None,use_errno=True)
        rename=getattr(libc,'renameat2',None)
        if rename is None:raise OSError('Atomic no-replace directory rename unavailable')
        rename.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        rename.restype=ctypes.c_int
        if rename(-100,os.fsencode(src),-100,os.fsencode(dst),1):
            error=ctypes.get_errno()
            raise OSError(error,os.strerror(error),str(dst))
    else:raise OSError('Atomic no-replace directory rename unavailable')


def move_directory(src,dst,ctx,expected):
    """Same-volume rename of a directory tree; never recursively copy/delete."""
    src,dst=Path(src).absolute(),Path(dst).absolute()
    ctx.check()
    if direct_directory_identity(src)!=expected:raise ValueError('Folderul s-a schimbat')
    if dst==src or src in dst.parents:raise ValueError('Destinație folder invalidă')
    if verified_presence(dst):raise FileExistsError(dst)
    # Quarantine parent may already exist; refuse redirecting components before
    # mkdir as well as after it. No directory tree is traversed.
    parent=dst.parent
    existing=parent
    while not verified_presence(existing):existing=existing.parent
    direct_directory_identity(existing)
    parent.mkdir(parents=True,exist_ok=True)
    target=direct_directory_identity(parent)
    if target[0]!=expected[0]:raise ValueError('Mutarea folderului între volume nu este permisă')
    ctx.check()
    if direct_directory_identity(src)!=expected:raise ValueError('Folderul s-a schimbat')
    _rename_directory_noreplace(src,dst)
    if direct_directory_identity(dst)!=expected:raise ValueError('Identitate după redenumire neconcludentă')
    return expected


def _record_identity(path,kind):
    if kind in FOLDER_KINDS:return direct_directory_identity(path)
    if not Path(path).is_file():raise ValueError('Fișier indisponibil')
    return identity(path)


def _journal_lock(path):
    """Exclude other application processes during file/journal transactions."""
    lock=path.with_suffix(path.suffix+'.lock').open('a+b')
    try:
        # Windows locks a real byte. Keep the lock file, not just its pathname,
        # stable across process restarts.
        if lock.seek(0,os.SEEK_END)==0:
            lock.write(b'0');lock.flush()
        lock.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        return lock
    except OSError as e:
        lock.close()
        raise RuntimeError('Jurnal ocupat de o altă instanță. Închide cealaltă aplicație.') from e


class Journal:
    def __init__(self, path):
        path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
        self.lock=_journal_lock(path)
        self.db=None
        try:
            self.db=sqlite3.connect(path,timeout=5)
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('CREATE TABLE IF NOT EXISTS operations(id INTEGER PRIMARY KEY,'
                'kind TEXT NOT NULL,src TEXT NOT NULL,dst TEXT NOT NULL,before TEXT NOT NULL,'
                'after TEXT,state TEXT NOT NULL,error TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP)')
            self.db.execute('CREATE INDEX IF NOT EXISTS operations_state ON operations(state,id)')
            self.db.execute('CREATE INDEX IF NOT EXISTS operations_paths ON operations(src,dst,id)')
            self.db.commit()
        except Exception:
            if self.db is not None:self.db.close()
            self.lock.close()
            raise

    def move(self, src, dst, ctx, kind='move', expected=None):
        src, dst = Path(src).absolute(), Path(dst).absolute()
        before = identity(src)
        if expected is not None and before != expected:
            raise ValueError('Fișierul s-a schimbat de la inventariere')
        if occupied(dst):
            raise FileExistsError(dst)
        ctx.check()
        row = self.db.execute('INSERT INTO operations(kind,src,dst,before,state) VALUES(?,?,?,?,?)',
                              (kind,str(src),str(dst),json.dumps(before),'planned')).lastrowid
        self.db.commit()
        try:
            after = move_file(src,dst,ctx,before)
            self.db.execute('UPDATE operations SET state=?,after=? WHERE id=?',('confirmed',json.dumps(after),row))
            self.db.commit()
        except Exception as e:
            self.db.execute('UPDATE operations SET state=?,error=? WHERE id=?',('uncertain',str(e),row))
            self.db.commit(); raise
        return row

    def move_directory(self,src,dst,ctx,kind='folder-rename',expected=None):
        if kind not in FOLDER_KINDS:raise ValueError('Tip folder invalid')
        src,dst=Path(src).absolute(),Path(dst).absolute()
        before=direct_directory_identity(src)
        if expected is not None and before!=expected:raise ValueError('Folderul s-a schimbat')
        if verified_presence(dst):raise FileExistsError(dst)
        ctx.check()
        row=self.db.execute('INSERT INTO operations(kind,src,dst,before,state) VALUES(?,?,?,?,?)',
                            (kind,str(src),str(dst),json.dumps(before),'planned')).lastrowid
        self.db.commit()
        try:
            after=move_directory(src,dst,ctx,before)
            self.db.execute("UPDATE operations SET state='confirmed',after=? WHERE id=?",(json.dumps(after),row))
            self.db.commit()
        except Exception as e:
            self.db.execute("UPDATE operations SET state='uncertain',error=? WHERE id=?",(str(e),row));self.db.commit();raise
        return row

    def _guard_folder_undo(self,op,dst,ctx):
        # If later operations refer to this renamed subtree, undo those first.
        # Otherwise their recorded file paths would become stale. Scan only
        # operations newer than the folder, in bounded pages, without decoding.
        base=os.path.normcase(os.path.normpath(dst))
        last=op
        while True:
            rows=self.db.execute("SELECT id,src,dst FROM operations WHERE id>? AND state IN ('confirmed','planned','undoing','uncertain') ORDER BY id LIMIT 256",(last,)).fetchall()
            if not rows:return
            for number,src,target in rows:
                ctx.check();last=number
                for path in (src,target):
                    normalized=os.path.normcase(os.path.normpath(path))
                    if normalized==base or normalized.startswith(base+os.sep):
                        raise ValueError('Anulează mai întâi operațiunile ulterioare din acest folder.')

    def delete(self, src, root, ctx):
        src = Path(src)
        return self.move(src,Path(root)/'.media-toolkit-trash'/uuid.uuid4().hex/src.name,ctx,'delete')

    def undo(self, ctx, operation=None):
        clause = ' AND id=?' if operation is not None else ''
        args = (operation,) if operation is not None else ()
        row = self.db.execute(f"SELECT id,src,dst,after,kind FROM operations WHERE state='confirmed'{clause} ORDER BY id DESC LIMIT 1",args).fetchone()
        if row is None:
            return 'Nicio operațiune de anulat.'
        op,src,dst,after,kind = row
        if occupied(src) or not occupied(dst) or _record_identity(dst,kind) != json.loads(after):
            raise ValueError('Conflict undo: fișierele s-au schimbat. Nu am suprascris nimic.')
        if kind in FOLDER_KINDS:self._guard_folder_undo(op,dst,ctx)
        self.db.execute("UPDATE operations SET state='undoing' WHERE id=?",(op,)); self.db.commit()
        try:
            (move_directory if kind in FOLDER_KINDS else move_file)(dst,src,ctx,json.loads(after))
            self.db.execute("UPDATE operations SET state='undone' WHERE id=?",(op,)); self.db.commit()
        except Exception as e:
            self.db.execute("UPDATE operations SET state='uncertain',error=? WHERE id=?",(str(e),op)); self.db.commit(); raise
        return f'Operațiunea {op} anulată.'

    def reconcile(self,ctx):
        """Recover only provable metadata states. Never move or delete files.

        Across-volume copies whose original file identifier changed, two
        present paths, missing paths or changed contents require manual review.
        The exclusive journal lock prevents examining a live writer.
        """
        counts={'confirmed':0,'aborted':0,'undone':0,'uncertain':0}
        last=0;done=0
        while True:
            rows=self.db.execute("SELECT id,src,dst,before,after,kind FROM operations WHERE id>?"
                " AND state IN ('planned','undoing','uncertain') ORDER BY id LIMIT 256",(last,)).fetchall()
            if not rows:break
            for op,src,dst,before,after,kind in rows:
                ctx.check();last=op
                verdict='uncertain';error='Identitate sau prezență neconcludentă; verificare manuală.'
                try:
                    src_exists=verified_presence(src);dst_exists=verified_presence(dst)
                    expected=json.loads(after if after is not None else before)
                    if src_exists and not dst_exists and _record_identity(src,kind)==expected:
                        verdict='undone' if after is not None else 'aborted'
                    elif dst_exists and not src_exists and _record_identity(dst,kind)==expected:
                        verdict='confirmed'
                        if after is None:after=before
                    if verdict!='uncertain':error=None
                except (OSError,ValueError,TypeError):
                    pass
                self.db.execute('UPDATE operations SET state=?,after=?,error=? WHERE id=?',(verdict,after,error,op))
                self.db.commit();counts[verdict]+=1;done+=1
                ctx.progress(done,None,'Verificare jurnal · nicio mutare')
        return counts

    def confirmed_at(self,op,src,dst,before,kind=None):
        """Verify a journal record against the live destination and absent source."""
        row=self.db.execute('SELECT src,dst,before,after,state,kind FROM operations WHERE id=?',(op,)).fetchone()
        if not row or row[:3]!=(src,dst,before) or row[4]!='confirmed' or (kind is not None and row[5]!=kind):
            return False
        try:
            return not verified_presence(src) and _record_identity(dst,row[5])==json.loads(row[3])
        except (OSError,ValueError,TypeError):
            return False

    def unresolved(self):
        return self.db.execute("SELECT COUNT(*) FROM operations WHERE state IN ('planned','undoing','uncertain')").fetchone()[0]

    def close(self):
        try:self.db.close()
        finally:self.lock.close()
    def __enter__(self): return self
    def __exit__(self,*exc): self.close()


def available(dest):
    """Deterministic collision suffix, no overwrite even with concurrent creation."""
    p = Path(dest); i = 1
    while occupied(p):
        p = Path(dest).with_name(f'{Path(dest).stem} ({i}){Path(dest).suffix}')
        i += 1
    return p


def route_empty_media(src,root,journal,ctx,expected=None):
    """Only a demonstrably empty regular input is automatically classified here.
    Unsupported codecs and failed probes must not be equated with corruption.
    """
    src=Path(src).absolute();root=Path(root).absolute();ident=identity(src)
    if expected is not None and ident!=expected:raise ValueError('Fișier schimbat')
    if ident[2]!=0:return False
    destination=root/'Corupte'/src.name
    if src==destination:return True
    journal.move(src,available(destination),ctx,kind='corrupt-empty',expected=ident)
    return True


def history_page(path, before=None, conflicts=False):
    """Read a short snapshot without acquiring the writer lease or opening media."""
    path = Path(path).absolute()
    if not verified_presence(path):
        return []
    if path.is_symlink():
        raise ValueError('Jurnal redirecționat')
    db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=0)
    try:
        where = " AND state IN ('uncertain','planned','undoing')" if conflicts else ''
        return db.execute('SELECT id,created,state,kind,src,dst,error FROM operations '
                          'WHERE id < ?'+where+' ORDER BY id DESC LIMIT 51',
                          (before if before is not None else 2**63-1,)).fetchall()
    finally:
        db.close()
