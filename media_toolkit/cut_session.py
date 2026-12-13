"""Own a single Video Cut frame index; never hand SQLite paths to Tk.

Retiring a session cancels preview/indexing cooperatively, but an export
already using the index can complete. All media work is on the serial worker.
"""
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Lock

from .jobs import Cancelled
from .video_cut import make_index, preview_frame, cut_indexed


class PreviewScope:
    def __init__(self, ctx, retired):
        self.ctx, self.retired = ctx, retired

    @property
    def profile(self):
        return self.ctx.profile

    def check(self):
        self.ctx.check()
        if self.retired.is_set():
            raise Cancelled('Previzualizarea Video Cut a fost închisă')

    def progress(self, *args, **kwargs):
        self.check()
        self.ctx.progress(*args, **kwargs)


class CutSession:
    def __init__(self, source, state):
        self.source = Path(source).absolute()
        self.state = Path(state)
        self._lock = Lock()
        self._retired = Event()
        self._active = False
        self._index = None

    def retire(self):
        # The lock guards short ownership transitions only, never media I/O.
        with self._lock:
            self._retired.set()
            index = None
            if not self._active:
                index, self._index = self._index, None
        if index is not None:
            index.close()

    @contextmanager
    def _use(self, ctx):
        ctx.check()
        with self._lock:
            if self._retired.is_set():
                raise Cancelled('Sesiunea Video Cut a fost închisă')
            if self._active:
                raise RuntimeError('Sesiunea este deja utilizată')
            self._active = True
        try:
            yield
        finally:
            with self._lock:
                self._active = False
                index = None
                if self._retired.is_set():
                    index, self._index = self._index, None
            if index is not None:
                index.close()

    def _require_index(self):
        if self._index is None:
            raise ValueError('Încarcă indexul fișierului sursă')
        return self._index

    @staticmethod
    def _preview(index, n, ctx):
        data = preview_frame(index, n, ctx)
        ctx.check()
        return {'frame': n, 'count': index.count, 'seconds': index.seconds(n),
                'duration': index.duration, 'image': data}

    def load(self, ctx):
        with self._use(ctx):
            scope = PreviewScope(ctx, self._retired)
            if self._index is not None:
                old, self._index = self._index, None
                old.close()
            try:
                self._index = make_index(self.source, scope, self.state)
                return self._preview(self._index, 0, scope)
            except BaseException:
                if self._index is not None:
                    index, self._index = self._index, None
                    index.close()
                raise

    def seek(self, n, ctx):
        with self._use(ctx):
            return self._preview(self._require_index(), n, PreviewScope(ctx, self._retired))

    def export(self, destination, start, end, ctx, mode):
        # Retiring the UI prevents queued work from starting. An active
        # explicitly requested export keeps its lease until verification ends.
        with self._use(ctx):
            return str(cut_indexed(self._require_index(), destination, start, end, ctx, mode))
