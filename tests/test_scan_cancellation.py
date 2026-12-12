from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from media_toolkit.catalog import Catalog, entries
from media_toolkit.jobs import Cancelled
from media_toolkit.conversion_queue import ConversionQueue
from media_toolkit.converter import Options
from test_core import context


class ScanCancellation(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.root=Path(self.temp.name);self.source=self.root/'source';self.source.mkdir()
        for i in range(20):(self.source/f'{i}.txt').touch()
    def tearDown(self):
        self.temp.cleanup()
    def test_entries_checks_nonmedia_and_empty_directories(self):
        (self.source/'empty').mkdir()
        calls=[]
        def stop():
            calls.append(1)
            if len(calls)==5:raise Cancelled('cancel')
        with self.assertRaises(Cancelled):
            list(entries(self.source,True,check=stop))
        self.assertEqual(len(calls),5)
        self.assertEqual(list(entries(self.source,True)),[])
    def test_catalog_cancel_before_first_media(self):
        ctx=context();ctx.cancel.set()
        with Catalog(self.root/'state') as catalog:
            with self.assertRaises(Cancelled):catalog.scan(self.source,ctx)
            self.assertEqual(list(catalog.rows()),[])
    def test_root_access_failure_not_successful_empty_inventory(self):
        with Catalog(self.root/'state') as catalog:
            with patch('media_toolkit.catalog.os.scandir',side_effect=PermissionError('fixture')):
                with self.assertRaisesRegex(ValueError,'inaccesibil'):
                    catalog.scan(self.source,context())
    def test_converter_pause_nonmedia_and_resume(self):
        ctx=context();pause=Event();calls=[];original=ctx.check
        def check():
            original();calls.append(1)
            if len(calls)==5:pause.set()
        ctx.check=check
        with ConversionQueue(self.root/'state') as queue:
            job=queue.create(self.source,self.root/'out','mkv',Options())
            self.assertFalse(queue._inventory(queue.job(job),ctx,pause))
            self.assertEqual(queue.job(job)['inventory'],0)
            self.assertEqual(queue._counts(job),{})
            (self.source/'clip.mp4').touch()
            self.assertTrue(queue._inventory(queue.job(job),context(),Event()))
            self.assertEqual(queue.job(job)['inventory'],1)
            self.assertEqual(queue._counts(job),{'pending':1})
