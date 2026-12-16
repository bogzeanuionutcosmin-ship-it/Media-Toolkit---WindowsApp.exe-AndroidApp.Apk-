"""Job-local, lazy reference index. Never write into the model directory."""
import json
from pathlib import Path

from .catalog import Catalog
from .converter import inspect
from .engine import MediaError
from .files import direct_directory_identity, identity

ISO = ('.mp4', '.mov', '.m4v', '.3gp')


def signature(meta):
    return (meta['video'].get('codec_name'), meta['width'], meta['height'],
            tuple((a.get('codec_name'), a.get('sample_rate'), a.get('channels'))
                  for a in meta['audio']))


class Models:
    def __init__(self, path, state):
        self.root = Path(path).absolute()
        self.state = state
        self.catalog = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.catalog:
            self.catalog.close()

    def _index(self, ctx):
        if self.catalog:
            return self.catalog.db
        direct_directory_identity(self.root)
        catalog = Catalog(self.state)
        try:
            catalog.scan(self.root, ctx, True, 'video')
            db = catalog.db
            db.execute('CREATE TABLE models(path TEXT PRIMARY KEY, ext TEXT, ident TEXT, '
                       'signature TEXT, fps REAL, size INTEGER)')
            for i, (_, name, size, stamp, _, ext) in enumerate(catalog.rows('video'), 1):
                ctx.check()
                if not size or ext not in ISO:
                    continue
                try:
                    path = Path(name)
                    direct_directory_identity(path.parent)
                    before = identity(path)
                    if before[2:] != [size, stamp]:
                        continue
                    meta = inspect(path, ctx)
                    if identity(path) != before or not meta['duration'] or 'mov' not in meta['format'].split(','):
                        continue
                    db.execute('INSERT INTO models VALUES (?,?,?,?,?,?)',
                               (name, ext, json.dumps(before), json.dumps(signature(meta)), meta['fps'], size))
                except (OSError, ValueError, MediaError):
                    continue
                ctx.progress(i, None, 'Indexare modele Untrunc')
            db.commit()
            self.catalog = catalog
            return db
        except BaseException:
            catalog.close()
            raise

    def candidates(self, source, meta, ctx):
        if not self.root.is_dir():
            yield self.root, identity(self.root)
            return
        db = self._index(ctx)
        sig = json.dumps(signature(meta)) if meta else None
        fps = meta.get('fps') if meta else None
        # A missing moov can leave no stream information at all. In that case
        # prefer the same extension and smaller files, without claiming a match.
        for name, encoded in db.execute(
                'SELECT path,ident FROM models WHERE (? IS NULL OR signature=?) '
                'ORDER BY ext<>?, abs(coalesce(fps, -1000)-?), size, path',
                (sig, sig, source.suffix.lower(), fps)):
            ctx.check()
            yield Path(name), json.loads(encoded)
