"""Streaming filesystem enumeration and disk-backed catalog, isolated per job."""
from pathlib import Path
import os
import sqlite3
import tempfile

VIDEO = frozenset('.mp4 .mkv .avi .mov .qt .webm .m4v .mts .m2ts .ts .wmv .flv .3gp .3gpp .mpg .mpeg .m1v .vob .ogv .asf .rm .rmvb .mxf .f4v .mpe'.split())
PHOTO = frozenset('.jpg .jpeg .png .webp .gif .bmp .tiff .tif .heic .heif .avif .ico .dng .raw .cr2 .nef .arw .jxl'.split())
EXCLUDED = frozenset(s.casefold() for s in ('Duplicate exacte','Duplicate probabile','Duplicate posibile','Corupte','Originale','Fixate','.media-toolkit-trash','Media Toolkit Results'))


def entries(root: Path, recursive=False, on_error=lambda path, error: None, *, check=lambda: None):
    """No listdir, no traversal of links or junctions, bounded by directory depth."""
    isjunction = getattr(os.path, 'isjunction', None)

    def walk(directory):
        check()
        try:
            with os.scandir(directory) as stream:
                for entry in stream:
                    # Even skipped non-media entries must be cancellable.
                    check()
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if not recursive or entry.name.casefold() in EXCLUDED:
                                continue
                            # A junction check can require a separate path lookup on Windows.
                            if not isjunction or not isjunction(entry.path):
                                yield from walk(entry.path)
                            continue
                        ext = Path(entry.name).suffix.lower()
                        if ext not in VIDEO and ext not in PHOTO:
                            continue
                        if entry.is_file(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            yield (str(Path(entry.path).absolute()), stat.st_size, stat.st_mtime_ns,
                                   'video' if ext in VIDEO else 'photo', ext)
                    except OSError as e:
                        on_error(entry.path, e)
        except OSError as e:
            on_error(directory, e)
    yield from walk(root)
    check()


class Catalog:
    def __init__(self, state_dir: Path):
        state_dir.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(prefix='catalog-', suffix='.sqlite3', dir=state_dir)
        os.close(handle)
        self.path = Path(name)
        self.db = sqlite3.connect(name)
        # Disposable enumeration only. Plans and the move journal are separate databases.
        self.db.execute('PRAGMA synchronous=OFF')
        self.db.execute('PRAGMA cache_size=-8192')
        self.db.execute('PRAGMA temp_store=FILE')
        self.db.executescript('''CREATE TABLE media(id INTEGER PRIMARY KEY, path TEXT UNIQUE,
            size INTEGER, mtime INTEGER, kind TEXT, ext TEXT, digest TEXT, handled INTEGER DEFAULT 0);
            CREATE INDEX media_kind_size ON media(kind,size);
            CREATE INDEX media_digest ON media(kind,size,digest);
            CREATE TABLE errors(path TEXT, error TEXT);''')

    def scan(self, root, ctx, recursive=False, kind=None):
        root = Path(root).absolute()
        if not root.is_dir():
            raise NotADirectoryError(root)
        batch, count, errors = [], 0, 0
        def fail(path,e):
            nonlocal errors
            if Path(path).absolute() == root:
                raise ValueError(f'Folder sursă inaccesibil: {root}') from e
            errors += 1
            self.db.execute('INSERT INTO errors VALUES(?,?)',(str(path),str(e)))
        for item in entries(root, recursive, fail, check=ctx.check):
            ctx.check()
            if kind and item[3] != kind:
                continue
            batch.append(item)
            count += 1
            if len(batch) >= ctx.profile.scan_batch:
                self._insert(batch); batch.clear()
                ctx.progress(count, None, f'Scanare: {count} fișiere')
        if batch:
            self._insert(batch)
        self.db.commit()
        ctx.progress(count, None, f'Inventar: {count} fișiere; {errors} erori', force=True)
        return count

    def _insert(self, batch):
        self.db.executemany('INSERT OR IGNORE INTO media(path,size,mtime,kind,ext) VALUES(?,?,?,?,?)',batch)
        self.db.commit()

    def rows(self, kind=None, page=256):
        last = 0
        while True:
            clause = ' AND kind=?' if kind else ''
            args = (last,kind,page) if kind else (last,page)
            rows = self.db.execute(f'SELECT id,path,size,mtime,kind,ext FROM media WHERE id>?{clause} ORDER BY id LIMIT ?', args).fetchall()
            if not rows:
                break
            yield from rows
            last = rows[-1][0]

    def close(self):
        self.db.close()
        self.path.unlink(missing_ok=True)

    def __enter__(self): return self
    def __exit__(self, *exc): self.close()
