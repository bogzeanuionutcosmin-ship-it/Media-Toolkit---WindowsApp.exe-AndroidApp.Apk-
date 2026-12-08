import shutil
from pathlib import Path
import tempfile
import unittest
from media_toolkit.engine import ffmpeg, probe
from media_toolkit.duplicates import exact_duplicates
from media_toolkit.operations import convert_one,cut,frames,remux_candidate,enhance
from media_toolkit.files import Journal
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Media(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name); self.src=self.root/'source';self.src.mkdir();self.out=self.root/'out';self.out.mkdir();self.state=self.root/'state';self.clip=self.src/'demo.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','1','-c:v','libx264','-threads','1',self.clip],context())
    def tearDown(self): self.temp.cleanup()
    def test_exact_duplicates_and_undo(self):
        shutil.copyfile(self.clip,self.src/'duplicate.mp4');(self.src/'same_size.mp4').write_bytes(b'x'*self.clip.stat().st_size)
        result=exact_duplicates(self.src,self.state,'video',False,context())
        self.assertIn('2 fișiere mutate',result); self.assertTrue((self.src/'same_size.mp4').exists());self.assertEqual({p.name for p in (self.src/'Duplicate exacte').iterdir()},{'Video1_a.mp4','Video1_b.mp4'})
        with Journal(self.state/'journal.sqlite3') as journal:journal.undo(context());journal.undo(context())
        self.assertTrue(self.clip.exists());self.assertTrue((self.src/'duplicate.mp4').exists())
    def test_analyzer_detects_actual_content(self):
        from media_toolkit.modules import analyze
        mislabeled=self.src/'looks_like_avi.avi';self.clip.rename(mislabeled)
        result=analyze(self.src,self.state,'Format',False,context())
        self.assertIn('Mutate: 1',result);self.assertTrue((self.src/'MP4'/mislabeled.name).is_file())
    def test_converter_valid_then_move(self):
        dest=convert_one(self.clip,self.out,'mkv',context(),self.state)
        self.assertEqual(dest.name,'demo_Converted.mkv'); self.assertEqual(probe(dest,context())['width'],128)
        self.assertFalse(self.clip.exists());self.assertTrue((self.out/'demo.mp4').exists())
    def test_cut(self):
        dest=Path(cut(self.clip,self.out,.2,.7,context()));self.assertTrue(self.clip.exists());self.assertAlmostEqual(probe(dest,context())['duration'],.5,delta=.1)
    def test_extract_frames(self):
        result=frames(self.clip,self.out,'png',None,context());self.assertIn('20 cadre',result);self.assertEqual(len(list((self.out/'demo').glob('*.png'))),20)
    def test_visual_duplicate_report_real_video(self):
        from media_toolkit.similarity import scan_visual
        second=self.src/'reencoded.mkv'
        ffmpeg(['-i',self.clip,'-vf','scale=96:72','-c:v','libx264','-threads','1',second],context())
        unrelated=self.src/'different.mp4'
        ffmpeg(['-f','lavfi','-i','smptebars=size=128x96:rate=20','-t','1','-c:v','libx264','-threads','1',unrelated],context())
        result=scan_visual(self.src,self.state,'video','Medie',False,context())
        self.assertIn('1 candidați',result);self.assertTrue(self.clip.exists());self.assertTrue(second.exists());self.assertTrue(unrelated.exists())
    def test_visual_duplicate_report_real_photo(self):
        from media_toolkit.similarity import scan_visual
        a=self.src/'frame.png';b=self.src/'resized.jpg'
        ffmpeg(['-i',self.clip,'-frames:v','1',a],context())
        ffmpeg(['-i',a,'-vf','scale=96:72','-frames:v','1',b],context())
        result=scan_visual(self.src,self.state,'photo','Rapid',False,context())
        self.assertIn('1 candidați',result);self.assertTrue(a.exists());self.assertTrue(b.exists())
    def test_sorter_preview_real_video(self):
        from media_toolkit.sorter import SortSession
        with SortSession(self.state,self.src) as sess:
            sess.load(context());payload=sess.preview(context());self.assertEqual(payload['error'],'');self.assertTrue(payload['image'].startswith(b'\x89PNG'));self.assertEqual(payload['total'],1)
    def test_remux_and_enhance(self):
        self.assertIn('Candidat',remux_candidate(self.clip,self.out,context()));self.assertTrue(self.clip.exists());self.assertTrue((self.out/'demo_Fixed.mp4').is_file())
        p=Path(enhance(self.clip,self.out,'Claritate',context(),True));self.assertEqual(probe(p,context())['width'],128)

if __name__=='__main__':unittest.main()
