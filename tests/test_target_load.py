import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit import target_load as load
from media_toolkit.jobs import Cancelled
from media_toolkit.engine import MediaError
from test_core import context


class TargetLoad(unittest.TestCase):
    def test_constant_memory_resource_aggregation(self):
        with patch.object(load,'monotonic',side_effect=[0.,.1,.5,1.]), \
             patch.object(load,'cpu_times',side_effect=[(0,0),(20,100),(30,200)]), \
             patch.object(load,'available_memory',side_effect=[1000,900,950]):
            s=load.ResourceSamples();s.sample();s.sample();s.sample()
        result=s.report()
        self.assertEqual(result['aggregate_cpu_samples'],2)
        self.assertEqual(result['aggregate_cpu_mean_pct'],85.)
        self.assertEqual(result['aggregate_cpu_peak_pct'],90.)
        self.assertEqual(result['min_available_physical_bytes'],900)

    def test_failure_report_preserves_existing_files(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);original=root/'original.mp4';original.write_bytes(b'original')
            output=root/'test.json'
            with patch.object(load,'ffmpeg',side_effect=MediaError('fixture failure')):
                report=load.run_target_load(output,context(),duration=1)
            self.assertFalse(report['ready']);self.assertEqual(report['status'],'failed')
            self.assertFalse(report['foreground_playback_measured'])
            self.assertEqual(json.loads(output.read_text(encoding='utf-8')),report)
            self.assertEqual(original.read_bytes(),b'original')
            self.assertEqual(set(root.iterdir()),{original,output})
            with self.assertRaises(FileExistsError):load.run_target_load(output,context(),duration=1)

    def test_cancel_and_invalid_duration_do_not_start_tools(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ctx=context()
            with patch.object(load,'ffmpeg') as tool:
                for duration in (0,61,1.5,True):
                    with self.assertRaises(ValueError):load.run_target_load(root/'test.json',ctx,duration=duration)
                ctx.cancel.set()
                with self.assertRaises(Cancelled):load.run_target_load(root/'test.json',ctx)
                tool.assert_not_called()
            self.assertEqual(list(root.iterdir()),[])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
    def test_real_full_hd_fixture(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);report=load.run_target_load(root/'test.json',context(),duration=1)
            self.assertTrue(report['ready'],report)
            self.assertEqual(report['decoded_frames'],30)
            self.assertGreater(report['encode_seconds'],0)
            self.assertFalse(report['foreground_playback_measured'])
            self.assertEqual([p.name for p in root.iterdir()],['test.json'])
