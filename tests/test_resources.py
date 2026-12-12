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



class AdaptiveResources(unittest.TestCase):
    def test_cpu_delta_and_bad_samples(self):
        from media_toolkit.resources import cpu_load
        self.assertAlmostEqual(cpu_load((10,100),(15,200)),.95)
        for previous,current in ((None,(1,1)),((1,1),(1,1)),((2,2),(1,3)),((0,0),(4,3))):
            self.assertIsNone(cpu_load(previous,current))

    def test_sustained_pressure_and_slow_recovery(self):
        from media_toolkit.resources import AdaptiveBudget
        budget=AdaptiveBudget(7,7)
        self.assertEqual(budget.update(.95,4096*MIB),7)
        self.assertEqual(budget.update(.95,4096*MIB),6)
        self.assertEqual(budget.update(.95,4096*MIB),6)
        self.assertEqual(budget.update(.50,4096*MIB),6)
        self.assertEqual(budget.update(.50,4096*MIB),6)
        self.assertEqual(budget.update(.50,4096*MIB),7)
        self.assertEqual(budget.update(.50,4096*MIB),7)

    def test_memory_pressure_immediate_and_no_unverified_recovery(self):
        from media_toolkit.resources import AdaptiveBudget
        budget=AdaptiveBudget(6,6)
        self.assertEqual(budget.update(None,1536*MIB),2)
        self.assertEqual(budget.update(None,512*MIB),1)
        for i in range(10):
            self.assertEqual(budget.update(None,4096*MIB),1)
            self.assertEqual(budget.update(.1,None),1)
        for i in range(3):budget.update(.1,4096*MIB)
        self.assertEqual(budget.threads,2)

    def test_context_samples_without_changing_analysis_depth(self):
        from media_toolkit.jobs import Context, Cancelled
        from threading import Event
        with patch('media_toolkit.jobs.os.name','nt'),patch('media_toolkit.jobs.os.cpu_count',return_value=8),patch('media_toolkit.jobs.cpu_times',side_effect=[(0,0),(1,100),(2,200)]),patch('media_toolkit.jobs.available_memory',return_value=4096*MIB),patch('media_toolkit.jobs.monotonic',side_effect=[0,1,3,6]):
            original=runtime_profile(PROFILES['Maxim'])
            ctx=Context(Event(),lambda *_:None,original,adaptive=True)
            ctx.check();self.assertEqual(ctx.profile.threads,7)
            ctx.check();self.assertEqual(ctx.profile.threads,7)
            ctx.check();self.assertEqual(ctx.profile.threads,6)
            self.assertEqual(ctx.profile.samples,original.samples)
            self.assertEqual(ctx.profile.scan_batch,original.scan_batch)
            ctx.cancel.set()
            with self.assertRaises(Cancelled):ctx.check()

    def test_economic_budget_never_increases(self):
        from media_toolkit.resources import AdaptiveBudget
        budget=AdaptiveBudget(1,1)
        for i in range(12):self.assertEqual(budget.update(.1,4096*MIB),1)
