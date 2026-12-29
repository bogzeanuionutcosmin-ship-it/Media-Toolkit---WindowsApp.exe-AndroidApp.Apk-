"""One bounded Windows Shell subprocess per batch, no socket or shared files."""
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

from .thumbnail import Thumbnail, native_thumbnail, probe_thumbnail


def serve(handle):
    from multiprocessing.connection import PipeConnection
    with PipeConnection(int(handle), writable=True, readable=True) as channel:
        for _ in range(32):
            try:
                request = channel.recv_bytes(4096)
                if not request:
                    break
                force=request.startswith(b'\x00')
                result = native_thumbnail(request[int(force):].decode('utf-8'),force)
                data = [result.status, result.detail[:500]]
                channel.send_bytes(json.dumps(data, ensure_ascii=False).encode('utf-8'))
            except (EOFError, OSError, ValueError):
                break
    return 0


class ShellSession:
    def __init__(self):
        self.process = None
        self.channel = None
        self.count = 0

    def _start(self):
        from multiprocessing import Pipe
        parent, child = Pipe()
        try:
            startup = subprocess.STARTUPINFO()
            handle = child.fileno()
            os.set_handle_inheritable(handle, True)
            startup.lpAttributeList = {'handle_list': [handle]}
            entry = [] if getattr(sys,'frozen',False) else [str(Path(__file__).resolve().parents[1]/'launch.py')]
            self.process = subprocess.Popen(
                [sys.executable,*entry,'--thumbnail-worker',str(handle)],
                startupinfo=startup, close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        self.channel = parent
        self.count = 0

    def close(self):
        if self.channel is not None:
            self.channel.close()
            self.channel = None
        if self.process is not None:
            try:
                self.process.wait(timeout=.25)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process = None

    def probe(self, path, ctx, timeout=15,force=False):
        ctx.check()
        data = os.path.abspath(path).encode('utf-8')
        if force:data=b'\x00'+data
        if os.name!='nt' or len(data)>4096:
            return probe_thumbnail(path,ctx,timeout)
        try:
            if self.count>=32 or (self.process and self.process.poll() is not None):
                self.close()
            if self.process is None:
                self._start()
            self.count += 1
            self.channel.send_bytes(data)
            deadline = monotonic()+timeout
            while not self.channel.poll(.06):
                ctx.check()
                if monotonic()>=deadline:
                    raise TimeoutError('Timeout furnizor miniatură')
            status,detail=json.loads(self.channel.recv_bytes(4096))
            if status not in ('available','not-returned','unavailable') or not isinstance(detail,str):
                raise ValueError('Răspuns Shell invalid')
            return Thumbnail(status,detail[:500])
        except (OSError, EOFError, ValueError, TypeError) as error:
            self.close()
            return Thumbnail('unavailable',str(error)[:500] or 'Proces Shell întrerupt')
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*exc):
        self.close()
