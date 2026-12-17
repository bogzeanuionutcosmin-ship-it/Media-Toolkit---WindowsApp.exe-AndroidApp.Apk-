from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import zipfile
import unittest
from unittest.mock import patch

from media_toolkit import engine
from tools import stage_untrunc


class UntruncStaging(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root/'bin';self.source.mkdir()
        self.tools = self.root/'package'/'tools';self.tools.mkdir(parents=True)
        self.license = self.root/'COPYING'
        self.license.write_bytes(b'GPL test notice\n')
        self.archive = self.root/'untrunc-source.zip'
        with zipfile.ZipFile(self.archive,'w',zipfile.ZIP_DEFLATED) as out:
            out.writestr(f'untrunc-{stage_untrunc.SOURCE_COMMIT}/COPYING',self.license.read_bytes())
            out.writestr(f'untrunc-{stage_untrunc.SOURCE_COMMIT}/src/untrunc.cpp',b'source')
        self.files={}
        for i,name in enumerate(stage_untrunc.RUNTIME_FILES):
            path=self.source/name;path.write_bytes(f'binary-{i}'.encode())
            self.files[name]=sha256(path.read_bytes()).hexdigest()
        self.hash_patches=patch.multiple(
            stage_untrunc,
            RUNTIME_FILES=self.files,
            SOURCE_ZIP_SHA256=sha256(self.archive.read_bytes()).hexdigest(),
            LICENSE_SHA256=sha256(self.license.read_bytes()).hexdigest(),
        )
        self.hash_patches.start()

    def tearDown(self):
        self.hash_patches.stop()
        self.temp.cleanup()

    def test_only_pinned_cli_components_and_source_are_staged(self):
        count=stage_untrunc.stage_untrunc(self.source,self.tools,self.archive,self.license)
        self.assertEqual(count,len(self.files)+3)
        self.assertEqual({p.name for p in self.tools.iterdir()},set(self.files)|{'untrunc-provenance.json'})
        package=self.tools.parent
        self.assertEqual((package/'licenses'/'Untrunc-COPYING.txt').read_bytes(),self.license.read_bytes())
        self.assertEqual((package/'licenses'/'source-code'/f'untrunc-{stage_untrunc.SOURCE_COMMIT}.zip').read_bytes(),self.archive.read_bytes())
        report=json.loads((self.tools/'untrunc-provenance.json').read_text(encoding='utf-8'))
        self.assertEqual(report['source_commit'],stage_untrunc.SOURCE_COMMIT)
        self.assertFalse(report['gui_executable_included'])

    def test_hash_mismatch_does_not_change_package(self):
        (self.source/'untrunc.exe').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'Hash Untrunc diferit'):
            stage_untrunc.stage_untrunc(self.source,self.tools,self.archive,self.license)
        self.assertEqual(list(self.tools.iterdir()),[])

    def test_existing_component_is_preserved(self):
        marker=self.tools/'untrunc.exe';marker.write_bytes(b'owner file')
        with self.assertRaises(FileExistsError):
            stage_untrunc.stage_untrunc(self.source,self.tools,self.archive,self.license)
        self.assertEqual(marker.read_bytes(),b'owner file')
        self.assertEqual(list(self.tools.iterdir()),[marker])

    def test_source_archive_path_escape_is_rejected(self):
        with zipfile.ZipFile(self.archive,'w') as out:
            out.writestr(f'untrunc-{stage_untrunc.SOURCE_COMMIT}/COPYING',self.license.read_bytes())
            out.writestr('../escape',b'no')
        with patch.object(stage_untrunc,'SOURCE_ZIP_SHA256',sha256(self.archive.read_bytes()).hexdigest()):
            with self.assertRaises(ValueError):
                stage_untrunc.stage_untrunc(self.source,self.tools,self.archive,self.license)
        self.assertEqual(list(self.tools.iterdir()),[])

    def test_redirected_runtime_file_is_rejected(self):
        target=self.source/'other.dll';target.write_bytes(b'other')
        path=self.source/'untrunc.exe';path.unlink()
        try:path.symlink_to(target)
        except OSError:self.skipTest('symlink unavailable')
        with self.assertRaises(ValueError):
            stage_untrunc.stage_untrunc(self.source,self.tools,self.archive,self.license)
        self.assertEqual(list(self.tools.iterdir()),[])

    def test_frozen_lookup_prefers_adjacent_tools_directory(self):
        executable=self.tools.parent/'MediaToolkit.exe';executable.touch()
        bundled=self.tools/'untrunc.exe';bundled.write_bytes(b'pinned executable')
        with patch.object(engine.sys,'frozen',True,create=True), \
             patch.object(engine.sys,'executable',str(executable)):
            self.assertEqual(Path(engine.find_tool('untrunc')),bundled)


if __name__ == '__main__':
    unittest.main()
