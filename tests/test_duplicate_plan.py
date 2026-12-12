from pathlib import Path
import shutil
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from media_toolkit.catalog import Catalog
from media_toolkit.duplicate_plan import (analyze_index, apply_plan, build_families,
    full_duplicates, plan_moves, strong_match)
from media_toolkit.engine import ffmpeg
from media_toolkit.files import Journal, identity
from test_core import context


class GroupRules(unittest.TestCase):
    def test_complete_link_prevents_chain(self):
        db=sqlite3.connect(':memory:')
        db.executescript("""CREATE TABLE details(id INTEGER PRIMARY KEY,rep INTEGER,family INTEGER,status TEXT,saturated INTEGER);
            INSERT INTO details VALUES(1,1,1,'ok',0),(2,2,2,'ok',0),(3,3,3,'ok',0);
            CREATE TABLE edges(a INTEGER,b INTEGER,strong INTEGER);
            INSERT INTO edges VALUES(1,2,1),(2,3,1);""")
        build_families(db,context())
        self.assertEqual(db.execute('SELECT family FROM details ORDER BY id').fetchall(),[(1,),(1,),(3,)])
        db.close()

    def test_static_frames_do_not_qualify_for_automatic_video_move(self):
        a=[(float(i),0x1234567890,80,30,bytes([80])*2187) for i in range(7)]
        self.assertFalse(strong_match(a,a,'video','Strict'))

    def test_color_mismatch_does_not_qualify_for_photo(self):
        a=[(0.,0x1234567890,80,30,bytes([80])*2187)]
        b=[(0.,0x1234567890,80,30,bytes([130])*2187)]
        self.assertFalse(strong_match(a,b,'photo','Rapid'))

    def test_whole_group_held_after_source_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state'
            a=root/'a.jpg';b=root/'b.jpg';a.write_bytes(b'photo');b.write_bytes(a.read_bytes())
            with Catalog(state) as index, sqlite3.connect(state/'test.sqlite3') as plan:
                total=index.scan(root,context(),False,'photo')
                with patch('media_toolkit.duplicate_plan.probe',return_value={'width':100,'height':100,'fps':None,'duration':None}), patch('media_toolkit.duplicate_plan.rich_samples',return_value=[]):
                    analyze_index(index,'photo','Rapid',context(),total)
                plan_moves(index,plan,root,'photo',context())
                self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='planned'").fetchone()[0],2)
                b.write_bytes(b'changed content')
                apply_plan(plan,state,context())
                self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='held'").fetchone()[0],2)
                self.assertTrue(a.exists());self.assertEqual(b.read_bytes(),b'changed content')
            plan.close()

    def test_same_size_same_mtime_edit_holds_whole_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state'
            a=root/'a.jpg';b=root/'b.jpg';a.write_bytes(b'photo');b.write_bytes(b'photo')
            with Catalog(state) as index:
                plan=sqlite3.connect(state/'test.sqlite3')
                try:
                    total=index.scan(root,context(),False,'photo')
                    with patch('media_toolkit.duplicate_plan.probe',return_value={'width':100,'height':100,'fps':None,'duration':None}), patch('media_toolkit.duplicate_plan.rich_samples',return_value=[]):
                        analyze_index(index,'photo','Rapid',context(),total)
                    plan_moves(index,plan,root,'photo',context())
                    expected=identity(b);atime=b.stat().st_atime_ns
                    b.write_bytes(b'other');os.utime(b,ns=(atime,expected[3]))
                    self.assertEqual(identity(b),expected)
                    apply_plan(plan,state,context())
                    self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='held'").fetchone()[0],2)
                    self.assertEqual(a.read_bytes(),b'photo');self.assertEqual(b.read_bytes(),b'other')
                finally:plan.close()

    def test_legacy_plan_refused_before_journal_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)
            plan=sqlite3.connect(':memory:')
            try:
                plan.execute('CREATE TABLE run(key TEXT,value TEXT)')
                plan.execute("INSERT INTO run VALUES('status','ready')")
                with self.assertRaisesRegex(ValueError,'Plan vechi'):
                    apply_plan(plan,state,context())
                self.assertFalse((state/'journal.sqlite3').exists())
            finally:plan.close()

    def test_suffix_ab_reserved_with_large_exact_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state'
            for i in range(60):(root/f'p{i}.jpg').write_bytes(b'photo')
            with Catalog(state) as index, sqlite3.connect(state/'test.sqlite3') as plan:
                total=index.scan(root,context(),False,'photo')
                with patch('media_toolkit.duplicate_plan.probe',return_value={'width':100,'height':100,'fps':None,'duration':None}), patch('media_toolkit.duplicate_plan.rich_samples',return_value=[]):
                    analyze_index(index,'photo','Rapid',context(),total)
                plan_moves(index,plan,root,'photo',context())
                names=[Path(dst).stem for (dst,) in plan.execute('SELECT dst FROM moves')]
                self.assertEqual(len(names),len(set(names)))
                self.assertNotIn('Foto1_ab',names);self.assertIn('Foto1_a',names);self.assertIn('Foto1_b',names)
            plan.close()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class FullAnalysis(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)/'source';self.root.mkdir();self.state=self.root.parent/'state'
    def tearDown(self):self.temp.cleanup()
    def read_plan(self):
        return sqlite3.connect(next(self.state.glob('duplicate-plan-*.sqlite3')))
    def test_trimmed_and_resized_mixed_family_and_undo(self):
        a=self.root/'long.mp4';b=self.root/'short.mkv';copy=self.root/'copy.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','7','-c:v','libx264','-threads','1',a],context())
        ffmpeg(['-ss','1','-i',a,'-t','4','-vf','scale=96:72','-c:v','libx264','-threads','1',b],context())
        shutil.copyfile(a,copy)
        other=self.root/'different.mp4'
        ffmpeg(['-f','lavfi','-i','smptebars=size=128x96:rate=20','-t','3','-c:v','libx264','-threads','1',other],context())
        original={p.name:p.read_bytes() for p in (a,b,copy,other)}
        result=full_duplicates(self.root,self.state,'video','Medie',False,context())
        self.assertIn('probabile: 3',result);self.assertIn('redenumite: 1',result)
        group=list((self.root/'Duplicate probabile').iterdir())
        self.assertEqual(len(group),3);self.assertEqual(len([p for p in group if '_ab.' in p.name]),1)
        plan=self.read_plan()
        try:
            self.assertEqual(plan.execute("SELECT value FROM run WHERE key='status'").fetchone()[0],'finished')
            self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='moved'").fetchone()[0],4)
        finally:plan.close()
        with Journal(self.state/'journal.sqlite3') as j:
            for _ in range(4):j.undo(context())
        self.assertEqual({p.name:p.read_bytes() for p in self.root.iterdir() if p.is_file()},original)
    def test_photo_quality_group_ties_numbering_and_empty(self):
        a=self.root/'orig.png';b=self.root/'copy.png';empty=self.root/'empty.jpg'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=1','-frames:v','1','-threads','1',a],context())
        shutil.copyfile(a,b);empty.touch()
        reserved=self.root/'Duplicate probabile';reserved.mkdir();(reserved/'Foto42_c.jpg').write_bytes(b'keep')
        result=full_duplicates(self.root,self.state,'photo','Rapid',False,context())
        self.assertIn('Exacte: 2',result);self.assertIn('goale: 1',result)
        names=[p.stem for p in (self.root/'Duplicate exacte').iterdir()]
        self.assertEqual({name.rsplit('_',1)[1] for name in names},{'a','b'})
        self.assertTrue(all(int(name[4:].split('_')[0])>42 for name in names))
        self.assertEqual((reserved/'Foto42_c.jpg').read_bytes(),b'keep')
        self.assertEqual(len(list((self.root/'Corupte').iterdir())),1)
    def test_photo_reencoded_probable_family(self):
        a=self.root/'original.png';b=self.root/'resized.jpg'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=1','-frames:v','1',a],context())
        ffmpeg(['-i',a,'-vf','scale=96:72','-frames:v','1',b],context())
        result=full_duplicates(self.root,self.state,'photo','Rapid',False,context())
        self.assertIn('probabile: 2',result)
        self.assertEqual(len(list((self.root/'Duplicate probabile').iterdir())),2)
        self.assertEqual(len(list(self.state.glob('duplicate-plan-*.csv'))),2)

    def test_quality_and_length_have_separate_roles(self):
        a=self.root/'long.mp4';b=self.root/'better.mkv'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','7','-c:v','libx264','-threads','1',a],context())
        ffmpeg(['-ss','1','-i',a,'-t','4','-vf','scale=256:192','-c:v','libx264','-threads','1',b],context())
        result=full_duplicates(self.root,self.state,'video','Medie',False,context())
        self.assertIn('probabile: 2',result)
        plan=self.read_plan()
        try:
            rows={Path(src).name:Path(dst).name for src,dst in plan.execute("SELECT src,dst FROM moves")}
            self.assertTrue(rows['long.mp4'].endswith('_b.mp4'))
            self.assertTrue(rows['better.mkv'].endswith('_a.mkv'))
        finally:plan.close()
