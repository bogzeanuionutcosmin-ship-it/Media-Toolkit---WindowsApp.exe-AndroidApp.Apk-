import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit.acceptance import run_acceptance
from media_toolkit.jobs import Cancelled
from media_toolkit.engine import MediaError
from test_core import context


class AcceptanceSafety(unittest.TestCase):
    def test_existing_report_and_cancel_are_non_mutating(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);output=root/'report.json';output.write_bytes(b'old')
            with self.assertRaises(FileExistsError):run_acceptance(output,context())
            self.assertEqual(output.read_bytes(),b'old')
            ctx=context();ctx.cancel.set()
            with self.assertRaises(Cancelled):run_acceptance(root/'new.json',ctx)
            self.assertEqual(list(root.iterdir()),[output])

    def test_missing_engine_reports_failed_fixture(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);output=root/'report.json'
            with patch('media_toolkit.acceptance.ffmpeg',side_effect=MediaError('missing')):
                result=run_acceptance(output,context())
            self.assertFalse(result['ready'])
            self.assertEqual(result['checks'][0]['status'],'failed')
            self.assertEqual(json.loads(output.read_text(encoding='utf-8')),result)
            self.assertEqual(list(root.iterdir()),[output])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class RealAcceptance(unittest.TestCase):
    def test_isolated_media_runtime(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);sentinel=root/'personal.mp4';sentinel.write_bytes(b'untouched')
            report=run_acceptance(root/'report.json',context())
            self.assertTrue(report['ready'],report['checks'])
            self.assertEqual(len(report['checks']),11)
            self.assertEqual(sentinel.read_bytes(),b'untouched')
            self.assertEqual({p.name for p in root.iterdir()},{'personal.mp4','report.json'})
