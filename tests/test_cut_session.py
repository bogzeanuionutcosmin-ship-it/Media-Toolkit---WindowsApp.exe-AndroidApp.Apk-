from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch, Mock

from media_toolkit.cut_session import CutSession
from media_toolkit.jobs import Cancelled
from test_core import context


class CutSessionLifecycle(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.state=Path(self.temp.name)
        self.session=CutSession(self.state/'video.mp4',self.state)
        self.index=Mock(count=10,duration=2.0)
        self.index.seconds.side_effect=lambda n:n*.2

    def tearDown(self):
        self.session.retire()
        self.temp.cleanup()

    def load(self):
        with patch('media_toolkit.cut_session.make_index',return_value=self.index),patch('media_toolkit.cut_session.preview_frame',return_value=b'ppm'):
            return self.session.load(context())

    def test_idle_retirement_closes_once_and_returns_only_metadata(self):
        data=self.load()
        self.assertEqual(data,{'frame':0,'count':10,'seconds':0.,'duration':2.,'image':b'ppm'})
        self.session.retire();self.session.retire()
        self.index.close.assert_called_once()
        with self.assertRaises(Cancelled):self.session.seek(1,context())

    def test_failed_first_preview_closes_index(self):
        with patch('media_toolkit.cut_session.make_index',return_value=self.index),patch('media_toolkit.cut_session.preview_frame',side_effect=ValueError('decode')):
            with self.assertRaises(ValueError):self.session.load(context())
        self.index.close.assert_called_once()
        self.session.retire();self.index.close.assert_called_once()

    def test_retirement_during_indexing_discards_result_and_closes(self):
        entered=Event();release=Event();errors=[]
        def build(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test timeout')
            return self.index
        def worker():
            try:self.session.load(context())
            except BaseException as e:errors.append(e)
        with patch('media_toolkit.cut_session.make_index',side_effect=build),patch('media_toolkit.cut_session.preview_frame',return_value=b'ppm'):
            t=Thread(target=worker);t.start()
            try:
                self.assertTrue(entered.wait(5))
                self.session.retire()
                self.index.close.assert_not_called()
            finally:release.set();t.join(5)
            self.assertFalse(t.is_alive())
        self.assertEqual(len(errors),1);self.assertIsInstance(errors[0],Cancelled)
        self.index.close.assert_called_once()

    def test_active_export_keeps_index_until_completion(self):
        self.load();entered=Event();release=Event();results=[];errors=[]
        def encode(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test timeout')
            self.index.close.assert_not_called()
            return self.state/'result.mp4'
        def worker():
            try:results.append(self.session.export(self.state,0,5,context(),'keep'))
            except BaseException as e:errors.append(e)
        with patch('media_toolkit.cut_session.cut_indexed',side_effect=encode):
            t=Thread(target=worker);t.start()
            try:
                self.assertTrue(entered.wait(5));self.session.retire()
                self.index.close.assert_not_called()
            finally:release.set();t.join(5)
            self.assertFalse(t.is_alive())
        self.assertEqual(errors,[]);self.assertEqual(results,[str(self.state/'result.mp4')])
        self.index.close.assert_called_once()
        with self.assertRaises(Cancelled):self.session.export(self.state,0,5,context(),'keep')

    def test_reload_closes_previous_index(self):
        self.load();second=Mock(count=10,duration=2.0)
        second.seconds.return_value=0.
        with patch('media_toolkit.cut_session.make_index',return_value=second),patch('media_toolkit.cut_session.preview_frame',return_value=b'ppm'):
            self.session.load(context())
        self.index.close.assert_called_once()
        self.session.retire();second.close.assert_called_once()
