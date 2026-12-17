"""Optional integration test for an installed/pinned Untrunc CLI."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys
import unittest

from media_toolkit.engine import ffmpeg, find_tool
from media_toolkit.video_repair import reference_repair, repair_one


def _available(name):
    try:
        find_tool(name)
        return True
    except Exception:
        return False


@unittest.skipUnless(os.name=='nt' and _available('untrunc') and _available('ffmpeg') and _available('ffprobe'),
                     'Requires native Windows, FFmpeg and the optional Untrunc CLI')
class RealUntruncIntegration(unittest.TestCase):
    def test_synthetic_missing_moov_repair_keeps_both_inputs(self):
        sys.path.insert(0,str(Path(__file__).parent))
        try:
            from test_core import context
            with TemporaryDirectory(prefix='mt-untrunc-integration-') as tmp:
                root=Path(tmp);reference=root/'healthy.mp4';damaged=root/'truncated.mp4'
                ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=10','-t','2',
                        '-c:v','libx264','-preset','ultrafast','-crf','20','-threads','1',reference],context())
                original=reference.read_bytes();marker=original.rfind(b'moov')
                self.assertGreater(marker,4)
                damaged.write_bytes(original[:marker-4])
                damaged_before=damaged.read_bytes()
                attempt=root/'isolated-attempt';attempt.mkdir()
                output,meta=reference_repair(damaged,reference,attempt,context(),lambda:None,None)
                self.assertTrue(output.is_file())
                self.assertGreater(output.stat().st_size,0)
                self.assertGreater(meta['decoded_frames'],0)
                self.assertEqual(damaged.read_bytes(),damaged_before)
                self.assertEqual(reference.read_bytes(),original)
        finally:
            sys.path.remove(str(Path(__file__).parent))

    def test_video_repair_uses_untrunc_and_quarantines_original_recoverably(self):
        sys.path.insert(0,str(Path(__file__).parent))
        try:
            from test_core import context
            with TemporaryDirectory(prefix='mt-untrunc-video-repair-') as tmp:
                root=Path(tmp);source_root=root/'source';source_root.mkdir()
                model_root=root/'models';model_root.mkdir()
                reference=model_root/'healthy.mp4';damaged=source_root/'truncated.mp4'
                ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=10','-t','2',
                        '-c:v','libx264','-preset','ultrafast','-crf','20','-threads','1',reference],context())
                reference_bytes=reference.read_bytes();marker=reference_bytes.rfind(b'moov')
                self.assertGreater(marker,4)
                damaged.write_bytes(reference_bytes[:marker-4])
                damaged_bytes=damaged.read_bytes()
                result=repair_one(damaged,root/'recovered',root/'state',context(),recover_frames=False,
                                  reference=model_root,root=source_root)
                self.assertEqual(result.status,'partial-verified')
                self.assertIsNotNone(result.output)
                self.assertTrue(result.output.is_file())
                self.assertIn('Untrunc · încercarea 1',result.detail)
                self.assertTrue(result.original.is_file())
                self.assertEqual(result.original.parent.name,'Corupte')
                self.assertFalse(damaged.exists())
                self.assertEqual(result.original.read_bytes(),damaged_bytes)
                self.assertEqual(reference.read_bytes(),reference_bytes)
        finally:
            sys.path.remove(str(Path(__file__).parent))


if __name__ == '__main__':
    unittest.main()
