from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg, MediaError
from media_toolkit.jobs import Cancelled
from media_toolkit.playback import PPM_HEADER, FRAME_BYTES
from media_toolkit.video_cut import make_index, preview_frame, cut_indexed, cut, auto_trim
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Cut(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir();self.clip=self.src/'demo.mp4'
        self.out=self.root/'output';self.state=self.root/'state'
        # Real variable-frame-rate video with regularly spaced keyframes
        # and a tone; no content hidden behind approximate fps metadata.
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
            '-t','3','-vf','select=not(mod(n\\,3))+not(mod(n\\,7))','-fps_mode','vfr','-c:v','libx264','-g','5','-threads','1','-c:a','aac',self.clip],context())
    def tearDown(self):self.temp.cleanup()
    def test_exact_vfr_keep_and_frame_preview(self):
        before=self.clip.read_bytes()
        with closing(make_index(self.clip,context(),self.state)) as idx:
            self.assertEqual(idx.count,32);self.assertEqual(idx.frame_at(.25),3)
            self.assertNotEqual(idx.seconds(2)-idx.seconds(1),idx.seconds(3)-idx.seconds(2))
            frame=preview_frame(idx,20,context());self.assertEqual(len(frame),len(PPM_HEADER)+FRAME_BYTES)
            self.assertNotEqual(frame,preview_frame(idx,19,context()))
            output=cut_indexed(idx,self.out,19,24,context())
            with closing(make_index(output,context())) as result:
                self.assertEqual(result.count,5);self.assertEqual(len(result.audio),1)
                self.assertAlmostEqual(result.duration,idx.seconds(24)-idx.seconds(19),delta=.004)
                # Same selected frame after lossy encode must be closer than
                # an unrelated time in this moving synthetic video.
                actual=preview_frame(result,1,context())[len(PPM_HEADER):]
                expected=frame[len(PPM_HEADER):]
                wrong=preview_frame(idx,0,context())[len(PPM_HEADER):]
                diff=lambda a,b:sum(abs(x-y) for x,y in zip(a,b))
                self.assertLess(diff(expected,actual),diff(wrong,actual))
        self.assertEqual(self.clip.read_bytes(),before)
        self.assertEqual(list(self.state.iterdir()),[])
    def test_remove_middle_and_audio(self):
        with closing(make_index(self.clip,context())) as idx:
            output=cut_indexed(idx,self.out,4,14,context(),'remove')
            with closing(make_index(output,context())) as result:
                self.assertEqual(result.count,idx.count-10);self.assertEqual(len(result.audio),1)
                self.assertAlmostEqual(result.seconds(4),idx.seconds(4),delta=.003)
                self.assertAlmostEqual(result.duration,idx.duration-(idx.seconds(14)-idx.seconds(4)),delta=.004)
    def test_single_frame_and_end_exclusive(self):
        with closing(make_index(self.clip,context())) as idx:
            output=cut_indexed(idx,self.out,9,10,context())
            with closing(make_index(output,context())) as result:self.assertEqual(result.count,1)
            with self.assertRaises(ValueError):cut_indexed(idx,self.out,0,idx.count,context(),'remove')
    def test_remove_head_without_audio(self):
        silent=self.src/'silent.mp4'
        ffmpeg(['-i',self.clip,'-map','0:v:0','-c','copy',silent],context())
        with closing(make_index(silent,context())) as idx:
            output=cut_indexed(idx,self.out,0,7,context(),'remove')
            with closing(make_index(output,context())) as result:
                self.assertEqual(result.count,idx.count-7);self.assertEqual(result.audio,())
    def test_nonzero_timestamps_and_multiple_audio_tracks(self):
        src=self.src/'offset.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
            '-f','lavfi','-i','sine=frequency=880:sample_rate=44100','-t','3','-map','0:v','-map','1:a','-map','2:a',
            '-c:v','libx264','-g','5','-threads','1','-c:a','aac','-output_ts_offset','3',src],context())
        with closing(make_index(src,context())) as idx:
            self.assertGreater(idx.first,0);self.assertEqual(len(idx.audio),2)
            self.assertEqual(len(preview_frame(idx,45,context())),len(PPM_HEADER)+FRAME_BYTES)
            output=cut_indexed(idx,self.out,30,50,context(),'remove')
            with closing(make_index(output,context())) as result:
                self.assertEqual(result.count,55);self.assertEqual(len(result.audio),2)
                self.assertAlmostEqual(result.duration,2.2,delta=.004)
    def test_batch_and_report_original_survives(self):
        shutil.copyfile(self.clip,self.src/'second.mp4')
        (self.src/'bad.mp4').write_bytes(b'broken')
        summary=auto_trim(self.src,self.out,.25,.5,context(),self.state)
        self.assertIn('Tăiate: 2; erori: 1',summary)
        self.assertEqual(len(list(self.src.iterdir())),3);self.assertEqual(len(list(self.out.iterdir())),2)
        with next(self.state.glob('cut-batch-*.csv')).open(encoding='utf-8-sig',newline='') as f:
            self.assertEqual(sorted(r['stare'] for r in csv.DictReader(f)),['eroare','ok','ok'])
    def test_source_change_and_cancel_never_publish(self):
        with closing(make_index(self.clip,context())) as idx:
            ctx=context();ctx.cancel.set()
            with self.assertRaises(Cancelled):cut_indexed(idx,self.out,1,5,ctx)
            self.assertEqual(list(self.out.iterdir()),[])
            self.clip.write_bytes(b'changed')
            with self.assertRaises(MediaError):preview_frame(idx,1,context())
            with self.assertRaises(MediaError):cut_indexed(idx,self.out,1,5,context())
    def test_failed_verification_preserves_source_and_collision(self):
        self.out.mkdir();existing=self.out/'demo_Cut.mp4';existing.write_bytes(b'existing')
        before=self.clip.read_bytes()
        with closing(make_index(self.clip,context())) as idx:
            with patch('media_toolkit.video_cut._verify',side_effect=MediaError('failed')):
                with self.assertRaises(MediaError):cut_indexed(idx,self.out,2,6,context())
            self.assertEqual(list(self.out.iterdir()),[existing])
            result=cut_indexed(idx,self.out,2,6,context())
            self.assertNotEqual(result,existing);self.assertEqual(existing.read_bytes(),b'existing')
            self.assertEqual(self.clip.read_bytes(),before)
