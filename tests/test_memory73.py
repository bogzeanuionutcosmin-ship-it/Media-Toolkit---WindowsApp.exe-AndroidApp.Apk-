import os,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.engine import ffmpeg
from media_toolkit.live_scan import scan
from test_core import context

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
class VideoMemory(unittest.TestCase):
    def test_restart_reuses_and_revalidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'video'
            state=Path(tmp)/'state'
            root.mkdir()
            path=root/'film.mp4'
            bad=root/'broken.mov'
            bad.write_bytes(b'broken')
            ctx=context()
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=12','-t','5','-c:v','libx264',path],ctx)
            def run():
                return scan(root,state,'video','Parțială','Rapid',lambda:8,ctx)
            self.assertIn('Din memorie 0',run())
            with patch('media_toolkit.live_scan.film',side_effect=AssertionError('unexpected decode')):
                self.assertIn('Din memorie 1',run())
            self.assertTrue(any(str(bad) in p.read_text('utf-8-sig') for p in state.glob('duplicate-errors-*')))
            os.utime(path,ns=(path.stat().st_atime_ns,path.stat().st_mtime_ns+2_000_000_000))
            self.assertIn('Din memorie 0',run())

