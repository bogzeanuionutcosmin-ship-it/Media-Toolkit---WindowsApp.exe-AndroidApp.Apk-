from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg
from media_toolkit.files import identity
from media_toolkit.jobs import Cancelled
from media_toolkit.sorter import SortSession
from media_toolkit.sorter_frames import ExactFramePreview
from media_toolkit.video_cut import make_index,preview_frame
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class ExactSorter(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)/'source';self.root.mkdir()
        self.state=self.root.parent/'state';self.clip=self.root/'variable.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=25','-t','2',
            '-vf','select=not(mod(n\\,3))+not(mod(n\\,7))','-fps_mode','vfr','-c:v','libx264','-g','5','-threads','1',self.clip],context())
        self.before=identity(self.clip);self.exact=ExactFramePreview(self.state)
    def tearDown(self):
        self.exact.retire();self.temp.cleanup()
    def test_exact_vfr_stepping_reuses_disk_index_and_releases(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());item=s.current()[0]
            r=s.preview_exact(self.exact,item,self.before,0.,context(),number=3)
            self.assertEqual(r['frame'],3);self.assertEqual(r['image_format'],'PPM')
            path=self.exact._index.path
            with patch('media_toolkit.sorter_frames.make_index',side_effect=AssertionError('reindex')):
                nxt=s.preview_exact(self.exact,item,self.before,r['position'],context(),number=3,step=1)
                old=s.preview_exact(self.exact,item,self.before,nxt['position'],context(),number=4,step=-1)
                self.assertEqual(nxt['frame'],4);self.assertEqual(old['image'],r['image'])
                self.assertNotEqual(nxt['image'],r['image'])
                end=s.preview_exact(self.exact,item,self.before,100.,context(),step=1)
                self.assertEqual(end['frame'],end['frame_count']-1)
            other=make_index(self.clip,context(),self.state)
            try:self.assertEqual(nxt['image'],preview_frame(other,4,context()));self.assertEqual(nxt['position'],other.seconds(4))
            finally:other.close()
            self.assertTrue(path.is_file())
            with self.assertRaises(ValueError):s.preview_exact(self.exact,item+999,self.before,0.,context())
            s.apply(item,'skip',context())
            self.exact.retain_only(None,None);self.assertFalse(path.exists())
        self.assertEqual(identity(self.clip),self.before)
    def test_changed_source_refuses_stale_exact_preview(self):
        r=self.exact.render(self.clip,self.before,0.,context())
        path=self.exact._index.path
        self.clip.write_bytes(b'changed')
        with self.assertRaises(ValueError):self.exact.render(self.clip,self.before,r['position'],context(),step=1)
        self.exact.retain_only(self.clip,identity(self.clip));self.assertFalse(path.exists())
    def test_retire_during_index_stops_and_cleans(self):
        started=Event();release=Event();results=[]
        def slow(path,ctx,state):
            idx=make_index(path,ctx,state);started.set();release.wait(5);return idx
        def work():
            try:self.exact.render(self.clip,self.before,0.,context())
            except BaseException as e:results.append(e)
        with patch('media_toolkit.sorter_frames.make_index',slow):
            t=Thread(target=work);t.start()
            try:
                self.assertTrue(started.wait(15))
                self.exact.retire() # must not wait for worker's locked index
            finally:release.set();t.join(15)
        self.assertFalse(t.is_alive())
        self.assertEqual(len(results),1);self.assertIsInstance(results[0],Cancelled)
        self.assertFalse(list(self.state.glob('mt-cut-index-*')))
