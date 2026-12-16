import csv
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from media_toolkit.converter import (Options, inspect, build_args, convert, convert_one,
    convert_item, PartialConversion, validate_options, FORMATS)
from media_toolkit.engine import ffmpeg, MediaError
from media_toolkit.files import Journal
from media_toolkit.jobs import Cancelled
from test_core import context


class Settings(unittest.TestCase):
    def info(self):
        return {'video':{'index':0,'codec_name':'h264'},'audio':[{'index':1,'codec_name':'aac'}],
            'duration':10.,'display_w':1920,'display_h':1080}
    def test_auto_copy_compatible_and_no_upscale(self):
        args,_,copies,height,_=build_args(self.info(),'mkv',context(),Options(height=2160))
        self.assertEqual(copies,(True,True));self.assertEqual(height,1080);self.assertNotIn('-vf',args)
    def test_target_bitrate_and_explicit_incompatible_copy(self):
        args,_,copies,_,_=build_args(self.info(),'mp4',context(),Options(target_mb=5.))
        self.assertEqual(copies,(False,False));self.assertIn('-b:v',args);self.assertNotIn('-crf',args)
        with self.assertRaises(ValueError):build_args(self.info(),'webm',context(),Options(video='Copy'))
        with self.assertRaises(ValueError):build_args(self.info(),'mp4',context(),Options(video='Copy',height=720))
        with self.assertRaises(ValueError):build_args(self.info(),'mp4',context(),Options(target_mb=.0001))
        with self.assertRaises(ValueError):validate_options('mp4',Options(fps=float('nan')))
        with self.assertRaises(ValueError):validate_options('mkv',Options(video='ffv1',target_mb=5.))
        with self.assertRaises(ValueError):validate_options('mp4',Options(target_mb=1e300))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Converter(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir();self.out=self.root/'out';self.state=self.root/'state'
        self.clip=self.src/'demo.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                '-t','2','-c:v','libx264','-threads','1','-c:a','aac',self.clip],context())
    def tearDown(self):self.temp.cleanup()
    def test_all_nine_default_containers(self):
        for ext in FORMATS:
            with self.subTest(ext=ext):
                clip=self.src/(ext+'.mp4');shutil.copyfile(self.clip,clip)
                result=convert_item(clip,self.out,ext,context(),self.state,Options())
                self.assertEqual(result.status,'converted')
                self.assertEqual(result.output.suffix,'.'+ext)
                self.assertTrue(result.original.is_file())
                self.assertFalse(clip.exists())
    def test_subtitles_strict_copy_or_hold_and_default_report(self):
        subtitle=self.root/'words.srt'
        subtitle.write_text('1\n00:00:00,100 --> 00:00:01,000\nTest\n',encoding='utf-8')
        clip=self.src/'text.mkv'
        ffmpeg(['-i',self.clip,'-i',subtitle,'-map','0','-map','1','-c','copy',clip],context())
        before=clip.read_bytes()
        strict=Options(copy_subtitles=True)
        with self.assertRaisesRegex(ValueError,'Subtitrare'):
            convert_item(clip,self.out,'mp4',context(),self.state,strict)
        self.assertEqual(clip.read_bytes(),before)
        copied=convert_item(clip,self.out,'mkv',context(),self.state,strict)
        self.assertEqual(inspect(copied.output,context())['subtitles'][0]['codec_name'],'subrip')
        self.assertNotIn('omise',copied.detail)
        with Journal(self.state/'journal.sqlite3') as journal:journal.undo(context())
        omitted=convert_item(clip,self.out,'mp4',context(),self.state,Options())
        self.assertIn('subtitle',omitted.detail)
        self.assertEqual(omitted.original.read_bytes(),before)

    def test_remux_then_original_move_and_undo(self):
        original=self.clip.read_bytes()
        result=convert_item(self.clip,self.out,'mkv',context(),self.state,Options())
        self.assertEqual(result.status,'converted');self.assertEqual(result.mode,'video copy; audio copy')
        self.assertFalse(self.clip.exists());self.assertEqual(result.original.read_bytes(),original)
        info=inspect(result.output,context());self.assertEqual(info['video']['codec_name'],'h264');self.assertEqual(info['audio'][0]['codec_name'],'aac')
        with Journal(self.state/'journal.sqlite3') as journal:journal.undo(context())
        self.assertEqual(self.clip.read_bytes(),original);self.assertTrue(result.output.exists())
    def test_manual_codec_resize_fps_no_audio(self):
        p=convert_one(self.clip,self.out,'mp4',context(),self.state,
                      options=Options(height=48,fps=10.,video='mpeg4',audio='Fără audio',quality='Compactă'))
        info=inspect(p,context());self.assertEqual(info['height'],48);self.assertEqual(info['fps'],10.);self.assertEqual(info['video']['codec_name'],'mpeg4')
        self.assertEqual(info['audio'],[])
    def test_failed_output_verification_preserves_source_and_no_publication(self):
        original=self.clip.read_bytes()
        with patch('media_toolkit.converter.verify_output',side_effect=MediaError('decode failed')):
            with self.assertRaises(MediaError):convert_one(self.clip,self.out,'mp4',context(),self.state)
        self.assertEqual(self.clip.read_bytes(),original);self.assertEqual(list(self.out.iterdir()),[])
    def test_cancel_before_output_verification_keeps_source(self):
        original=self.clip.read_bytes();ctx=context()
        def progress(done,total,message):
            if message.startswith('Verificare integrală'):ctx.cancel.set()
        ctx._publish=progress
        with self.assertRaises(Cancelled):
            convert_one(self.clip,self.out,'mkv',ctx,self.state)
        self.assertEqual(self.clip.read_bytes(),original);self.assertEqual(list(self.out.iterdir()),[])
    def test_explicit_copy_mismatch_keeps_source(self):
        with self.assertRaises(ValueError):convert_one(self.clip,self.out,'webm',context(),self.state,options=Options(video='Copy'))
        self.assertTrue(self.clip.exists());self.assertEqual(list(self.out.iterdir()),[])
    def test_batch_report_empty_corruption_and_unsupported(self):
        (self.src/'empty.mp4').touch();bad=self.src/'bad.mp4';bad.write_bytes(b'unknown data')
        result=convert(self.src,self.out,'mkv',context(),self.state)
        self.assertIn('Convertite: 1',result);self.assertIn('goale: 1',result);self.assertIn('erori: 1',result)
        self.assertTrue((self.src/'Corupte'/'empty.mp4').exists());self.assertTrue(bad.exists())
        with next(self.state.glob('conversion-*.csv')).open(encoding='utf-8-sig',newline='') as f:
            rows=list(csv.DictReader(f));self.assertEqual({r['stare'] for r in rows},{'converted','corrupt-empty','failed'})
    def test_verified_output_preserved_if_original_move_fails(self):
        original=self.clip.read_bytes()
        with patch('media_toolkit.converter.Journal.move',side_effect=PermissionError('locked')):
            with self.assertRaises(PartialConversion) as error:convert_one(self.clip,self.out,'mkv',context(),self.state)
        self.assertEqual(self.clip.read_bytes(),original);self.assertTrue(error.exception.result.output.exists())
    def test_output_collision_preserved(self):
        self.out.mkdir();reserved=self.out/'demo_Converted.mkv';reserved.write_bytes(b'keep')
        p=convert_one(self.clip,self.out,'mkv',context(),self.state)
        self.assertNotEqual(p,reserved);self.assertEqual(reserved.read_bytes(),b'keep')
    def test_target_size_real_encode(self):
        result=convert_item(self.clip,self.out,'mp4',context(),self.state,Options(target_mb=.15))
        self.assertEqual(result.status,'converted');self.assertIn('țintă aproximativă',result.detail)
        self.assertGreater(result.size,0);self.assertIn('libx264',result.mode)
