from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.batch_sampling import batch_frames,eligible,RGB_BYTES
from media_toolkit.duplicate_plan import sample_times
from media_toolkit.engine import MediaError
from media_toolkit.jobs import Cancelled
from tools.compare_batch_collection import compare_clip,run
from test_core import context


def meta(**changes):
    return dict({'duration':4.,'width':128,'height':96,'fps':12.,
                 'codec':'h264','format':'mov,mp4,m4a,3gp,3g2,mj2'},**changes)


class BatchCollection(unittest.TestCase):
    def test_bounds_and_same_anchors(self):
        times=sample_times('video',4.,'Rapid')
        self.assertTrue(eligible(meta(),times))
        self.assertEqual(times,sorted(set(times)))
        for m,t in ((meta(duration=9),times),(meta(width=1920),times),
                    (meta(fps=120),times),(meta(codec='hevc'),times),
                    (meta(),[0.,0.]),(meta(),[0.,4.]),(meta(),[0.,float('nan')]),
                    (meta(),list(range(9)))):
            with patch('media_toolkit.batch_sampling.ffmpeg') as decode:
                with self.assertRaises(ValueError):batch_frames('fixture.mp4',m,t,context())
                decode.assert_not_called()

    def test_incomplete_or_extra_output_rejects_all(self):
        for size in (RGB_BYTES,2*RGB_BYTES-1,2*RGB_BYTES+1):
            with patch('media_toolkit.batch_sampling.ffmpeg',return_value=b'x'*size):
                with self.assertRaisesRegex(MediaError,'incomplet'):
                    batch_frames('fixture.mp4',meta(),[0.,1.],context())

    def test_cancellation_prevents_decode(self):
        ctx=context();ctx.cancel.set()
        with patch('media_toolkit.batch_sampling.ffmpeg') as decode:
            with self.assertRaises(Cancelled):batch_frames('fixture.mp4',meta(),[0.,1.],ctx)
            decode.assert_not_called()

    def test_raw_mismatch_detected_even_if_no_signature(self):
        times=sample_times('video',4.,'Rapid');raw=b'\x00'*RGB_BYTES
        candidate=[raw]*len(times);candidate[-1]=b'\x01'*RGB_BYTES
        with patch('media_toolkit.duplicate_plan.ffmpeg',return_value=raw), \
             patch('tools.compare_batch_collection.batch_frames',return_value=candidate):
            result=compare_clip(Path('fixture.mp4'),meta(),'Rapid',context())
        self.assertEqual(result['status'],'different')
        self.assertEqual(result['identical_frames'],len(times)-1)
        self.assertEqual(result['mismatch_anchors'],[times[-1]])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
    def test_small_paired_collection(self):
        result=run(2,'Rapid','Economic')
        self.assertEqual(result['files'],4)
        self.assertEqual(result['unique_byte_streams'],3)
        self.assertTrue(result['originals_unchanged'])
        self.assertTrue(result['all_eligible_equivalent'])
        self.assertEqual(result['identical_frames'],result['tested_anchors'])
        self.assertEqual(result['batch_calls'],3)
        self.assertGreater(result['independent_calls'],result['batch_calls'])
