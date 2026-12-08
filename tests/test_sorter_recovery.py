from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch

from media_toolkit.sorter import SortSession
from media_toolkit.files import Journal, identity
from media_toolkit.engine import ffmpeg
from media_toolkit.jobs import Cancelled
from test_core import context


class SorterRecovery(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)/'source';self.root.mkdir()
        self.state=self.root.parent/'state';self.file=self.root/'one.jpg';self.file.write_bytes(b'photo')
    def tearDown(self):self.temp.cleanup()
    def test_move_crash_between_journal_and_session_commit(self):
        original=Journal.move
        def crash(j,*args,**kwargs):
            original(j,*args,**kwargs);raise Cancelled('simulated restart')
        with SortSession(self.state,self.root) as sess:
            sess.load(context());sess.add_destination('a',self.root/'target',True)
            with patch.object(Journal,'move',crash),self.assertRaises(Cancelled):
                sess.apply(sess.current()[0],'a',context())
            self.assertEqual(sess.totals(),(1,0))
        with SortSession(self.state,self.root) as sess:
            sess.load(context());self.assertEqual(sess.totals(),(1,1));self.assertIsNone(sess.current())
            sess.undo(context());self.assertEqual(sess.totals(),(1,0));self.assertEqual(self.file.read_bytes(),b'photo')
        with Journal(self.state/'journal.sqlite3') as journal:
            self.assertEqual(journal.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0],1)
    def test_delete_undo_crash_reconciles_session_count(self):
        original=Journal.undo
        def crash(j,*args,**kwargs):
            original(j,*args,**kwargs);raise Cancelled('simulated restart')
        with SortSession(self.state,self.root) as sess:
            sess.load(context());item=sess.current()[0];sess.apply(item,'x',context())
            self.assertFalse(self.file.exists());self.assertEqual(sess.totals(),(1,1))
            with patch.object(Journal,'undo',crash),self.assertRaises(Cancelled):sess.undo(context())
        with SortSession(self.state,self.root) as sess:
            sess.load(context());self.assertEqual(sess.totals(),(1,0));self.assertEqual(sess.current()[0],item)
            self.assertEqual(self.file.read_bytes(),b'photo')
    def test_stale_preview_and_deleted_folder_held(self):
        with SortSession(self.state,self.root) as sess:
            sess.load(context());sess.add_destination('a',self.root/'target',True)
            expected=identity(self.file);self.file.write_bytes(b'new contents')
            with self.assertRaisesRegex(ValueError,'după preview'):sess.apply(sess.current()[0],'a',context(),expected)
            self.assertEqual(self.file.read_bytes(),b'new contents')
            (self.root/'target').rmdir()
            with self.assertRaises(ValueError):sess.apply(sess.current()[0],'a',context())
            self.assertFalse((self.root/'target').exists());self.assertEqual(sess.totals(),(1,0))
    def test_duplicate_key_does_not_create_folder_and_unlink_preserves_data(self):
        with SortSession(self.state,self.root) as sess:
            sess.load(context());sess.add_destination('a',self.root/'target',True)
            (self.root/'target'/'keep.txt').write_bytes(b'keep')
            with self.assertRaises(ValueError):sess.add_destination('a',self.root/'other',True)
            self.assertFalse((self.root/'other').exists())
            sess.remove_destination('a');self.assertEqual(sess.destinations(),[])
            self.assertEqual((self.root/'target'/'keep.txt').read_bytes(),b'keep')
    def test_ambiguous_interrupted_move_is_not_replayed(self):
        original=Journal.move
        def crash(j,*args,**kwargs):
            original(j,*args,**kwargs);raise Cancelled('simulated restart')
        with SortSession(self.state,self.root) as sess:
            sess.load(context());sess.add_destination('a',self.root/'target',True)
            with patch.object(Journal,'move',crash),self.assertRaises(Cancelled):sess.apply(sess.current()[0],'a',context())
        self.file.write_bytes(b'external')
        with SortSession(self.state,self.root) as sess:
            with self.assertRaisesRegex(ValueError,'neclară'):sess.load(context())
            self.assertEqual(sess.totals(),(1,0))
        self.assertEqual(self.file.read_bytes(),b'external')
        self.assertEqual((self.root/'target'/self.file.name).read_bytes(),b'photo')


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class SorterPreview(unittest.TestCase):
    def test_bounded_photo_zoom(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=root.parent/'state';file=root/'photo.png'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=864x648:rate=1','-frames:v','1',file],context())
            with SortSession(state,root) as sess:
                sess.load(context());one=sess.preview(context());four=sess.preview(context(),zoom=4)
                self.assertEqual(one['error'],'');self.assertEqual(four['error'],'')
                self.assertNotEqual(one['image'],four['image'])
                self.assertEqual(four['identity'],identity(file))
                for obj in (one,four):
                    w,h=struct.unpack('>II',obj['image'][16:24]);self.assertLessEqual(w,420);self.assertLessEqual(h,320)
    def test_seek_video_and_bound_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=root.parent/'state';file=root/'clip.mp4'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','2','-c:v','libx264','-threads','1',file],context())
            with SortSession(state,root) as sess:
                sess.load(context());one=sess.preview(context());two=sess.preview(context(),seconds=1.,metadata=one)
                self.assertEqual(one['error'],'');self.assertEqual(two['error'],'')
                self.assertEqual(two['position'],1.);self.assertEqual(two['fps'],20.);self.assertNotEqual(one['image'],two['image'])
                end=sess.preview(context(),seconds=100.,metadata=two)
                self.assertEqual(end['error'],'');self.assertLess(end['position'],end['duration'])
