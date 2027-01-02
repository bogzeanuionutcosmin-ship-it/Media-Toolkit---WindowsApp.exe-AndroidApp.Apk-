import tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
from media_toolkit.engine import ffmpeg
from media_toolkit.live_scan import film,scan
from media_toolkit.full_sampling import full_profiles
from media_toolkit.video_memory import partial_from_total
from test_core import context

class TotalProfiles(unittest.TestCase):
 def test_native_rate_filters_and_partial_intervals(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);path=root/'sample.mp4';ctx=context()
   ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=25','-t','130','-c:v','libx264','-threads','1',path],ctx)
   streams=full_profiles(path,130,ctx,lambda *_:None)
   try:
    for speed,rate in [('Rapid',1),('Mediu',2),('Lent',4)]:
     with film(path,130,speed,True,ctx,lambda *_:None) as reference:
      self.assertEqual(streams[rate].read(),reference.read(),speed)
     streams[rate].seek(0)
     with partial_from_total(streams[rate],130,speed,ctx) as reused,film(path,130,speed,False,ctx,lambda *_:None) as direct:
      self.assertEqual(reused.read(),direct.read(),speed)
   finally:
    for stream in streams.values():stream.close()
 def test_all_modes_reuse_after_total_and_rename(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'source';root.mkdir();state=Path(d)/'state';ctx=context();ctx.preview_only=True
   path=root/'original.mp4'
   ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=25','-t','8','-c:v','libx264',path],ctx)
   scan(root,state,'video','Totală','Rapid',lambda:2,ctx)
   renamed=root/'returned.mp4';path.rename(renamed)
   with patch('media_toolkit.live_scan.film',side_effect=AssertionError('unexpected decoding')):
    for mode in ('Parțială','Totală'):
     for speed in ('Rapid','Mediu','Lent'):
      result=scan(root,state,'video',mode,speed,lambda:2,ctx)
      self.assertIn('Din memorie 1',result,(mode,speed,result))
   stamp=renamed.stat()
   os.utime(renamed,ns=(stamp.st_atime_ns,stamp.st_mtime_ns+2_000_000_000))
   result=scan(root,state,'video','Parțială','Rapid',lambda:2,ctx)
   self.assertIn('Din memorie 0',result)

