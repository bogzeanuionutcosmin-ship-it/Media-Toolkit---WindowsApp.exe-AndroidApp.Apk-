from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit.files import Journal,direct_directory_identity,move_directory
from media_toolkit.jobs import Cancelled
from media_toolkit.sorter import SortSession
from test_core import context


class FolderLifecycle(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)/'source';self.root.mkdir()
        self.state=self.root.parent/'state';self.media=self.root/'photo.jpg';self.media.write_bytes(b'photo')
    def tearDown(self):self.temp.cleanup()
    def session(self):
        s=SortSession(self.state,self.root)
        try:s.load(context());return s
        except BaseException:s.close();raise
    def test_nonempty_rename_undo_and_previous_file_move(self):
        with self.session() as s:
            a=self.root/'target';b=self.root/'renamed'
            s.add_destination('a',a,True);s.apply(s.current()[0],'a',context())
            (a/'nested').mkdir();(a/'nested'/'note.txt').write_bytes(b'notes')
            expected=direct_directory_identity(a);s.rename_folder('a','renamed',context())
            self.assertFalse(a.exists());self.assertEqual(direct_directory_identity(b),expected)
            self.assertEqual(s.destinations(),[('a',str(b))]);self.assertEqual((b/'nested'/'note.txt').read_bytes(),b'notes')
            with self.assertRaises(ValueError):s.undo(context(),'move')
            s.undo_folder(context());s.undo(context(),'move')
            self.assertEqual(s.destinations(),[('a',str(a))]);self.assertEqual(self.media.read_bytes(),b'photo')
            self.assertEqual((a/'nested'/'note.txt').read_bytes(),b'notes')
    def test_delete_restore_after_restart_no_overwrite(self):
        with self.session() as s:
            a=self.root/'target';s.add_destination('a',a,True)
            (a/'child').mkdir();(a/'child'/'keep.bin').write_bytes(b'original')
            s.delete_folder('a',context())
            self.assertFalse(a.exists());self.assertEqual(s.destinations(),[])
        with self.session() as s:
            a.mkdir();(a/'new.txt').write_bytes(b'new')
            with self.assertRaises(ValueError):s.undo_folder(context())
            self.assertEqual((a/'new.txt').read_bytes(),b'new')
            (a/'new.txt').unlink();a.rmdir()
            s.undo_folder(context());self.assertEqual((a/'child'/'keep.bin').read_bytes(),b'original')
            self.assertEqual(s.destinations(),[('a',str(a))])
    def test_crash_after_journal_commit_and_undo(self):
        original=Journal.move_directory
        def crash(j,*args,**kwargs):
            original(j,*args,**kwargs);raise Cancelled('simulated restart')
        with self.session() as s:
            a=self.root/'a';b=self.root/'b';s.add_destination('a',a,True)
            (a/'keep').write_bytes(b'keep')
            with patch.object(Journal,'move_directory',crash),self.assertRaises(Cancelled):
                s.rename_folder('a','b',context())
            self.assertEqual(s.destinations(),[('a',str(a))]);self.assertTrue(b.exists())
        original_undo=Journal.undo
        def crash_undo(j,*args,**kwargs):
            original_undo(j,*args,**kwargs);raise Cancelled('restart')
        with self.session() as s:
            self.assertEqual(s.destinations(),[('a',str(b))])
            with patch.object(Journal,'undo',crash_undo),self.assertRaises(Cancelled):s.undo_folder(context())
        with self.session() as s:
            self.assertEqual(s.destinations(),[('a',str(a))]);self.assertEqual((a/'keep').read_bytes(),b'keep')
        with Journal(self.state/'journal.sqlite3') as journal:
            self.assertEqual(journal.db.execute('SELECT state FROM operations').fetchall(),[('undone',)])
    def test_crash_between_rename_and_journal_confirm(self):
        def crash(src,dst,ctx,expected):
            move_directory(src,dst,ctx,expected);raise Cancelled('after rename')
        with self.session() as s:
            a=self.root/'a';b=self.root/'b';s.add_destination('a',a,True)
            with patch('media_toolkit.files.move_directory',crash),self.assertRaises(Cancelled):
                s.rename_folder('a','b',context())
        with self.session() as s:
            self.assertEqual(s.destinations(),[('a',str(b))]);s.undo_folder(context());self.assertTrue(a.exists())
    def test_global_undo_and_chain_reconciles(self):
        with self.session() as s:
            a=self.root/'a';s.add_destination('a',a,True)
            s.rename_folder('a','b',context());s.rename_folder('a','c',context())
        with Journal(self.state/'journal.sqlite3') as j:j.undo(context());j.undo(context())
        with self.session() as s:self.assertEqual(s.destinations(),[('a',str(a))])
    def test_later_file_move_requires_undo_first(self):
        with self.session() as s:
            a=self.root/'a';s.add_destination('a',a,True);s.rename_folder('a','b',context())
            s.apply(s.current()[0],'a',context())
            with self.assertRaisesRegex(ValueError,'ulterioare'):s.undo_folder(context())
            s.undo(context(),'move');s.undo_folder(context());self.assertTrue(a.exists())
    def test_external_reserved_nested_and_invalid_names(self):
        with self.session() as s:
            a=self.root/'a';s.add_destination('a',a,True)
            child=a/'nested';child.mkdir();s.add_destination('b',child)
            with self.assertRaises(ValueError):s.delete_folder('a',context())
            s.remove_destination('b')
            external=self.root.parent/'external';external.mkdir();s.add_destination('e',external)
            with self.assertRaises(ValueError):s.delete_folder('e',context())
            for name in ('Corupte','NUL','a:stream','..','bad.','x/y','x\\y'):
                with self.assertRaises(ValueError):s.rename_folder('a',name,context())
            self.assertTrue(a.exists());self.assertTrue(external.exists())
    def test_undo_by_action_independently(self):
        extra=self.root/'extra.jpg';extra.write_bytes(b'extra')
        third=self.root/'third.jpg';third.write_bytes(b'third')
        with self.session() as s:
            a=self.root/'a';s.add_destination('a',a,True)
            first=s.current();s.apply(first[0],'a',context())
            second=s.current();s.apply(second[0],'x',context())
            last=s.current();s.apply(last[0],'s',context())
            self.assertEqual(s.totals(),(3,3))
            s.undo(context(),'move');self.assertTrue(Path(first[1]).exists());self.assertFalse(Path(second[1]).exists())
            s.undo(context(),'delete');self.assertTrue(Path(second[1]).exists())
            s.undo(context(),'skip');self.assertEqual(s.totals(),(3,0))
    def test_collision_at_native_rename_boundary(self):
        with self.session() as s:
            a=self.root/'a';b=self.root/'b';s.add_destination('a',a,True)
            from media_toolkit.files import _rename_directory_noreplace
            def race(src,dst):
                dst.mkdir();_rename_directory_noreplace(src,dst)
            with patch('media_toolkit.files._rename_directory_noreplace',race),self.assertRaises(OSError):
                s.rename_folder('a','b',context())
            self.assertTrue(a.exists());self.assertTrue(b.exists())
        with self.assertRaises(ValueError):self.session()
