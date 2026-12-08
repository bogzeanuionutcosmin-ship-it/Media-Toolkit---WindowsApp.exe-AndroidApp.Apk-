from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.engine import ffmpeg,MediaError,probe
from media_toolkit.frame_extractor import extract,frames,options
from media_toolkit.jobs import Cancelled
from test_core import context


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class Extractor(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir();self.clip=self.src/'demo.mp4';self.out=self.root/'out'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','2','-c:v','libx264','-threads','1',self.clip],context())
    def tearDown(self):self.temp.cleanup()
    def test_all_formats_timestamp_and_collision(self):
        before=self.clip.read_bytes()
        for fmt in ('png','jpg','webp'):
            result=extract(self.clip,self.out,fmt,None,context())
            self.assertEqual(result.status,'complete');self.assertEqual(result.count,40)
            with (result.folder/'cadre.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),40);self.assertEqual(float(rows[0]['secunde relative selecției']),0)
            self.assertAlmostEqual(float(rows[-1]['secunde relative selecției']),1.95)
            self.assertEqual(probe(result.folder/f'Cadru_00000001.{fmt}',context())['width'],128)
            self.assertTrue(all(r['integritate container']=='ok' for r in rows))
        self.assertEqual(len(list(self.out.iterdir())),3);self.assertEqual(self.clip.read_bytes(),before)
    def test_range_interval_and_percent_path(self):
        result=extract(self.clip,self.root/'100% results','png',.25,context(),.5,1.5)
        self.assertEqual(result.count,4);self.assertEqual(result.status,'complete')
    def test_corrupt_ts_recovers_more_than_strict(self):
        good=self.root/'original.ts';bad=self.src/'damaged.ts'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','5','-c:v','libx264','-g','20','-threads','1',good],context())
        data=bytearray(good.read_bytes());n=len(data);data[n//3:n//3+4096]=b'\0'*4096;bad.write_bytes(data[:-2500]);before=bad.read_bytes()
        strict=extract(bad,self.out,'png',None,context())
        recover=extract(bad,self.out,'png',None,context(),recovery=True)
        self.assertGreater(recover.count,strict.count);self.assertGreater(recover.count,50)
        self.assertIn(recover.status,('partial','recovered-uncertain'));self.assertEqual(bad.read_bytes(),before)
        self.assertGreaterEqual(recover.errors,0);self.assertTrue((recover.folder/'decodare.log').exists())
    def test_preflight_refusal_and_cancellation(self):
        with patch('media_toolkit.frame_extractor.estimate',return_value=(40,10**18)):
            with self.assertRaises(MediaError):extract(self.clip,self.out,'jpg',None,context())
        self.assertEqual(list(self.out.iterdir()),[])
        with patch('media_toolkit.frame_extractor.decode',side_effect=Cancelled()):
            with self.assertRaises(Cancelled):extract(self.clip,self.out,'png',None,context())
        report=json.loads(next(self.out.glob('*/rezumat.json')).read_text())
        self.assertEqual(report['status'],'cancelled');self.assertTrue(self.clip.exists())
    def test_batch_and_corrupt_header(self):
        shutil.copyfile(self.clip,self.src/'other.mp4');(self.src/'bad.mp4').write_bytes(b'broken')
        result=frames(self.src,self.out,'jpg',1,context(),state=self.root/'state')
        self.assertIn('complete 2',result);self.assertIn('erori 1',result)
        self.assertEqual(len(list(self.src.iterdir())),3)
        self.assertTrue(next((self.root/'state').glob('extract-batch-*.csv')).exists())
    def test_invalid_nonfinite_options(self):
        for interval,start,end in ((float('nan'),0,None),(0,0,None),(None,-1,1),(None,2,1)):
            with self.assertRaises(ValueError):options('png',interval,start,end)
