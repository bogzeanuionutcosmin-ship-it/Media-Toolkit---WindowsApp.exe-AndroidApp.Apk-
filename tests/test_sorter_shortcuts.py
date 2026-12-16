from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from media_toolkit.sorter import SortSession
from media_toolkit.jobs import Cancelled
from test_core import context


class SorterSettings(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)/'source';self.root.mkdir()
        self.state=self.root.parent/'state';self.file=self.root/'one.jpg';self.file.write_bytes(b'one')
    def tearDown(self):self.temp.cleanup()
    def test_reassign_destination_persists_without_media_mutation(self):
        target=self.root/'target'
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',target,True)
            s.reassign_destination('A','7',context())
            self.assertEqual(s.destinations(),[('7',str(target))])
            self.assertEqual(s.totals(),(1,0));self.assertEqual(self.file.read_bytes(),b'one')
        with SortSession(self.state,self.root) as s:
            s.load(context());self.assertEqual(s.destinations(),[('7',str(target))])
            with self.assertRaises(ValueError):s.apply(s.current()[0],'a',context())
            s.apply(s.current()[0],'7',context());s.undo(context(),'move')
            self.assertEqual(self.file.read_bytes(),b'one')

    def test_reassign_rejects_reserved_occupied_invalid_or_missing(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',self.root/'a',True);s.add_destination('b',self.root/'b',True)
            before=s.destinations()
            for old,new in (('a','s'),('a','b'),('a','xx'),('q','5')):
                with self.assertRaises(ValueError):s.reassign_destination(old,new,context())
                self.assertEqual(s.destinations(),before)
            s.reassign_destination('a','a',context())
            self.assertEqual(s.destinations(),before)

    def test_rename_undo_preserves_new_key_and_unrelated_old_key(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',self.root/'a',True)
            (self.root/'a'/'keep').write_bytes(b'keep')
            s.rename_folder('a','renamed',context());s.reassign_destination('a','b',context())
            s.add_destination('a',self.root/'unrelated',True)
            s.undo_folder(context())
            self.assertEqual(s.destinations(),[('a',str(self.root/'unrelated')),('b',str(self.root/'a'))])
            self.assertEqual((self.root/'a'/'keep').read_bytes(),b'keep')
            self.assertFalse((self.root/'renamed').exists())

    def test_reassigned_key_survives_global_undo_chain(self):
        from media_toolkit.files import Journal
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',self.root/'a',True)
            s.rename_folder('a','b',context());s.rename_folder('a','c',context())
            s.reassign_destination('a','9',context())
        with Journal(self.state/'journal.sqlite3') as journal:
            journal.undo(context());journal.undo(context())
        with SortSession(self.state,self.root) as s:
            s.load(context());self.assertEqual(s.destinations(),[('9',str(self.root/'a'))])

    def test_customize_persist_and_reuse_default_keys(self):
        other=self.root/'two.jpg';other.write_bytes(b'two')
        with SortSession(self.state,self.root) as s:
            s.load(context())
            self.assertEqual(s.shortcuts(),{'skip':'s','delete':'x','undo':'z'})
            s.set_shortcuts('1','2','3')
            s.add_destination('s',self.root/'target',True)
            with self.assertRaises(ValueError):s.set_shortcuts('S','X','Z')
            with self.assertRaises(ValueError):s.add_destination('1',self.root/'collision',True)
            first=s.current();s.apply(first[0],'s',context())
            self.assertTrue((self.root/'target'/Path(first[1]).name).exists())
            second=s.current();s.apply(second[0],'skip',context())
            self.assertTrue(Path(second[1]).exists())
            s.undo(context(),'skip');s.apply(s.current()[0],'delete',context())
        with SortSession(self.state,self.root) as s:
            s.load(context());self.assertEqual(s.shortcuts(),{'skip':'1','delete':'2','undo':'3'})
            s.undo(context(),'delete');self.assertTrue(Path(second[1]).exists())
        root2=self.root.parent/'other';root2.mkdir()
        with SortSession(self.state,root2) as s:
            s.load(context());self.assertEqual(s.shortcuts(),{'skip':'s','delete':'x','undo':'z'})
            self.assertEqual(s.destinations(),[])
    def test_reject_duplicate_invalid_and_folder_shortcut(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',self.root/'a',True)
            for vals in [('a','2','3'),('1','1','3'),('ab','2','3'),('ă','2','3'),('!','2','3')]:
                with self.assertRaises(ValueError):s.set_shortcuts(*vals)
            self.assertEqual(s.shortcuts(),{'skip':'s','delete':'x','undo':'z'})
    def test_folder_restore_does_not_replace_action_shortcut(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',self.root/'a',True)
            s.delete_folder('a',context());s.set_shortcuts('a','x','z')
            with self.assertRaisesRegex(ValueError,'restaurat'):s.undo_folder(context())
            self.assertTrue((self.root/'a').exists())
            self.assertEqual(s.destinations(),[]);self.assertEqual(s.shortcuts()['skip'],'a')
            s.add_destination('b',self.root/'a')
    def test_refresh_adds_paths_but_never_replays_processed(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());s.add_destination('a',self.root/'target',True)
            s.apply(s.current()[0],'a',context())
            self.file.write_bytes(b'new file at old path')
            new=self.root/'new.jpg';new.write_bytes(b'new')
            self.assertIn('1 fișiere noi',s.refresh_inventory(context()))
            self.assertEqual(s.totals(),(2,1));self.assertEqual(Path(s.current()[1]),new)
            self.assertIn('0 fișiere noi',s.refresh_inventory(context()))
            with self.assertRaises(ValueError):s.undo(context(),'move')
            self.assertEqual(self.file.read_bytes(),b'new file at old path')
            self.assertEqual((self.root/'target'/'one.jpg').read_bytes(),b'one')
    def test_interrupted_refresh_preserves_counts_and_retries(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());s.apply(s.current()[0],'skip',context())
            for i in range(600):(self.root/f'new{i}.jpg').touch()
            ctx=context();ctx.progress=lambda *args,**kwargs:ctx.cancel.set()
            with self.assertRaises(Cancelled):s.refresh_inventory(ctx)
            total,done=s.totals()
            self.assertEqual(total,s.db.execute('SELECT COUNT(*) FROM items').fetchone()[0])
            self.assertEqual(done,1);self.assertLess(total,601)
        with SortSession(self.state,self.root) as s:
            s.load(context());s.refresh_inventory(context());self.assertEqual(s.totals(),(601,1))
    def test_missing_source_not_marked_complete(self):
        missing=self.root.parent/'missing'
        with SortSession(self.state,missing) as s:
            with self.assertRaises(ValueError):s.load(context())
            self.assertIsNone(s.db.execute("SELECT value FROM config WHERE name='scan_complete'").fetchone())
            missing.mkdir();(missing/'new.png').touch();s.load(context());self.assertEqual(s.totals(),(1,0))
