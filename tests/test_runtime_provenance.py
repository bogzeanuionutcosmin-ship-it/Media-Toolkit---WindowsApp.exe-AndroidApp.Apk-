from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import runtime_provenance as provenance


def version(tool,config='--enable-gpl --enable-version3 --enable-libx264',release='9.1'):
    return (f'{tool} version {release} Copyright fixture\n'
        f'configuration: {config}\n'
        'libavutil 61. 19.100 / 61. 19.100\n'
        'libavcodec 63. 24.100 / 63. 24.100\n'
        'libavformat 63. 12.100 / 63. 12.100\n')


class Provenance(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in provenance.TOOLS:
            (self.root/name).write_bytes(name.encode())

    def response(self,path,option):
        return version(path.stem) if option=='-version' else 'GNU General Public License version 3\n'

    def test_records_all_tools_and_dll_hashes_without_approval(self):
        (self.root/'codec.dll').write_bytes(b'codec')
        with patch.object(provenance,'command',side_effect=self.response):
            report=provenance.collect(self.root)
        self.assertEqual(len(report['files']),4)
        self.assertEqual(set(report['tools']),{'ffmpeg','ffprobe','ffplay'})
        for key in ('redistribution_approved','corresponding_source_verified',
                    'third_party_license_review_complete','target_cpu_tested'):
            self.assertIs(report[key],False)
        self.assertEqual(report['tools']['ffmpeg']['libraries']['libavcodec'],['63.24.100','63.24.100'])

    def test_nonfree_and_incomplete_version_refused(self):
        for raw in (version('ffmpeg',config='--enable-nonfree --enable-gpl'),
                    'ffmpeg version 9.1\n',
                    version('ffmpeg').replace('/ 63. 24.100','/ 63. 25.100')):
            with self.assertRaises(ValueError):provenance.parse_version('ffmpeg',raw)

    def test_mixed_build_refused(self):
        def command(path,option):
            if path.stem=='ffplay' and option=='-version':
                return version('ffplay',release='9.0')
            return self.response(path,option)
        with patch.object(provenance,'command',side_effect=command):
            with self.assertRaisesRegex(ValueError,'Mixed'):provenance.collect(self.root)

    def test_binary_changed_during_inspection_refused(self):
        def command(path,option):
            if path.stem=='ffplay' and option=='-L':
                (self.root/'ffmpeg.exe').write_bytes(b'X'*10)
            return self.response(path,option)
        with patch.object(provenance,'command',side_effect=command):
            with self.assertRaisesRegex(ValueError,'changed'):provenance.collect(self.root)
