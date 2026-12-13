import unittest
from tools.ai_cpu_experiment import run


class ExperimentBounds(unittest.TestCase):
    def test_invalid_steps(self):
        for value in (0,201):
            with self.assertRaises(ValueError):run(steps=value)

    def test_invalid_threads(self):
        for value in (0,5):
            with self.assertRaises(ValueError):run(threads=value)
