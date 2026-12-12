import unittest
from unittest.mock import patch

from media_toolkit.resources import thread_budget, MIB, background_worker
from media_toolkit.jobs import PROFILES, runtime_profile


class ResourcePolicy(unittest.TestCase):
    def test_reference_eight_logical_cpus(self):
        self.assertEqual(thread_budget('Economic',8,4096*MIB),1)
        self.assertEqual(thread_budget('Echilibrat',8,4096*MIB),6)
        self.assertEqual(thread_budget('Maxim',8,4096*MIB),7)

    def test_headroom_and_large_cpu_bounds(self):
        for name in PROFILES:
            self.assertEqual(thread_budget(name,1,None),1)
            for cpus in (2,4,8,32,128):
                self.assertLess(thread_budget(name,cpus,None),cpus)
        self.assertEqual(thread_budget('Maxim',128,None),16)
        with self.assertRaises(ValueError):
            thread_budget('invalid',8,None)

    def test_low_memory_reduces_threads(self):
        self.assertEqual(thread_budget('Maxim',8,512*MIB),1)
        self.assertEqual(thread_budget('Maxim',8,1536*MIB),2)
        self.assertEqual(thread_budget('Maxim',8,None),7)

    def test_runtime_keeps_analysis_and_profile_parameters(self):
        original=PROFILES['Echilibrat']
        with patch('media_toolkit.jobs.os.cpu_count',return_value=8),patch('media_toolkit.jobs.available_memory',return_value=4096*MIB):
            selected=runtime_profile(original)
        self.assertEqual(selected.threads,6)
        self.assertEqual((selected.name,selected.samples,selected.scan_batch),(original.name,original.samples,original.scan_batch))
        self.assertEqual(original.threads,2)

    def test_non_windows_background_is_noop(self):
        with patch('media_toolkit.resources.os.name','posix'):
            with background_worker() as enabled:
                self.assertFalse(enabled)
