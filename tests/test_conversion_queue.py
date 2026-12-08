from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import shutil
import unittest
from unittest.mock import patch

from media_toolkit.converter import Options
from media_toolkit.conversion_queue import ConversionQueue
from media_toolkit.engine import ffmpeg
from media_toolkit.files import Journal,_journal_lock,publish_file
from media_toolkit.jobs import Cancelled
from test_core import context


class QueueMetadata(unittest.TestCase):
    def test_waiting_job_persists_cancel_and_lease(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'sample.mp4';src.write_bytes(b'original')
            state=root/'state';out=root/'out'
            with ConversionQueue(state) as q:
                job=q.create(src,out,'mkv',Options())
                lock=_journal_lock(q.path)
                try:
                    with self.assertRaises(RuntimeError):q.run(job,context(),Event())
                finally:lock.close()
                self.assertEqual(q.job(job)['status'],'queued')
            with ConversionQueue(state) as q:
                self.assertEqual(q.recent()[0]['id'],job)
                self.assertTrue(q.cancel_waiting(job));self.assertFalse(q.cancel_waiting(job))
                self.assertIn('închisă',q.run(job,context(),Event()))
                self.assertEqual(src.read_bytes(),b'original')
    def test_incremental_inventory_pause_and_resume(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'source';src.mkdir();state=root/'state'
            for i in range(600):(src/f'{i}.mp4').touch()
            pause=Event();ctx=context()
            ctx.progress=lambda *args,**kwargs:pause.set()
            with ConversionQueue(state) as q:
                job=q.create(src,root/'out','mkv',Options())
                q.run(job,ctx,pause)
                self.assertEqual(q.job(job)['inventory'],0)
                self.assertEqual(q.job(job)['status'],'paused')
                self.assertEqual(q._counts(job),{'pending':256})
            with ConversionQueue(state) as q:
                self.assertTrue(q._inventory(q.job(job),context(),Event()))
                self.assertEqual(q._counts(job),{'pending':600})
                self.assertEqual(q.job(job)['inventory'],1)
            self.assertEqual(sum(1 for _ in src.iterdir()),600)

    def test_empty_file_quarantine_resume(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'empty.mp4';src.touch();out=root/'out';state=root/'state'
            original=Journal.move
            def crash(j,*args,**kwargs):original(j,*args,**kwargs);raise Cancelled('after quarantine')
            with ConversionQueue(state) as q:
                job=q.create(src,out,'mp4',Options())
                with patch.object(Journal,'move',crash),self.assertRaises(Cancelled):q.run(job,context(),Event())
                self.assertEqual(q._counts(job),{'quarantining':1})
            with ConversionQueue(state) as q:
                q.run(job,context(),Event());self.assertEqual(q._counts(job),{'corrupt-empty':1})
                self.assertEqual(q.job(job)['status'],'completed-with-issues')
            self.assertTrue((root/'Corupte'/'empty.mp4').is_file());self.assertFalse(src.exists())


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class DurableConversion(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir();self.clip=self.src/'demo.mp4'
        self.out=self.root/'out';self.state=self.root/'state'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20','-t','1','-c:v','libx264','-threads','1',self.clip],context())
        self.before=self.clip.read_bytes()
    def tearDown(self):self.temp.cleanup()
    def create(self,q,source=None):return q.create(source or self.clip,self.out,'mkv',Options())
    def assert_converted(self,q,job):
        self.assertEqual(q._counts(job),{'converted':1})
        self.assertEqual(q.job(job)['status'],'completed')
        self.assertTrue(Path(q.job(job)['report']).is_file())
        self.assertFalse(self.clip.exists())
        self.assertEqual((self.out/'demo.mp4').read_bytes(),self.before)
        self.assertEqual(len(list(self.out.glob('*_Converted*.mkv'))),1)
    def test_pause_between_files_resume_changed_pending_held(self):
        second=self.src/'other.mp4';shutil.copyfile(self.clip,second)
        pause=Event()
        from media_toolkit.conversion_queue import convert_item
        def once(*args,**kwargs):
            result=convert_item(*args,**kwargs);pause.set();return result
        with ConversionQueue(self.state) as q:
            job=self.create(q,self.src)
            with patch('media_toolkit.conversion_queue.convert_item',once):q.run(job,context(),pause)
            self.assertEqual(q.job(job)['status'],'paused')
            self.assertEqual(q._counts(job),{'converted':1,'pending':1})
            pending=Path(q.db.execute("SELECT path FROM items WHERE status='pending'").fetchone()[0]);pending.write_bytes(b'changed')
        with ConversionQueue(self.state) as q:
            q.run(job,context(),Event())
            self.assertEqual(q._counts(job),{'converted':1,'held':1})
            self.assertEqual(q.job(job)['status'],'completed-with-issues')
        self.assertEqual(pending.read_bytes(),b'changed');self.assertEqual(len(list(self.out.glob('*_Converted*.mkv'))),1)
    def test_restart_before_publication_retries_safely(self):
        with ConversionQueue(self.state) as q:
            job=self.create(q)
            with patch('media_toolkit.converter.publish_file',side_effect=Cancelled('before publication')),self.assertRaises(Cancelled):
                q.run(job,context(),Event())
            self.assertEqual(q._counts(job),{'prepared':1})
            self.assertEqual(q.job(job)['status'],'interrupted')
            self.assertEqual(self.clip.read_bytes(),self.before)
        with ConversionQueue(self.state) as q:q.run(job,context(),Event());self.assert_converted(q,job)
    def test_restart_after_publication_never_reencodes(self):
        def crash(stage,out):publish_file(stage,out);raise Cancelled('after publication')
        with ConversionQueue(self.state) as q:
            job=self.create(q)
            with patch('media_toolkit.converter.publish_file',crash),self.assertRaises(Cancelled):q.run(job,context(),Event())
            self.assertEqual(q._counts(job),{'prepared':1});self.assertTrue(self.clip.exists())
            encoded=(self.out/'demo_Converted.mkv').read_bytes()
        with ConversionQueue(self.state) as q,patch('media_toolkit.conversion_queue.convert_item',side_effect=AssertionError('reencoded')):
            q.run(job,context(),Event());self.assert_converted(q,job)
            self.assertEqual((self.out/'demo_Converted.mkv').read_bytes(),encoded)
    def test_abrupt_exit_leaves_running_job_recoverable(self):
        def die(stage,out):publish_file(stage,out);raise SystemExit('abrupt interruption')
        with ConversionQueue(self.state) as q:
            job=self.create(q)
            with patch('media_toolkit.converter.publish_file',die),self.assertRaises(SystemExit):
                q.run(job,context(),Event())
            self.assertEqual(q.job(job)['status'],'running')
            self.assertEqual(q._counts(job),{'prepared':1})
        with ConversionQueue(self.state) as q,patch('media_toolkit.conversion_queue.convert_item',side_effect=AssertionError('reencoded')):
            q.run(job,context(),Event());self.assert_converted(q,job)
    def test_restart_after_original_move_never_repeats(self):
        original=Journal.move
        def crash(j,*args,**kwargs):original(j,*args,**kwargs);raise Cancelled('after original move')
        with ConversionQueue(self.state) as q:
            job=self.create(q)
            with patch.object(Journal,'move',crash),self.assertRaises(Cancelled):q.run(job,context(),Event())
            self.assertEqual(q._counts(job),{'moving':1})
        with ConversionQueue(self.state) as q,patch('media_toolkit.conversion_queue.convert_item',side_effect=AssertionError('reencoded')):
            q.run(job,context(),Event());self.assert_converted(q,job)
        with Journal(self.state/'journal.sqlite3') as journal:self.assertEqual(journal.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0],1)
    def test_output_collision_after_checkpoint_held(self):
        def collision(stage,out):Path(out).write_bytes(b'foreign');raise Cancelled('collision')
        with ConversionQueue(self.state) as q:
            job=self.create(q)
            with patch('media_toolkit.converter.publish_file',collision),self.assertRaises(Cancelled):q.run(job,context(),Event())
        with ConversionQueue(self.state) as q:
            q.run(job,context(),Event());self.assertEqual(q._counts(job),{'held':1})
        self.assertEqual((self.out/'demo_Converted.mkv').read_bytes(),b'foreign');self.assertEqual(self.clip.read_bytes(),self.before)
    def test_verified_output_changed_after_publish_keeps_original(self):
        def modify(stage,out):publish_file(stage,out);Path(out).write_bytes(b'external modification')
        with ConversionQueue(self.state) as q:
            job=self.create(q)
            with patch('media_toolkit.converter.publish_file',modify):q.run(job,context(),Event())
            self.assertEqual(q._counts(job),{'held':1})
        self.assertEqual(self.clip.read_bytes(),self.before)
        self.assertEqual((self.out/'demo_Converted.mkv').read_bytes(),b'external modification')

    def test_job_restart_when_source_already_in_destination(self):
        def crash(stage,out):publish_file(stage,out);raise Cancelled('after publication')
        with ConversionQueue(self.state) as q:
            job=q.create(self.clip,self.src,'mkv',Options())
            with patch('media_toolkit.converter.publish_file',crash),self.assertRaises(Cancelled):q.run(job,context(),Event())
        with ConversionQueue(self.state) as q:
            q.run(job,context(),Event());self.assertEqual(q._counts(job),{'converted':1})
        self.assertEqual(self.clip.read_bytes(),self.before)
