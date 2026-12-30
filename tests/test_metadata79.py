import unittest,tempfile,shutil
from threading import Semaphore
from unittest.mock import patch
from pathlib import Path
from media_toolkit.fast_metadata import video_info,probe
from media_toolkit.engine import ffmpeg
from test_core import context

class Headers(unittest.TestCase):
    def test_bad_header(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.mp4'
            p.write_bytes(b'bad')
            with patch('media_toolkit.fast_metadata.probe',return_value={'duration':42}) as fallback:
                self.assertEqual(video_info(p,context(),Semaphore(2),lambda *_:None)['duration'],42)
                fallback.assert_called_once()

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_front_and_tail(self):
        with tempfile.TemporaryDirectory() as d:
            ctx=context()
            for flag in ('+faststart','0','+frag_keyframe'):
                path=Path(d)/(flag+'.mp4')
                ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=15','-t','5','-c:v','libx264','-movflags',flag,path],ctx)
                ref=probe(path,ctx)
                with patch('media_toolkit.fast_metadata.probe',side_effect=AssertionError()):
                    meta=video_info(path,ctx,Semaphore(2),lambda *_:None)
                for k in ('width','height','duration'):self.assertAlmostEqual(meta[k],ref[k],delta=.05)
                if flag!='+frag_keyframe':self.assertAlmostEqual(meta['fps'],ref['fps'])
