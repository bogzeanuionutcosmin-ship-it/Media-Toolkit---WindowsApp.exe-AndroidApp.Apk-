import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from media_toolkit.engine import ffmpeg
from media_toolkit.frame_reader import FrameReader
from test_core import context

class Frames(unittest.TestCase):
 def test_scoped_seeks_equal_ffmpeg(self):
  with tempfile.TemporaryDirectory() as d:
   ctx=context()
   for width,height in ((128,96),(640,360),(1920,1080)):
    path=Path(d)/f'{width}.mp4'
    ffmpeg(['-f','lavfi','-i',f'testsrc2=size={width}x{height}:rate=25','-t','3',
            '-c:v','libx264','-preset','ultrafast','-threads','1',path],ctx)
    with FrameReader(ctx,native=True) as reader:
     for t in (0,.23,1.37,2.7):
      for w,h in ((27,27),(640,360)):
       reference=ffmpeg(['-ss',str(t),'-i',path,'-map','0:V:0','-frames:v','1','-vf',f'scale={w}:{h}:flags=area,format=rgb24',
                        '-an','-threads','1','-f','rawvideo','-'],ctx,timeout=45)
       self.assertEqual(reader.read(SimpleNamespace(path=path),t,w,h),reference,(width,t,w))
     self.assertTrue(reader.sessions[str(path)],'Fast path was not exercised')
    renamed=path.with_name('renamed-'+path.name);path.rename(renamed)

