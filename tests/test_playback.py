from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from time import monotonic

from media_toolkit.playback import play_preview, PPM_HEADER, FRAME_BYTES, ScopedPreview, PrefetchCancelled, latest
from media_toolkit.sorter import SortSession
from queue import Queue
from unittest.mock import patch
from media_toolkit.engine import ffmpeg
from media_toolkit.files import identity
from media_toolkit.jobs import Cancelled
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg missing')
class Playback(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.src=Path(self.temp.name)/'clip.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','2','-c:v','libx264','-threads','1',self.src],context())
    def tearDown(self):self.temp.cleanup()
    def test_silent_fixed_size_preview_and_stop(self):
        stop=threading.Event();frames=[]
        before=identity(self.src)
        def emit(t,data):
            frames.append((t,data))
            if len(frames)==3:stop.set()
        start=monotonic();pos=play_preview(self.src,before,.2,context(),stop,emit)
        self.assertEqual(len(frames),3);self.assertLess(monotonic()-start,12)
        self.assertEqual(pos,frames[-1][0]);self.assertEqual(identity(self.src),before)
        self.assertTrue(all(data.startswith(PPM_HEADER) and len(data)==len(PPM_HEADER)+FRAME_BYTES for _,data in frames))
        self.assertNotEqual(frames[0][1],frames[-1][1])
        moved=self.src.with_name('moved.mp4');self.src.rename(moved);moved.rename(self.src)
    def test_cancel_stops_decoder(self):
        ctx=context();seen=[]
        def emit(t,data):
            seen.append(t);ctx.cancel.set()
        with self.assertRaises(Cancelled):
            play_preview(self.src,identity(self.src),0.,ctx,threading.Event(),emit)
        self.assertEqual(len(seen),1)
        moved=self.src.with_name('moved.mp4');self.src.rename(moved);moved.rename(self.src)
    def test_source_change_never_starts_preview(self):
        before=identity(self.src);self.src.write_bytes(b'changed')
        with self.assertRaises(ValueError):play_preview(self.src,before,0.,context(),threading.Event(),lambda *_:None)
    def test_eof_finishes(self):
        count=0
        def emit(*_):
            nonlocal count
            count+=1
        self.assertGreaterEqual(play_preview(self.src,identity(self.src),1.,context(),threading.Event(),emit),1.)
        self.assertGreater(count,0)


class Prefetch(unittest.TestCase):
    def test_scoped_stop_does_not_cancel_worker(self):
        stop=threading.Event();ctx=context();scoped=ScopedPreview(ctx,stop)
        stop.set()
        with self.assertRaises(PrefetchCancelled):scoped.check()
        ctx.check()
    def test_latest_queue_bounded(self):
        q=Queue(maxsize=1)
        for i in range(1000):latest(q,i)
        self.assertEqual(q.qsize(),1);self.assertEqual(q.get(),999)
    def test_prefetch_reuse_requires_current_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=root.parent/'state'
            for name in ('a.jpg','b.jpg'):(root/name).write_bytes(b'photo')
            with SortSession(state,root) as session:
                session.load(context());first=session.current();other=session.next_pending(first[0])
                with patch('media_toolkit.sorter.ffmpeg',return_value=b'png') as decode:
                    cached=session.preview(context(),row=other)
                    self.assertEqual(decode.call_count,1)
                    session.apply(first[0],'s',context())
                    result=session.preview(context(),cached=cached)
                    self.assertEqual(decode.call_count,1);self.assertEqual(result['done'],1)
                    self.assertEqual(result['row'],other)
                    Path(other[1]).write_bytes(b'changed content')
                    result=session.preview(context(),cached=cached)
                    self.assertEqual(decode.call_count,2);self.assertNotEqual(cached['identity'],result['identity'])
