import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from tools.ai_superres_benchmark import checked_model, psnr


class CandidateSafety(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.path=Path(self.temp.name)/'candidate.pb'
        self.raw=b'development fixture, not a graph'
        self.path.write_bytes(self.raw)
        self.sha=hashlib.sha256(self.raw).hexdigest()
    def tearDown(self):
        self.temp.cleanup()
    def test_hash_pinned_bytes(self):
        self.assertEqual(checked_model(self.path,self.sha),self.raw)
        self.path.write_bytes(b'changed')
        with self.assertRaises(ValueError):checked_model(self.path,self.sha)
    def test_invalid_hash_and_format(self):
        with self.assertRaises(ValueError):checked_model(self.path,'')
        other=self.path.with_suffix('.pkl');other.write_bytes(self.raw)
        with self.assertRaises(ValueError):checked_model(other,self.sha)
    def test_bounded_and_empty(self):
        with patch('tools.ai_superres_benchmark.MAX_MODEL_BYTES',4):
            with self.assertRaises(ValueError):checked_model(self.path,self.sha)
        self.path.write_bytes(b'')
        with self.assertRaises(ValueError):checked_model(self.path,self.sha)
    def test_redirected_candidate(self):
        other=self.path.with_name('target.pb');self.path.rename(other)
        try:self.path.symlink_to(other)
        except OSError:self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError):checked_model(self.path,self.sha)
    def test_psnr_identity_known_error_and_invalid(self):
        self.assertIsNone(psnr(b'\x01',b'\x01'))
        self.assertEqual(psnr(b'\x00',b'\xff'),0)
        self.assertAlmostEqual(psnr(b'\x00',b'\x01'),48.1308036)
        for a,b in ((b'',b''),(b'a',b'ab')):
            with self.assertRaises(ValueError):psnr(a,b)
