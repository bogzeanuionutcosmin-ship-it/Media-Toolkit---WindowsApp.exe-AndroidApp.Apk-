from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg,MediaError
from media_toolkit.jobs import Cancelled,PROFILES
from media_toolkit.media_health import verified_video
from media_toolkit.video_enhance import EnhanceOptions,enhance_video,build_filters,capabilities
from test_core import context


class FilterListing(unittest.TestCase):
    def test_flag_width_and_signature_variants(self):
        for listing in (b" ... unsharp V->V Sharpen\n T.C scale V->V Scale",
                        b" .. unsharp V->V Sharpen\r\n T. scale V->V Scale",
                        b" unsharp V -> V Sharpen\n T . scale V->V Scale"):
            with patch('media_toolkit.video_enhance.run_tool',return_value=b"Filters:\n T = Timeline\n"+listing):
                self.assertEqual(capabilities(context()),{'unsharp','scale'})


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Enhance(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.clip=self.root/'source.mp4';self.out=self.root/'out'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
            '-t','2','-c:v','libx264','-threads','1','-c:a','aac',self.clip],context())
        self.original=self.clip.read_bytes()
    def tearDown(self):self.temp.cleanup()
    def test_combined_full(self):
        r=enhance_video(self.clip,self.out,EnhanceOptions(denoise=1,deblock=1,sharpen=1,
            brightness=.03,contrast=1.1,saturation=1.1,gamma=1.05,stabilize=True,height=192,fps=30),context())
        m=verified_video(r.output,context())
        self.assertEqual((m['display_h'],m['fps'],len(m['audio'])),(192,30,1))
        self.assertEqual(m['decoded_frames'],60);self.assertEqual(self.clip.read_bytes(),self.original)
    def test_comparative_preview(self):
        r=enhance_video(self.clip,self.out,EnhanceOptions(brightness=.15),context(),preview=True,start=.75)
        self.assertAlmostEqual(r.duration,1.25,delta=.15);self.assertGreater(r.estimate,0)
        self.assertTrue(r.before.startswith(b'P6\n300 180\n255\n'));self.assertEqual(len(r.before),len(r.after))
        self.assertNotEqual(r.before,r.after)
        from media_toolkit.files import identity
        self.assertEqual(r.comparison_identity,tuple(identity(r.comparison)))
        m=verified_video(r.comparison,context());self.assertEqual((m['width'],m['height']),(640,180))
        self.assertEqual(self.clip.read_bytes(),self.original)
    def test_preserve_vfr_frames_and_collision(self):
        vfr=self.root/'vfr.mp4'
        ffmpeg(['-i',self.clip,'-vf','select=not(mod(n\\,3))+not(mod(n\\,7))','-fps_mode','vfr',
            '-c:v','libx264','-threads','1','-c:a','copy',vfr],context())
        v=verified_video(vfr,context())
        a=enhance_video(vfr,self.out,EnhanceOptions(sharpen=1),context())
        b=enhance_video(vfr,self.out,EnhanceOptions(sharpen=1),context())
        self.assertNotEqual(a.output,b.output)
        self.assertEqual(verified_video(a.output,context())['decoded_frames'],v['decoded_frames'])
    def test_motion_and_profile_limit(self):
        o=EnhanceOptions(fps=30,motion=True)
        meta=verified_video(self.clip,context());ctx=context();ctx.profile=PROFILES['Economic']
        with self.assertRaises(ValueError):build_filters(o,meta,ctx)
        with self.assertRaises(ValueError):build_filters(replace(o,height=1080),meta,context())
        r=enhance_video(self.clip,self.out,o,context())
        self.assertAlmostEqual(verified_video(r.output,context())['fps'],30,delta=.15)
        self.assertEqual(self.clip.read_bytes(),self.original)
    def test_missing_filters_invalid_and_cancel(self):
        with patch('media_toolkit.video_enhance.capabilities',return_value=set()):
            with self.assertRaises(MediaError):enhance_video(self.clip,self.out,EnhanceOptions(sharpen=1),context())
        with self.assertRaises(ValueError):enhance_video(self.clip,self.out,EnhanceOptions(),context())
        ctx=context();ctx.cancel.set()
        with self.assertRaises(Cancelled):enhance_video(self.clip,self.out,EnhanceOptions(denoise=1),ctx)
        self.assertEqual(self.clip.read_bytes(),self.original)
        self.assertFalse(self.out.exists() and list(self.out.iterdir()))
