import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.engine import ffmpeg
from media_toolkit.thumbnail_repair import same_streams
from test_core import context

class StreamHashes(unittest.TestCase):
    def test_decoded_proof_after_packet_normalization(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);ctx=context()
            a,b,c=root/'source.mkv',root/'copy.mp4',root/'different.mp4'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=15',
                '-t','2','-c:v','libx264',a],ctx)
            ffmpeg(['-i',a,'-map','0','-c','copy',b],ctx)
            ffmpeg(['-i',a,'-vf','hflip','-c:v','libx264','-c:a','copy',c],ctx)
            with patch('media_toolkit.thumbnail_repair.fingerprints',side_effect=[b'packet A',b'packet B']):
                self.assertTrue(same_streams(a,b,ctx))
            with patch('media_toolkit.thumbnail_repair.fingerprints',side_effect=[b'packet A',b'packet C']):
                self.assertFalse(same_streams(a,c,ctx))

