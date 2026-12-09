import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit.modules import analyze,category,_csv_value
from media_toolkit.jobs import Cancelled
from media_toolkit.files import Journal
from media_toolkit.engine import MediaError
from test_core import context


class AnalyzerReport(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)/'media'
        self.root.mkdir();self.state=self.root.parent/'state'
    def tearDown(self):
        self.temp.cleanup()
    def report(self):
        reports=list(self.state.glob('analyzer-*.csv'))
        self.assertEqual(len(reports),1)
        with reports[0].open(encoding='utf-8-sig',newline='') as stream:
            return list(csv.DictReader(stream))
    def test_report_collision_empty_error_undo(self):
        a=self.root/'a.jpg';a.write_bytes(b'\xff\xd8\xfftest')
        (self.root/'JPG').mkdir();(self.root/'JPG'/'a.jpg').write_bytes(b'existing')
        empty=self.root/'empty.mp4';empty.touch()
        unknown=self.root/'unknown.mp4';unknown.write_bytes(b'unsupported')
        with patch('media_toolkit.formats.probe',side_effect=MediaError('Unsupported')):
            result=analyze(self.root,self.state,'Format',False,context())
        self.assertIn('Mutate: 1',result);self.assertIn('erori: 1',result)
        rows=self.report();by_status={r['stare']:r for r in rows}
        self.assertEqual(set(by_status),{'moved','corrupt-empty','error','completed'})
        self.assertEqual(Path(by_status['moved']['destinație']).name,'a (1).jpg')
        self.assertTrue(by_status['moved']['operațiune Undo'])
        self.assertTrue(by_status['corrupt-empty']['operațiune Undo'])
        self.assertTrue(unknown.exists())
        with Journal(self.state/'journal.sqlite3') as journal:
            journal.undo(context());journal.undo(context())
        self.assertTrue(a.exists());self.assertTrue(empty.exists())
        self.assertEqual((self.root/'JPG'/'a.jpg').read_bytes(),b'existing')
    def test_cancel_keeps_partial_report(self):
        (self.root/'a.jpg').write_bytes(b'\xff\xd8\xfftest')
        with patch('media_toolkit.modules.category',side_effect=Cancelled('test cancel')):
            with self.assertRaises(Cancelled):
                analyze(self.root,self.state,'Format',False,context())
        self.assertEqual(self.report()[-1]['stare'],'incomplete')
        self.assertTrue((self.root/'a.jpg').exists())
    def test_duration_and_fps_boundaries(self):
        row=(1,'video.mp4',10,0,'video','.mp4')
        for d,expected in [(60,'0-1 minut'),(60.01,'1-5 minute'),(300,'1-5 minute'),(300.01,'5-10 minute'),(600,'5-10 minute'),(600.01,'+10 minute'),(0,None),(float('nan'),None),(float('inf'),None)]:
            with self.subTest(d=d),patch('media_toolkit.modules.probe',return_value={'duration':d}):
                self.assertEqual(category(row,'Durată',context()),expected)
        for fps,expected in [(29.97,'29.97 FPS'),(0,None),(float('inf'),None),(float('nan'),None)]:
            with self.subTest(fps=fps),patch('media_toolkit.modules.probe',return_value={'fps':fps}):
                self.assertEqual(category(row,'FPS',context()),expected)
    def test_formula_text_is_escaped(self):
        self.assertEqual(_csv_value('=1+1'),"'=1+1")
        self.assertEqual(_csv_value('  @test'),"'  @test")
        self.assertEqual(_csv_value('normal'),'normal')
