from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg
from media_toolkit.files import Journal
from media_toolkit.media_health import diagnose,verified_video
from media_toolkit.video_repair import repair_one
from media_toolkit.thumbnail import fix_one,Thumbnail,probe_thumbnail
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Health(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir();self.clip=self.src/'demo.mp4'
        self.out=self.root/'out';self.state=self.root/'state'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
            '-t','2','-c:v','libx264','-threads','1','-c:a','aac',self.clip],context())
    def tearDown(self):self.temp.cleanup()
    def test_healthy_not_changed(self):
        result=repair_one(self.clip,self.out,self.state,context())
        self.assertEqual(result.status,'healthy');self.assertTrue(self.clip.exists());self.assertIsNone(result.output)
    def test_unknown_not_quarantined(self):
        bad=self.src/'unknown.mp4';bad.write_bytes(b'unknown data')
        r=repair_one(bad,self.out,self.state,context(),recover_frames=False)
        self.assertEqual(r.status,'uncertain');self.assertTrue(bad.exists());self.assertFalse((self.src/'Corupte').exists())
    def test_empty_and_missing_moov_quarantine_undo(self):
        data=self.clip.read_bytes()
        # This fixture is non-faststart, remove its final real moov box.
        pos=data.rfind(b'moov');self.assertGreater(pos,4)
        broken=self.src/'no-moov.mp4';broken.write_bytes(data[:pos-4]);before=broken.read_bytes()
        self.assertEqual(diagnose(broken,context()).status,'corrupt')
        r=repair_one(broken,self.out,self.state,context(),recover_frames=False)
        self.assertEqual(r.status,'unrecoverable-by-methods');self.assertEqual(r.original.read_bytes(),before)
        empty=self.src/'empty.mp4';empty.touch()
        q=repair_one(empty,self.out,self.state,context())
        self.assertEqual(q.status,'unrecoverable-by-methods');self.assertEqual(q.original.parent.name,'Corupte')
        with Journal(self.state/'journal.sqlite3') as journal:journal.undo(context());journal.undo(context())
        self.assertEqual(broken.read_bytes(),before);self.assertTrue(empty.exists())
    def test_optional_reference_adapter_isolates_both_inputs(self):
        broken=self.src/'broken.mp4';data=self.clip.read_bytes();pos=data.rfind(b'moov');broken.write_bytes(data[:pos-4])
        before=broken.read_bytes();reference=self.clip.read_bytes();seen=[]
        def fake_tool(name,args,ctx,**kwargs):
            self.assertEqual(name,'untrunc');a,b=map(Path,args)
            self.assertNotEqual(a,self.clip);self.assertNotEqual(b,broken)
            self.assertEqual(a.read_bytes(),reference);self.assertEqual(b.read_bytes(),before)
            # Fake tool ONLY exercises the adapter; real recovery not claimed.
            shutil.copyfile(a,b.with_name(b.name+'_fixed.mp4'));seen.append(True);return b''
        with patch('media_toolkit.video_repair.find_tool',return_value='untrunc'),patch('media_toolkit.video_repair.run_tool',side_effect=fake_tool):
            r=repair_one(broken,self.out,self.state,context(),reference=self.clip,recover_frames=False)
        self.assertEqual(seen,[True]);self.assertEqual(r.status,'partial-verified');self.assertEqual(r.original.read_bytes(),before)
        self.assertEqual(self.clip.read_bytes(),reference)
    def test_damaged_ts_partial_result_verified(self):
        good=self.root/'good.ts';bad=self.src/'damaged.ts'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','5','-c:v','libx264','-g','20','-threads','1',good],context())
        data=bytearray(good.read_bytes());n=len(data);data[n//3:n//3+4096]=b'\0'*4096;bad.write_bytes(data[:-2500]);before=bad.read_bytes()
        r=repair_one(bad,self.out,self.state,context())
        self.assertEqual(r.status,'partial-verified');self.assertIsNotNone(r.output)
        self.assertGreater(verified_video(r.output,context())['decoded_frames'],0)
        self.assertEqual(r.original.read_bytes(),before)
    def test_replaced_output_during_shell_check_holds_original(self):
        before=self.clip.read_bytes()
        def shell(path,ctx):
            if path==self.clip:return Thumbnail('not-returned','missing')
            if path.parent.name=='Fixate':path.write_bytes(b'changed')
            return Thumbnail('available','bitmap')
        with patch('media_toolkit.thumbnail.probe_thumbnail',side_effect=shell):
            result=fix_one(self.clip,self.out,self.state,context())
        self.assertEqual(result.status,'candidate-only')
        self.assertEqual(self.clip.read_bytes(),before)
        self.assertEqual(result.output.read_bytes(),b'changed')

    def test_shell_child_cannot_replace_existing_file(self):
        from media_toolkit.thumbnail import child_probe
        before=self.clip.read_bytes()
        with patch('media_toolkit.thumbnail.native_thumbnail',return_value=Thumbnail('available','bitmap')),self.assertRaises(FileExistsError):
            child_probe(self.clip,self.clip)
        self.assertEqual(self.clip.read_bytes(),before)

    def test_thumbnail_already_visible_or_shell_unavailable(self):
        for status in ('available','unavailable'):
            with patch('media_toolkit.thumbnail.probe_thumbnail',return_value=Thumbnail(status,status)):
                r=fix_one(self.clip,self.out,self.state,context())
            self.assertIsNone(r.output);self.assertTrue(self.clip.exists())
    def test_thumbnail_confirmed_remux_then_original_undo(self):
        before=self.clip.read_bytes();missing=Thumbnail('not-returned','missing');ok=Thumbnail('available','bitmap')
        with patch('media_toolkit.thumbnail.probe_thumbnail',side_effect=[missing,ok,ok]):
            r=fix_one(self.clip,self.out,self.state,context())
        self.assertEqual(r.status,'fixed-remux');self.assertEqual(r.original.parent.name,'Originale')
        self.assertEqual(r.original.read_bytes(),before);self.assertEqual(r.output.parent.name,'Fixate');self.assertFalse(self.clip.exists())
        with Journal(self.state/'journal.sqlite3') as journal:journal.undo(context())
        self.assertEqual(self.clip.read_bytes(),before);self.assertTrue(r.output.exists())
    def test_thumbnail_final_failure_does_not_move_original(self):
        missing=Thumbnail('not-returned','missing');ok=Thumbnail('available','bitmap')
        with patch('media_toolkit.thumbnail.probe_thumbnail',side_effect=[missing,ok,missing]):
            r=fix_one(self.clip,self.out,self.state,context())
        self.assertEqual(r.status,'candidate-only');self.assertTrue(self.clip.exists());self.assertTrue(r.output.exists())
    def test_thumbnail_recode_only_with_permission(self):
        missing=Thumbnail('not-returned','missing');ok=Thumbnail('available','bitmap')
        with patch('media_toolkit.thumbnail.probe_thumbnail',return_value=missing):
            r=fix_one(self.clip,self.out,self.state,context())
        self.assertEqual(r.status,'unfixed');self.assertTrue(self.clip.exists())
        with patch('media_toolkit.thumbnail.probe_thumbnail',side_effect=[missing,missing,ok,ok]):
            r=fix_one(self.clip,self.out,self.state,context(),allow_recode=True)
        self.assertEqual(r.status,'fixed-recode');self.assertTrue(r.original.is_file())
    @unittest.skipUnless(os.name=='nt','Windows Shell only')
    def test_native_shell_probe(self):
        image=self.root/'sample.png'
        ffmpeg(['-i',self.clip,'-frames:v','1',image],context())
        result=probe_thumbnail(image,context(),20)
        self.assertIn(result.status,('available','not-returned'))

    def test_mkv_preserves_source(self):
        before=self.clip.read_bytes()
        missing=Thumbnail('not-returned','HRESULT 8004b200')
        ok=Thumbnail('available','bitmap')
        with patch('media_toolkit.thumbnail.probe_thumbnail',side_effect=[missing,ok,ok]):
            result=fix_one(self.clip,self.out,self.state,context(),allow_mkv=True)
        self.assertEqual(result.status,'fixed-mkv')
        self.assertEqual(result.output.suffix,'.mkv')
        self.assertEqual(self.clip.read_bytes(),before)

    def test_rejected_shell_skips_second_decode(self):
        missing=Thumbnail('not-returned','HRESULT 8004b200')
        with patch('media_toolkit.thumbnail.probe_thumbnail',return_value=missing),patch('media_toolkit.thumbnail.verified_video') as verify:
            result=fix_one(self.clip,self.out,self.state,context(),allow_mkv=True)
        verify.assert_not_called()
        self.assertEqual(result.status,'unfixed')
        self.assertTrue(self.clip.exists())
