import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from media_toolkit.private_bundle import assemble, REQUIRED, MANIFEST
from media_toolkit.package_verify import verify_package


class PrivateAssembly(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.dev=root/'dev'
        self.bin=root/'bin'
        self.report=root/'report.json'
        self.out=root/'pachet privat'
        self.dev.mkdir()
        self.bin.mkdir()
        def add(folder,name):
            data=name.encode()
            (folder/name).write_bytes(data)
            return dict(path=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
        (self.dev/MANIFEST).write_text(json.dumps(dict(schema=1,artifact='development-not-release',
              ffmpeg_included=False,files=[add(self.dev,'MediaToolkit.exe')])))
        self.data=dict(schema=1,scope='private development runtime evidence only',
                       files=[add(self.bin,name) for name in sorted(REQUIRED|{'codec.dll'})])
        self.report.write_text(json.dumps(self.data))

    def test_strict_no_overwrite(self):
        (self.bin/'unknown.dll').touch()
        self.assertEqual(assemble(self.dev,self.bin,self.report,self.out),6)
        self.assertEqual(verify_package(self.out,strict=True),6)
        self.assertEqual(verify_package(self.dev,strict=True),1)
        with self.assertRaises(ValueError):
            assemble(self.dev,self.bin,self.report,self.out)

    def test_same_size_tampering_refused(self):
        (self.bin/'codec.dll').write_bytes(b'changed!!')
        with self.assertRaises(ValueError):
            assemble(self.dev,self.bin,self.report,self.out)
        self.assertFalse(self.out.exists())

    def test_unsafe_report_names(self):
        for name in ('../outside.dll','CON.dll','other.exe','ffmpeg.exe'):
            self.data['files'][0]['path']=name
            self.report.write_text(json.dumps(self.data))
            with self.assertRaises(ValueError):
                assemble(self.dev,self.bin,self.report,self.out)
            self.assertFalse(self.out.exists())
