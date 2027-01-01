from pathlib import Path
from unittest import TestCase
from tempfile import TemporaryDirectory
from media_toolkit.live_scan import film,match_film
from media_toolkit.decode_session import Throughput
from media_toolkit.engine import ffmpeg
from test_core import context
from unittest.mock import patch
import sqlite3
import importlib.util
from unittest import skipUnless

class Speed(TestCase):
    def test_ffmpeg_fallback(self):
        ctx=context()
        with TemporaryDirectory() as d:
            path=Path(d)/'sample.mp4'
            cache=Path(d)/'memo.sig'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=176x144:rate=25','-t','130','-c:v','libx264','-threads','1',path],ctx)
            with patch('media_toolkit.decode_session.Session',side_effect=ImportError('no av')):
                with film(path,130,'Lent',False,ctx,lambda *_:None,cache,True) as f:
                    original=f.read()
            from media_toolkit.window_store import read_window
            self.assertIsNotNone(read_window(cache,0,8,4))
            with patch('media_toolkit.live_scan.ffmpeg',side_effect=AssertionError('cache miss')):
                with film(path,130,'Lent',False,ctx,lambda *_:None,cache,False) as f:
                    self.assertEqual(f.read(),original)

    def test_auto(self):
        tuner=Throughput(0)
        for t,units,n in [(12,120,4),(24,230,6),(36,175,8),(48,145,4)]:
            tuner.observe(units)
            self.assertEqual(tuner.choose(t,8),n)
        self.assertEqual(tuner.choose(49,2),2)

    @skipUnless(importlib.util.find_spec('av'), 'PyAV opțional absent; fallback FFmpeg testat separat')
    def test_windows(self):
        ctx=context()
        with TemporaryDirectory() as d:
            root=Path(d)
            path=root/'sample.mp4'
            cache=root/'memo.sig'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=176x144:rate=25','-t','130','-c:v','libx264','-threads','1',path],ctx)
            def extract(speed,storage=None,small=False):
                with film(path,130,speed,False,ctx,lambda *_:None,storage,small) as f:return f.read()
            refs=[extract(speed) for speed in ('Rapid','Mediu','Lent')]
            self.assertTrue(all(refs))
            self.assertEqual(extract('Lent',cache,True),refs[2])
            from media_toolkit.window_store import read_window
            self.assertEqual(len(read_window(cache,0,8,2)),2187*16)
            with patch('media_toolkit.live_scan.ffmpeg',side_effect=AssertionError('cache miss')):
                self.assertEqual(extract('Mediu',cache),refs[1])
            with sqlite3.connect(':memory:') as db:
                import io
                db.execute('CREATE TABLE anchors(k INTEGER,id INTEGER,t INTEGER,v BLOB)')
                for i,raw in enumerate((refs[2],extract('Lent',cache)),1):
                    self.assertEqual(match_film(db,i,io.BytesIO(raw),'Lent',ctx),None if i==1 else 1)

