from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit import duplicates
from media_toolkit.files import Journal, identity
from test_core import context


class ExactPreflight(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name);self.root=base/'source';self.root.mkdir();self.state=base/'state'
        self.a=self.root/'a.jpg';self.b=self.root/'b.jpg'
        self.a.write_bytes(b'photo');self.b.write_bytes(b'photo')

    def test_same_size_same_mtime_edit_holds_entire_group(self):
        original=duplicates.digest;calls=0
        def hashing(path,ctx):
            nonlocal calls
            calls+=1
            value=original(path,ctx)
            if calls==2:
                expected=identity(self.b);atime=self.b.stat().st_atime_ns
                self.b.write_bytes(b'other');os.utime(self.b,ns=(atime,expected[3]))
                self.assertEqual(identity(self.b),expected)
            return value
        with patch.object(duplicates,'digest',side_effect=hashing):
            result=duplicates.exact_duplicates(self.root,self.state,'photo',False,context())
        self.assertIn('0 fișiere mutate',result)
        self.assertIn('Grupuri păstrate: 1',result)
        self.assertEqual(self.a.read_bytes(),b'photo');self.assertEqual(self.b.read_bytes(),b'other')
        self.assertFalse((self.root/'Duplicate exacte').exists())

    def test_stop_remaining_moves_after_conflict_and_undo(self):
        c=self.root/'c.jpg';c.write_bytes(b'photo')
        move=Journal.move;calls=[]
        def interrupted(journal,src,dst,ctx,**kwargs):
            calls.append(Path(src))
            if len(calls)==2:raise ValueError('simulated conflict')
            return move(journal,src,dst,ctx,**kwargs)
        with patch.object(Journal,'move',interrupted):
            result=duplicates.exact_duplicates(self.root,self.state,'photo',False,context())
        self.assertEqual(len(calls),2)
        self.assertIn('1 fișiere mutate',result)
        self.assertIn('2 erori',result)
        self.assertIn('grupuri parțiale: 1',result)
        with Journal(self.state/'journal.sqlite3') as journal:journal.undo(context())
        self.assertEqual([p.read_bytes() for p in (self.a,self.b,c)],[b'photo']*3)

    def test_unchanged_group_rehash_and_distinct_same_size(self):
        c=self.root/'c.jpg';c.write_bytes(b'other')
        with patch.object(duplicates,'digest',wraps=duplicates.digest) as hashing:
            result=duplicates.exact_duplicates(self.root,self.state,'photo',False,context())
        self.assertEqual(hashing.call_count,5)
        self.assertIn('2 fișiere mutate',result)
        self.assertEqual(c.read_bytes(),b'other')
        files=list((self.root/'Duplicate exacte').iterdir())
        self.assertEqual({p.name for p in files},{'Foto1_a.jpg','Foto1_b.jpg'})
        self.assertTrue(all(p.read_bytes()==b'photo' for p in files))
