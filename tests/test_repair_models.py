from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg, MediaError
from media_toolkit.jobs import Cancelled
from media_toolkit.repair_models import Models
from media_toolkit.video_repair import repair_one
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg missing')
class ModelSearch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.models = self.root/'modele'
        self.models.mkdir()
        self.clip = self.models/'a.mp4'
        self.bad = self.root/'broken.mp4'
        self.state = self.root/'state'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=10','-t','1',
                '-c:v','libx264','-threads','1',self.clip],context())
        data = self.clip.read_bytes()
        self.bad.write_bytes(data[:data.rindex(b'moov')-4])

    def test_folder_retries_only_after_classic_and_isolates_outputs(self):
        sub = self.models/'cameră'
        sub.mkdir()
        shutil.copyfile(self.clip,sub/'b.mp4')
        (sub/'empty.mov').touch()
        (sub/'broken.mp4').write_bytes(b'unknown')
        attempts = []
        def tool(name,args,ctx,**kwargs):
            a,b = map(Path,args)
            attempts.append(b.parent)
            self.assertEqual(name,'untrunc')
            shutil.copyfile(a,b.with_name('damaged_fixed.mp4'))
            if len(attempts)==1:
                raise MediaError('model incompatibil')
            return b''
        with patch('media_toolkit.video_repair.find_tool',return_value='untrunc'), \
             patch('media_toolkit.video_repair.run_tool',side_effect=tool):
            result = repair_one(self.bad,self.root/'out',self.state,context(),
                                reference=self.models,recover_frames=False)
        self.assertEqual(len(set(attempts)),2)
        self.assertIn('b.mp4',result.detail)
        self.assertEqual(result.output.read_bytes(),self.clip.read_bytes())
        self.assertFalse(any(p.exists() for p in attempts))
        self.assertFalse(list(self.state.glob('catalog-*')))

    def test_reuse_index_and_filter_mismatched_metadata(self):
        with Models(self.models,self.state) as models:
            meta = dict(video=dict(codec_name='h264'),width=256,height=96,audio=[])
            self.assertEqual(list(models.candidates(self.bad,meta,context())),[])
            with patch('media_toolkit.repair_models.inspect',side_effect=AssertionError):
                self.assertEqual(next(models.candidates(self.bad,None,context()))[0],self.clip)

    def test_cancel_during_search_cleans_index(self):
        ctx = context()
        ctx.cancel.set()
        with Models(self.models,self.state) as models, self.assertRaises(Cancelled):
            list(models.candidates(self.bad,None,ctx))
        self.assertFalse(list(self.state.glob('catalog-*')))
        self.assertTrue(self.bad.exists())
