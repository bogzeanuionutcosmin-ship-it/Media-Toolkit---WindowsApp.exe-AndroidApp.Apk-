import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from media_toolkit.package_verify import verify_package


class PackageVerification(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.root = Path(self.temp.name)
        self.exe = self.root / 'MediaToolkit.exe'; self.exe.write_bytes(b'fixture')
        self.manifest = self.root / 'manifest.sha256.json'
        self.rows = [{'path': self.exe.name, 'bytes': 7, 'sha256': hashlib.sha256(b'fixture').hexdigest()}]
        self.write_manifest()
    def tearDown(self): self.temp.cleanup()
    def write_manifest(self):
        self.manifest.write_text(json.dumps({'schema': 1, 'artifact': 'development-not-release', 'files': self.rows}), encoding='utf-8-sig')
    def test_valid_and_extra_file_not_verified(self):
        (self.root / 'extra.txt').write_bytes(b'extra')
        self.assertEqual(verify_package(self.root), 1)
    def test_same_size_tampering_and_missing_file(self):
        self.exe.write_bytes(b'changed')
        with self.assertRaises(ValueError): verify_package(self.root)
        self.exe.unlink()
        with self.assertRaises(OSError): verify_package(self.root)
    def test_reject_unsafe_paths_and_duplicates(self):
        for path in ('../outside', '/absolute', 'C:/outside', 'x\\outside', 'x:stream', 'MediaToolkit.EXE', 'manifest.sha256.json'):
            with self.subTest(path=path):
                self.rows.append(dict(self.rows[0], path=path)); self.write_manifest()
                with self.assertRaises(ValueError): verify_package(self.root)
                self.rows.pop()
    def test_redirected_file(self):
        target = self.root / 'other'; target.write_bytes(b'fixture'); self.exe.unlink()
        try: self.exe.symlink_to(target)
        except OSError: self.skipTest('symlink unavailable')
        with self.assertRaises(ValueError): verify_package(self.root)
    def test_manifest_requires_exe(self):
        self.rows[0]['path'] = 'other'; (self.root / 'other').write_bytes(b'fixture'); self.write_manifest()
        with self.assertRaises(ValueError): verify_package(self.root)

    def test_bundled_manifest_requires_three_tools(self):
        data=json.loads(self.manifest.read_text(encoding='utf-8-sig'))
        data['ffmpeg_included']=True
        self.manifest.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaises(ValueError):verify_package(self.root)
