"""One bounded background worker; UI observes snapshots instead of per-file events."""
from dataclasses import dataclass, replace
from pathlib import Path
from queue import Queue, Full, Empty
from threading import Event, Lock, Thread
from time import monotonic
from typing import Callable
import os
from .resources import available_memory, thread_budget, background_worker, cpu_times, cpu_load, AdaptiveBudget


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Profile:
    name: str
    threads: int
    scan_batch: int
    samples: int


PROFILES = {
    'Economic': Profile('Economic', 1, 128, 3),
    'Echilibrat': Profile('Echilibrat', 2, 256, 5),
    'Maxim': Profile('Maxim', 4, 512, 8),
}


def runtime_profile(profile):
    return replace(profile, threads=thread_budget(profile.name, os.cpu_count(), available_memory()))


@dataclass(frozen=True)
class Status:
    title: str = 'Pregătit'
    state: str = 'idle'
    done: int = 0
    total: int | None = None
    message: str = ''
    pending: int = 0
    elapsed: float = 0.0
    file_percent: int | None = None
    file_rows: tuple = ()


class Context:
    def __init__(self, cancel: Event, publish: Callable, profile: Profile, *, adaptive=False):
        self.cancel = cancel
        self._publish = publish
        self.profile = profile
        self._last = 0.0
        self._budget = None
        self._sampled = 0.0
        self._cpu = None
        if adaptive and os.name == 'nt':
            maximum = thread_budget(profile.name, os.cpu_count())
            self._budget = AdaptiveBudget(maximum, profile.threads)
            self._cpu = cpu_times()
            self._sampled = monotonic()

    def _refresh_resources(self):
        if self._budget is None:
            return
        now = monotonic()
        if now - self._sampled < 3:
            return
        self._sampled = now
        current = cpu_times()
        load = cpu_load(self._cpu, current)
        self._cpu = current
        threads = self._budget.update(load, available_memory())
        if threads != self.profile.threads:
            self.profile = replace(self.profile, threads=threads)

    def check(self):
        if self.cancel.is_set():
            raise Cancelled('Operațiune anulată; modificările confirmate rămân în jurnal.')
        worker=getattr(self,'control',None)
        if worker:
            while worker.paused.is_set():
                if self.cancel.wait(.08):raise Cancelled('Anulat în pauză')
            if worker.requested!=self.profile.name:
                self.profile=runtime_profile(PROFILES[worker.requested])
                self._budget=AdaptiveBudget(thread_budget(self.profile.name,os.cpu_count()),self.profile.threads)
        self._refresh_resources()

    def progress(self, done: int, total: int | None = None, message: str = '', force=False):
        self.check()
        if getattr(self,'batch_file',None):
            batch_done,batch_total,filename=self.batch_file
            self.file_percent=min(99,int(100*done/total)) if total else None
            message=f'{filename} · {message} · Rămase {batch_total-batch_done}'
            done,total=batch_done,batch_total
        now = monotonic()
        if force or now - self._last >= .12:
            self._publish(done, total, message)
            self._last = now


class Worker:
    def __init__(self,results=None):
        self.results=results
        self._q = Queue(maxsize=32)
        self._lock = Lock()
        self._status = Status()
        self._cancel = None
        self.paused=Event()
        self.requested=None
        self.started=0
        self.phase_start=0
        self._closed = False
        self._skip_next=False
        self._thread = Thread(target=self._loop, name='media-worker', daemon=True)
        self._thread.start()

    def submit(self, title: str, action: Callable[[Context], str | None], profile='Echilibrat'):
        with self._lock:
            if self._closed:
                raise RuntimeError('Worker closed')
            try:
                self._q.put_nowait((title, action, PROFILES[profile]))
            except Full as e:
                raise RuntimeError('Coada este plină (32 lucrări).') from e

    def snapshot(self):
        with self._lock:
            return replace(self._status, pending=self._q.qsize())

    def cancel_current(self):
        with self._lock:
            if self._cancel:
                self._cancel.set()
                self._status = replace(self._status, state='cancelling')
            elif not self._q.empty():
                self._skip_next=True

    def close(self):
        # Discard queued work; active operation cooperatively stops at a safe boundary.
        with self._lock:
            self._closed = True
            if self._cancel:
                self._cancel.set()
            while True:
                try: self._q.get_nowait()
                except Empty: break
            self._q.put_nowait(None)

    @property
    def stopped(self):
        return not self._thread.is_alive()

    def _loop(self):
        while True:
            item = self._q.get()
            if item is None:
                return
            title, action, profile = item
            cancel = Event()
            start = monotonic()
            with self._lock:
                if self._closed:
                    return
                self._cancel = cancel
                if self._skip_next:
                    cancel.set()
                    self._skip_next=False
                self.started=self.phase_start=start
                self.requested=profile.name
                self.paused.clear()
                self._status = Status(title=title, state='running')

            def publish(done, total, message):
                with self._lock:
                    if total!=self._status.total or done<self._status.done:
                        self.phase_start=monotonic()
                    self._status = replace(self._status, done=done, total=total,
                                           message=message, file_rows=getattr(ctx,'file_rows',()),
                                           file_percent=getattr(ctx,'file_percent',None), elapsed=monotonic()-start)
            try:
                effective = runtime_profile(profile)
                with background_worker():
                    ctx=Context(cancel,publish,effective,adaptive=True)
                    ctx.control=self
                    ctx.check()
                    result=action(ctx)
                state, message = 'completed', result or 'Finalizat.'
            except Cancelled as e:
                state, message = 'cancelled', str(e)
            except Exception as e:
                state, message = 'failed', f'{type(e).__name__}: {e}'
            with self._lock:
                self._cancel = None
                self.paused.clear()
                self._status = replace(self._status, state=state, message=message,
                                       elapsed=monotonic()-start)
                if self.results is not None:
                    self.results.put_nowait(self._status)
