from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from media_toolkit.sorter import SortSession
from media_toolkit.files import identity
from test_core import context


class SorterNavigation(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.root=Path(self.temp.name)/'source';self.root.mkdir()
        self.state=self.root.parent/'state'
        for i in range(3):(self.root/f'{i}.jpg').write_bytes(str(i).encode())
    def tearDown(self):self.temp.cleanup()
    def test_previous_and_next_persist_without_history_changes(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());first=s.current()
            self.assertIn('Nu există',s.navigate(-1,context()))
            s.navigate(1,context());second=s.current()
            self.assertGreater(second[0],first[0])
            self.assertEqual(s.totals(),(3,0))
        with SortSession(self.state,self.root) as s:
            s.load(context());self.assertEqual(s.current(),second)
            s.navigate(-1,context());self.assertEqual(s.current(),first)
            self.assertEqual(s.totals(),(3,0))
        self.assertFalse((self.state/'journal.sqlite3').exists())
    def test_review_skipped_then_move_without_double_count(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());first=s.current()
            s.apply(first[0],'skip',context())
            self.assertEqual(s.totals(),(3,1))
            s.navigate(-1,context());self.assertEqual(s.current(),first)
            self.assertEqual(s.item_state(first[0]),'skipped')
            self.assertEqual(s.totals(),(3,1))
            s.add_destination('a',self.root/'target',True)
            s.apply(first[0],'a',context(),identity(first[1]))
            self.assertEqual(s.totals(),(3,1))
            self.assertTrue((self.root/'target'/Path(first[1]).name).exists())
            second=s.current();s.navigate(-1,context())
            self.assertEqual(s.current(),second)
            s.undo(context(),'move')
            self.assertEqual(s.current(),first);self.assertEqual(s.totals(),(3,0))
    def test_revisit_after_all_skipped_and_no_implicit_undo(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());last=None
            while s.current():
                last=s.current();s.apply(last[0],'skip',context())
            self.assertEqual(s.totals(),(3,3))
            s.navigate(-1,context());self.assertEqual(s.current(),last)
            self.assertEqual(s.totals(),(3,3))
            s.apply(last[0],'skip',context())
            self.assertIsNone(s.current());self.assertEqual(s.totals(),(3,3))
    def test_stale_item_and_other_source_cursor(self):
        with SortSession(self.state,self.root) as s:
            s.load(context());first=s.current()
            s.navigate(1,context())
            with self.assertRaises(ValueError):s.apply(first[0],'delete',context())
            self.assertTrue(Path(first[1]).exists())
            self.assertEqual(s.totals(),(3,0))
        other=self.root.parent/'other';other.mkdir();(other/'a.jpg').touch()
        with SortSession(self.state,other) as s:
            s.load(context());self.assertEqual(Path(s.current()[1]).parent,other)
            self.assertEqual(s.totals(),(1,0))
