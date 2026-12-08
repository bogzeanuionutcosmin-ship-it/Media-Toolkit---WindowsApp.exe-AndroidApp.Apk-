from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import shutil
import sqlite3
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg
from media_toolkit.intro import (capture_prefix,frames,prefix_boundary,reference_boundary,scan_intros,apply_intro_plan)
from media_toolkit.video_cut import make_index
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Intro(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir();self.state=self.root/'state';self.out=self.root/'out'
        self.reference=self.root/'intro.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','4','-c:v','libx264','-threads','1',self.reference],context())
        for i,col in enumerate(('red','blue')):
            name=self.src/f'clip{i}.mp4'
            ffmpeg(['-i',self.reference,'-f','lavfi','-i',f'color={col}:size=128x96:rate=20:d=2',
                '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','libx264','-threads','1',name],context())
        self.originals={p:p.read_bytes() for p in self.src.iterdir()}
    def tearDown(self):self.temp.cleanup()
    def plan(self):return next(self.state.glob('intro-plan-*.sqlite3'))
    def rows(self):
        with closing(sqlite3.connect(self.plan())) as db:
            return db.execute('SELECT status,low,support FROM items ORDER BY id').fetchall()
    def test_common_prefix_report_and_apply(self):
        result=scan_intros(self.src,self.state,context(),6.)
        self.assertIn('Intro propuse: 2',result);self.assertEqual(self.rows(),[('proposed',3.5,1)]*2)
        self.assertFalse(self.out.exists());self.assertEqual({p:p.read_bytes() for p in self.src.iterdir()},self.originals)
        result=apply_intro_plan(self.plan(),self.state,self.out,context())
        self.assertIn('Intro tăiate: 2; erori: 0',result);self.assertEqual(len(list(self.out.iterdir())),2)
        for p in self.out.iterdir():
            with closing(make_index(p,context())) as index:self.assertEqual(index.count,50)
        self.assertEqual({p:p.read_bytes() for p in self.src.iterdir()},self.originals)
        with self.assertRaises(ValueError):apply_intro_plan(self.plan(),self.state,self.out,context())
    def test_reference_apply_and_stale_identity(self):
        result=scan_intros(self.src,self.state,context(),6.,self.reference,0.,4.)
        self.assertIn('Intro propuse: 2',result);self.assertEqual(self.rows(),[('proposed',4.,1)]*2)
        (self.src/'clip0.mp4').write_bytes(b'changed')
        result=apply_intro_plan(self.plan(),self.state,self.out,context())
        self.assertIn('Intro tăiate: 1; erori: 1',result)
        with closing(make_index(next(self.out.iterdir()),context())) as index:self.assertEqual(index.count,40)
    def test_full_duplicate_and_static_rejected(self):
        raw,_=capture_prefix(self.reference,context(),4.)
        seq=frames(raw)
        self.assertIsNone(prefix_boundary(seq,seq))
        flat=frames(bytes(len(raw)))
        self.assertIsNone(reference_boundary(flat,flat,4.))
        self.assertIsNone(reference_boundary(seq,flat,4.))
    def test_conflicting_boundaries_held(self):
        third=self.src/'third.mp4'
        ffmpeg(['-i',self.reference,'-f','lavfi','-i','color=yellow:size=128x96:rate=20:d=3',
            '-filter_complex','[0:v]trim=duration=3,setpts=PTS-STARTPTS[a];[a][1:v]concat=n=2:v=1:a=0[v]',
            '-map','[v]','-c:v','libx264','-threads','1',third],context())
        scan_intros(self.src,self.state,context(),6.)
        with closing(sqlite3.connect(self.plan())) as db:
            rows=db.execute('SELECT status,low,high FROM items ORDER BY path').fetchall()
        self.assertEqual(rows[:2],[('ambiguous',2.5,3.5)]*2);self.assertEqual(rows[2],('proposed',2.5,2.5))
        result=apply_intro_plan(self.plan(),self.state,self.out,context())
        self.assertIn('Intro tăiate: 1',result)
    def test_candidate_saturation_holds_excess(self):
        shutil.copyfile(self.src/'clip0.mp4',self.src/'third.mp4')
        with patch('media_toolkit.intro.CAP',1):scan_intros(self.src,self.state,context(),6.)
        self.assertIn(('ambiguous',None,0),self.rows())
    def test_reencoded_intro_at_different_resolution_and_fps(self):
        resized=self.root/'resized';resized.mkdir()
        for i,(col,size,rate) in enumerate((('red','96x72','15'),('blue','160x120','25'))):
            ffmpeg(['-i',self.reference,'-f','lavfi','-i',f'color={col}:size=128x96:rate=20:d=2',
                '-filter_complex',f'[0:v][1:v]concat=n=2:v=1:a=0,scale={size},fps={rate}[v]',
                '-map','[v]','-c:v','libx264','-threads','1','-crf','25',resized/f'{i}.mp4'],context())
        summary=scan_intros(resized,self.state,context(),6.)
        self.assertIn('Intro propuse: 2',summary)
        self.assertEqual(self.rows(),[('proposed',3.5,1)]*2)
    def test_selected_model_fragment_not_entire_clip(self):
        model=self.root/'with_preamble.mp4'
        ffmpeg(['-f','lavfi','-i','color=red:size=128x96:rate=20:d=2','-i',self.reference,
            '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','libx264','-threads','1',model],context())
        summary=scan_intros(self.src,self.state,context(),6.,model,2.,6.)
        self.assertIn('Intro propuse: 2',summary)
    def test_unrelated_prefix_not_applied(self):
        ffmpeg(['-f','lavfi','-i','smptebars=size=128x96:rate=20','-t','6','-c:v','libx264','-threads','1',self.src/'unrelated.mp4'],context())
        scan_intros(self.src,self.state,context(),6.,self.reference,0.,4.)
        with closing(sqlite3.connect(self.plan())) as db:
            row=db.execute("SELECT status FROM items WHERE path LIKE '%unrelated.mp4'").fetchone()
        self.assertEqual(row,('no_match',))
