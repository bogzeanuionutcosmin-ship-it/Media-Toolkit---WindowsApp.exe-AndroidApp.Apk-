import unittest,tempfile
from pathlib import Path
from media_toolkit.live_scan import Entry,video_labels
from media_toolkit.engine import ffmpeg
from test_core import context

class Visual(unittest.TestCase):
    def test_quality_and_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx=context()
            def clip(name,duration,blur):
                path=Path(tmp)/(name+'.mp4')
                ffmpeg(['-f','lavfi','-i','testsrc2=size=640x360:rate=10','-t',str(duration),
                        '-vf',blur,'-c:v','libx264','-crf','15',path],ctx)
                return Entry(path,[],None,(duration,640*360,10,path.stat().st_size/duration))
            short=clip('sharp',5,'null')
            low=clip('blurred',8,'gblur=sigma=4')
            long=clip('long',8,'null')
            self.assertEqual(video_labels([short,low],ctx),['a','b'])
            self.assertEqual(video_labels([short,long],ctx),['c','ab'])
            self.assertEqual(video_labels([short,low,long],ctx),['c','d','ab'])
