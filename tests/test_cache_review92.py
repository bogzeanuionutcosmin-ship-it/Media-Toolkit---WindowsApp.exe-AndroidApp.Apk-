import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.live_scan import Entry,scan
from media_toolkit.compare_memory import PairMemory
from media_toolkit.engine import MediaError
from media_toolkit.files import identity
from media_toolkit.media_health import unreadable_media
from test_core import context

class CacheAndReview(unittest.TestCase):
 def test_pair_cache_survives_rename_and_rejects_edit(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);a=root/'a.mp4';b=root/'b.mp4'
   a.write_bytes(b'first');b.write_bytes(b'second')
   x=Entry(a,identity(a),None,(10,1,1,1));y=Entry(b,identity(b),None,(10,1,1,1))
   memo=PairMemory(root)
   try:
    self.assertIsNone(memo.get(x,y,2,2));memo.put(x,y,2,2,False)
    self.assertIs(memo.get(y,x,-1,1),False)
    new=root/'renamed.mp4';a.rename(new);x.path=new;x.before=identity(new)
    self.assertIs(memo.get(x,y,1,1),False)
    new.write_bytes(b'edited');x.before=identity(new)
    self.assertIsNone(memo.get(x,y,1,1))
   finally:memo.close()
 def test_review_moves_content_failures_but_not_timeout(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'media';root.mkdir();state=Path(d)/'state'
   bad=root/'bad.mp4';slow=root/'slow.mp4';bad.write_bytes(b'wrapped mp4');slow.write_bytes(b'slow')
   def inspect(path,*args):raise MediaError('moov atom not found' if path==bad else 'ffprobe: timp maxim depășit')
   ctx=context();ctx.quarantine_unreadable=True
   with patch('media_toolkit.live_scan.video_info',side_effect=inspect):
    scan(root,state,'video','Parțială','Rapid',lambda:2,ctx)
   self.assertEqual((root/'Corupte'/'bad.mp4').read_bytes(),b'wrapped mp4')
   self.assertTrue(slow.exists())
   self.assertFalse(unreadable_media(MediaError('Calitate vizuală incertă')))
   self.assertFalse(unreadable_media(PermissionError('access denied')))
