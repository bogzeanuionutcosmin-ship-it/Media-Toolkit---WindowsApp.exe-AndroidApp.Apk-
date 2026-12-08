import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from media_toolkit.catalog import Catalog
from media_toolkit.jobs import Context, PROFILES, Worker, Cancelled
from media_toolkit.files import Journal
from media_toolkit.modules import analyze


def context():return Context(threading.Event(),lambda *args:None,PROFILES['Echilibrat'])


class Core(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)/'media'; self.root.mkdir(); self.state=Path(self.tmp.name)/'state'
    def tearDown(self): self.tmp.cleanup()
    def test_inventory_large_and_excludes(self):
        for i in range(5000): (self.root/f'clip{i}.mp4').touch()
        (self.root/'Corupte').mkdir(); (self.root/'Corupte'/'ignore.mp4').touch()
        (self.root/'sub').mkdir(); (self.root/'sub'/'extra.jpg').touch()
        with Catalog(self.state) as c:
            self.assertEqual(c.scan(self.root,context(),True),5001)
            self.assertEqual(sum(1 for _ in c.rows(page=71)),5001)
    def test_cancel_scan(self):
        (self.root/'one.mp4').touch(); ctx=context(); ctx.cancel.set()
        with Catalog(self.state) as c:
            with self.assertRaises(Cancelled):c.scan(self.root,ctx)
    def test_move_undo_after_restart(self):
        src=self.root/'a.mp4'; src.write_bytes(b'original'); dest=self.root/'MP4'/'a.mp4'; db=self.state/'journal.sqlite3'
        with Journal(db) as j:j.move(src,dest,context())
        self.assertFalse(src.exists()); self.assertEqual(dest.read_bytes(),b'original')
        with Journal(db) as j:j.undo(context())
        self.assertEqual(src.read_bytes(),b'original'); self.assertFalse(dest.exists())
    def test_undo_conflict_does_not_overwrite(self):
        src=self.root/'a.mp4'; src.write_bytes(b'original'); dest=self.root/'MP4'/'a.mp4'
        with Journal(self.state/'journal.sqlite3') as j:
            j.move(src,dest,context()); src.write_bytes(b'new')
            with self.assertRaises(ValueError):j.undo(context())
        self.assertEqual(src.read_bytes(),b'new'); self.assertEqual(dest.read_bytes(),b'original')
    def test_delete_is_recoverable(self):
        src=self.root/'a.jpg'; src.write_bytes(b'original')
        with Journal(self.state/'journal.sqlite3') as j:j.delete(src,self.root,context())
        self.assertFalse(src.exists()); self.assertEqual(len(list((self.root/'.media-toolkit-trash').glob('*/*'))),1)
        with Journal(self.state/'journal.sqlite3') as j:j.undo(context())
        self.assertEqual(src.read_bytes(),b'original')
    def test_sort_format_collision(self):
        mp4=b'\x00\x00\x00\x18ftypisom'; jpg=b'\xff\xd8\xfftest'; (self.root/'a.mp4').write_bytes(mp4); (self.root/'b.jpg').write_bytes(jpg); (self.root/'MP4').mkdir(); (self.root/'MP4'/'a.mp4').write_bytes(b'existing')
        result=analyze(self.root,self.state,'Format',False,context())
        self.assertIn('Mutate: 2',result); self.assertEqual((self.root/'MP4'/'a.mp4').read_bytes(),b'existing')
        self.assertEqual((self.root/'MP4'/'a (1).mp4').read_bytes(),mp4); self.assertEqual((self.root/'JPG'/'b.jpg').read_bytes(),jpg)
    def test_worker_serial(self):
        worker=Worker(); order=[]; done=threading.Event()
        def job(n):
            def run(ctx): order.append(('start',n)); time.sleep(.025); order.append(('end',n)); done.set() if n==3 else None
            return run
        try:
            for i in (1,2,3):worker.submit(str(i),job(i))
            self.assertTrue(done.wait(3)); self.assertEqual(order,[('start',1),('end',1),('start',2),('end',2),('start',3),('end',3)])
        finally:worker.close()
    def test_worker_cancel(self):
        w=Worker(); started=threading.Event()
        def run(ctx):
            started.set()
            while True:ctx.check(); time.sleep(.01)
        try:
            w.submit('test',run); self.assertTrue(started.wait(1)); w.cancel_current()
            for _ in range(100):
                if w.snapshot().state=='cancelled': break
                time.sleep(.02)
            self.assertEqual(w.snapshot().state,'cancelled')
        finally:w.close()

if __name__=='__main__': unittest.main()

class Sorter(unittest.TestCase):
    def test_persistent_session_and_keyboard_destination(self):
        from media_toolkit.sorter import SortSession
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state';(root/'one.jpg').write_bytes(b'photo');(root/'two.mp4').write_bytes(b'video')
            with SortSession(state,root) as sess:
                sess.load(context());sess.add_destination('a',root/'chosen',True);item=sess.current();sess.apply(item[0],'a',context());self.assertEqual(sess.totals(),(2,1))
            with SortSession(state,root) as sess:
                sess.load(context());self.assertEqual(sess.totals(),(2,1));self.assertEqual(sess.destinations(),[('a',str(root/'chosen'))]);sess.undo(context());self.assertEqual(sess.totals(),(2,0));self.assertTrue(Path(item[1]).is_file())
            other=Path(tmp)/'other';other.mkdir()
            with SortSession(state,other) as sess:
                sess.load(context());self.assertEqual(sess.destinations(),[])

class FileIdentity(unittest.TestCase):
    def test_windows_large_file_identifier(self):
        from unittest.mock import patch
        from media_toolkit import files, duplicates
        original=files.identity
        def large(path):
            value=original(path);value[1]+=2**100;return value
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state';(root/'a.jpg').write_bytes(b'photo');(root/'b.jpg').write_bytes(b'photo')
            with patch.object(files,'identity',large),patch.object(duplicates,'identity',large):
                result=duplicates.exact_duplicates(root,state,'photo',False,context())
                self.assertIn('2 fișiere mutate',result)
                with Journal(state/'journal.sqlite3') as journal:journal.undo(context());journal.undo(context())
                self.assertTrue((root/'a.jpg').exists());self.assertTrue((root/'b.jpg').exists())

class Corruption(unittest.TestCase):
    def test_shared_corrupt_folder_only_empty(self):
        from media_toolkit.duplicates import exact_duplicates
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state';(root/'empty.mp4').touch();(root/'empty.jpg').touch()
            self.assertIn('1 fișiere goale',exact_duplicates(root,state,'video',False,context()))
            self.assertIn('corupte (goale): 1',analyze(root,state,'Format',False,context()))
            self.assertEqual({p.name for p in (root/'Corupte').iterdir()},{'empty.mp4','empty.jpg'})
            with Journal(state/'journal.sqlite3') as journal:journal.undo(context());journal.undo(context())
            self.assertTrue((root/'empty.mp4').exists());self.assertTrue((root/'empty.jpg').exists())
