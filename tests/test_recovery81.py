import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.live_scan import scan,via_mp4
from media_toolkit.engine import ffmpeg,MediaError
from media_toolkit.files import identity
from test_core import context

class Recovery(unittest.TestCase):
    def test_move(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'source'
            root.mkdir()
            bad=root/'broken.mp4'
            bad.write_bytes(bytes.fromhex('000000106674797069736f6d00000000000001006d646174'))
            other=root/'slow.mp4'
            other.write_bytes(b'unknown')
            def inspect(path,*args):
                raise MediaError('moov atom not found' if path==bad else 'ffprobe: timp maxim depășit')
            with patch('media_toolkit.live_scan.video_info',side_effect=inspect):
                result=scan(root,Path(d)/'state','video','Parțială','Rapid',lambda:2,context())
            self.assertIn('Corupte 1',result)
            self.assertEqual((root/'Corupte'/bad.name).stat().st_size,24)
            self.assertTrue(other.exists())

    def test_copy(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'clip.mkv'
            ctx=context()
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=15','-t','5','-c:v','libx264',p],ctx)
            before=p.read_bytes()
            entry=via_mp4(p,identity(p),None,len(before),'Rapid','Parțială',ctx,lambda *_:None,'test')
            entry.data.close()
            self.assertEqual(p.read_bytes(),before)
            self.assertEqual(list(Path(d).iterdir()),[p])
