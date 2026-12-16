from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit import duplicate_plan as dp
from media_toolkit.catalog import Catalog
from media_toolkit.visual_transforms import sample, plain_keys, paired_keys, RGB_BYTES
from test_core import context


def fingerprint(seed):
    return sample(0.,random.Random(seed).randbytes(RGB_BYTES))


class SaturationRecovery(unittest.TestCase):
    def database(self):
        db=sqlite3.connect(':memory:')
        db.executescript('''CREATE TABLE bands(band INTEGER,value INTEGER,item INTEGER,
            PRIMARY KEY(band,value,item)) WITHOUT ROWID;
            CREATE TABLE transform_bands(variant TEXT,band INTEGER,value INTEGER,item INTEGER,
            PRIMARY KEY(variant,band,value,item)) WITHOUT ROWID;''')
        self.addCleanup(db.close)
        return db

    def test_sparse_saturation_can_recover_selective_candidate(self):
        db=self.database();sig=[fingerprint(4)]
        band,value=next(iter(plain_keys(sig)))
        db.executemany('INSERT INTO bands VALUES(?,?,?)',((band,value,i) for i in range(1,130)))
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('plain',band,value,500) for band,value in paired_keys(sig)))
        hints,saturated,recovered=dp.retrieve_candidates(db,sig,{},context())
        self.assertEqual(hints,{500:{('plain','plain')}})
        self.assertTrue(saturated);self.assertTrue(recovered)

    def test_dense_saturation_never_expands_search(self):
        db=self.database();sig=[fingerprint(4)]
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('plain',band,value,i) for band,value in paired_keys(sig) for i in range(1,130)))
        with patch.object(dp,'candidate_hints',wraps=dp.candidate_hints) as search:
            self.assertEqual(dp.retrieve_candidates(db,sig,{},context(),dense=True),({},True,False))
            self.assertEqual(search.call_count,1)
            search.reset_mock()
            self.assertEqual(dp.retrieve_candidates(db,sig,{},context()),({},True,False))
            self.assertEqual(search.call_count,2)

    def test_non_saturated_path_unchanged(self):
        db=self.database();sig=[fingerprint(4)]
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('plain',band,value,3) for band,value in paired_keys(sig)))
        with patch.object(dp,'candidate_hints',wraps=dp.candidate_hints) as search:
            self.assertEqual(dp.retrieve_candidates(db,sig,{},context()),
                             ({3:{('plain','plain')}},False,False))
            self.assertEqual(search.call_count,1)

    def test_recovered_strong_match_is_review_only_in_actual_plan(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state'
            first=root/'a.png';second=root/'b.png'
            first.write_bytes(b'fake fixture A');second.write_bytes(b'fake fixture B')
            sig=[fingerprint(4)]
            with Catalog(state) as index:
                total=index.scan(root,context(),False,'photo')
                first_id=index.db.execute('SELECT MIN(id) FROM media').fetchone()[0]
                with patch.object(dp,'probe',return_value={'width':100,'height':100,'duration':None,'fps':None}), \
                     patch.object(dp,'sample_media',return_value=sig), \
                     patch.object(dp,'retrieve_candidates',side_effect=[
                         ({},False,False),({first_id:{('plain','plain')}},True,True)]):
                    dp.analyze_index(index,'photo','Rapid',context(),total)
                self.assertEqual(index.db.execute('SELECT strong,evidence FROM edges').fetchall(),
                                 [(0,'review:saturated:plain')])
                plan=sqlite3.connect(':memory:')
                try:
                    dp.plan_moves(index,plan,root,'photo',context())
                    self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='held'").fetchone()[0],2)
                    self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='planned'").fetchone()[0],0)
                    self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE error LIKE 'Index candidați saturat%'").fetchone()[0],1)
                    self.assertEqual(plan.execute('SELECT COUNT(DISTINCT family) FROM moves').fetchone()[0],2)
                finally:plan.close()
            self.assertEqual(first.read_bytes(),b'fake fixture A')
            self.assertEqual(second.read_bytes(),b'fake fixture B')
            self.assertFalse((state/'journal.sqlite3').exists())
