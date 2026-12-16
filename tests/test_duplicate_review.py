from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import sqlite3
import unittest
from unittest.mock import patch

from media_toolkit import duplicate_review as review
from media_toolkit.jobs import Cancelled
from test_core import context


class Review(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        base=Path(self.tmp.name);self.state=base/'state';self.state.mkdir()
        self.root=base/'source';self.root.mkdir()
        self.a=self.root/'a.png';self.a.write_bytes(b'a')
        self.b=self.root/'b.png';self.b.write_bytes(b'b')
        self.plan=self.state/'duplicate-plan-test.sqlite3'
        self.db=sqlite3.connect(self.plan);self.addCleanup(self.db.close)
        self.db.executescript('''CREATE TABLE run(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE moves(src TEXT,dst TEXT,status TEXT,content_hash TEXT);
            CREATE TABLE candidates(source TEXT,candidate TEXT,strong INTEGER,evidence TEXT);''')
        self.db.executemany('INSERT INTO run VALUES(?,?)',
            [('status','ready'),('root',str(self.root)),('kind','photo'),('content_validation','sha256-v1')])
        self.db.executemany('INSERT INTO moves VALUES(?,?,?,?)',
            [(str(p),None,'held',hashlib.sha256(p.read_bytes()).hexdigest()) for p in (self.a,self.b)])
        self.db.execute('INSERT INTO candidates VALUES(?,?,?,?)',(str(self.a),str(self.b),0,'review:test'))
        self.db.commit()

    def test_keyset_pages_and_filter(self):
        self.db.executemany('INSERT INTO candidates VALUES(?,?,?,?)',
            ((str(self.a),str(self.b),i%2,'test') for i in range(150)))
        self.db.commit()
        first=review.page(self.plan,self.state,context(),weak=False)
        self.assertEqual(len(first['rows']),50);self.assertFalse(first['previous']);self.assertTrue(first['next'])
        second=review.page(self.plan,self.state,context(),weak=False,cursor=first['rows'][-1][0])
        self.assertEqual(second['rows'][0][0],51)
        back=review.page(self.plan,self.state,context(),weak=False,cursor=51,previous=True)
        self.assertEqual(back['rows'],first['rows']);self.assertFalse(back['previous'])
        weak=review.page(self.plan,self.state,context())
        self.assertTrue(all(row[3]==0 for row in weak['rows']))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM candidates').fetchone()[0],151)

    def test_plan_scope_status_and_cancel(self):
        with self.assertRaises(ValueError):review.page(self.plan,self.root,context())
        ctx=context();ctx.cancel.set()
        with self.assertRaises(Cancelled):review.page(self.plan,self.state,ctx)
        self.db.execute("UPDATE run SET value='applying' WHERE key='status'");self.db.commit()
        with self.assertRaises(ValueError):review.page(self.plan,self.state,context())

    def test_verified_pair_and_changed_content(self):
        row=review.page(self.plan,self.state,context())['rows'][0]
        raw=bytes(review.WIDTH*review.HEIGHT*3)
        with patch.object(review,'ffmpeg',return_value=raw) as decode:
            result=review.preview_pair(self.plan,self.state,row,0,context())
            self.assertEqual(decode.call_count,2)
            self.assertTrue(all(x['image']==review.HEADER+raw for x in result))
            self.b.write_bytes(b'changed')
            decode.reset_mock()
            result=review.preview_pair(self.plan,self.state,row,0,context())
            self.assertEqual(decode.call_count,1);self.assertIsNone(result[1]['image'])
            self.assertIn('Conținut schimbat',result[1]['error'])
        self.assertEqual(self.a.read_bytes(),b'a');self.assertEqual(self.b.read_bytes(),b'changed')

    def test_moved_path_and_outside_source_refusal(self):
        row=review.page(self.plan,self.state,context())['rows'][0]
        moved=self.root/'new.png';self.b.rename(moved)
        self.db.execute("UPDATE moves SET status='moved',dst=? WHERE src=?",(str(moved),str(self.b)));self.db.commit()
        with patch.object(review,'ffmpeg',return_value=bytes(review.WIDTH*review.HEIGHT*3)):
            result=review.preview_pair(self.plan,self.state,row,0,context())
            self.assertEqual(Path(result[1]['path']),moved.resolve())
        outside=self.root.parent/'outside.png';moved.rename(outside)
        self.db.execute('UPDATE moves SET dst=? WHERE src=?',(str(outside),str(self.b)));self.db.commit()
        with patch.object(review,'ffmpeg',return_value=bytes(review.WIDTH*review.HEIGHT*3)) as decode:
            result=review.preview_pair(self.plan,self.state,row,0,context())
            self.assertIsNone(result[1]['image']);self.assertEqual(decode.call_count,1)
        self.assertEqual(outside.read_bytes(),b'b')

    def test_stale_pair_and_legacy_plan(self):
        row=review.page(self.plan,self.state,context())['rows'][0]
        self.db.execute("UPDATE candidates SET evidence='changed'");self.db.commit()
        with self.assertRaises(ValueError):review.preview_pair(self.plan,self.state,row,0,context())
        self.db.execute("DELETE FROM run WHERE key='content_validation'");self.db.commit()
        row=review.page(self.plan,self.state,context())['rows'][0]
        with patch.object(review,'ffmpeg') as decode:
            result=review.preview_pair(self.plan,self.state,row,0,context())
            decode.assert_not_called()
        self.assertTrue(all(x['image'] is None for x in result))
