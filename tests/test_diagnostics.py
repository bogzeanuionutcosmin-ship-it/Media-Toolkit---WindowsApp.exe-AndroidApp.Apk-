import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit.diagnostics import run_diagnostics,_encoder_names,_cpu_features,scalar_smoke
from media_toolkit.engine import MediaError
from media_toolkit.jobs import Cancelled
from test_core import context


class Diagnostics(unittest.TestCase):
    def test_cpu_feature_report_is_explicit_about_scope(self):
        result=_cpu_features()
        self.assertIn('reported',result)
        self.assertIn('not a CPU emulation',result['scope'])
        self.assertTrue(all(v is None or type(v) is bool for v in result['reported'].values()))

    def test_scalar_failure_is_reported_without_claiming_emulation(self):
        with TemporaryDirectory() as tmp:
            with patch('media_toolkit.diagnostics.ffmpeg',side_effect=MediaError('fixture failure')):
                result=scalar_smoke(Path(tmp),context())
            self.assertEqual(result['status'],'failed')
            self.assertFalse(result['legacy_cpu_emulated'])
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_scalar_cancellation_propagates(self):
        with TemporaryDirectory() as tmp:
            ctx=context();ctx.cancel.set()
            with patch('media_toolkit.diagnostics.ffmpeg') as decode:
                with self.assertRaises(Cancelled):scalar_smoke(Path(tmp),ctx)
                decode.assert_not_called()

    def test_listing_variations_and_hyphenated_names(self):
        listing=b" V..... libvpx-vp9 VP9\r\n A.... aac AAC\n V = video\n V.... libx264 H264\n"
        self.assertEqual(_encoder_names(listing),{'libvpx-vp9','aac','libx264'})
    def test_missing_tools_write_blocked_report_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);personal=root/'original.mp4';personal.write_bytes(b'original')
            output=root/'diagnostic.json'
            with patch('media_toolkit.diagnostics.find_tool',side_effect=MediaError('missing')):
                report=run_diagnostics(output,context())
            self.assertFalse(report['ready']);self.assertEqual(report['smoke']['status'],'blocked')
            self.assertTrue(all(not r['available'] for r in report['tools'].values()))
            self.assertEqual(json.loads(output.read_text(encoding='utf-8')),report)
            before=output.read_bytes()
            with self.assertRaises(FileExistsError):run_diagnostics(output,context())
            self.assertEqual(output.read_bytes(),before);self.assertEqual(personal.read_bytes(),b'original')
    def test_cancel_before_report(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ctx=context();ctx.cancel.set()
            with self.assertRaises(Cancelled):run_diagnostics(root/'diagnostic.json',ctx)
            self.assertEqual(list(root.iterdir()),[])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class RealDiagnostics(unittest.TestCase):
    def test_actual_synthetic_smoke_and_optional_player(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);report=run_diagnostics(root/'diagnostic.json',context())
            self.assertTrue(report['ready']);self.assertEqual(report['smoke']['status'],'pass')
            self.assertEqual((report['smoke']['frames'],report['smoke']['audio_tracks']),(50,1))
            self.assertEqual(report['scalar_smoke']['status'],'pass',report['scalar_smoke'])
            self.assertEqual(report['scalar_smoke']['frames'],20)
            self.assertFalse(report['scalar_smoke']['legacy_cpu_emulated'])
            self.assertIn('libx264',report['capabilities']['configured_encoders_present'])
            self.assertTrue(report['tools']['ffmpeg']['available'])
            self.assertFalse(list(root.glob('.mt-doctor-*')))
    def test_cli_module_report_with_spaces_and_unicode(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'raport test ă.json'
            proc=subprocess.run([sys.executable,'-m','media_toolkit','--doctor',str(path),'Economic'],
                cwd=Path(__file__).resolve().parents[1],capture_output=True,timeout=120)
            self.assertEqual(proc.returncode,0,proc.stderr.decode('utf-8','replace'))
            report=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(report['profile'],'Economic');self.assertEqual(report['threads'],1)
            self.assertFalse(report['system']['frozen']);self.assertTrue(report['ready'])
            # Unknown or malformed flags must not open the graphical UI.
            proc=subprocess.run([sys.executable,'-m','media_toolkit','--doctor'],capture_output=True,timeout=10)
            self.assertEqual(proc.returncode,2)
