from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from media_toolkit.conversion_queue import ConversionQueue
from media_toolkit.converter import Options
from media_toolkit.duplicate_plan import full_duplicates, compare_candidate
from media_toolkit.engine import MediaError
from media_toolkit.files import Journal
from media_toolkit.jobs import Cancelled
from media_toolkit.media_health import mp4_structure
from media_toolkit.modules import analyze
from media_toolkit.visual_transforms import variants
from test_core import context
from test_visual_transforms import fingerprint


def box(kind, data):
    return (len(data)+8).to_bytes(4,'big') + kind + data


class StructuralRecovery(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.src=self.root/'folder'
        self.src.mkdir()
        self.bad=self.src/'broken.mp4'
        self.state=self.root/'state'
        self.data=box(b'ftyp',b'isom0000')+box(b'mdat',b'video')
        self.bad.write_bytes(self.data)

    def test_fragment_and_photo_not_marked_missing_moov(self):
        for kind in (b'moof',b'meta',b'styp'):
            self.bad.write_bytes(self.data+box(kind,b'fragment'))
            self.assertIsNone(mp4_structure(self.bad))
        self.bad.write_bytes(self.data.replace(b'isom',b'avif'))
        self.assertIsNone(mp4_structure(self.bad))

    def test_conversion_reconciles_nonempty_quarantine(self):
        move=Journal.move
        def crash(j,*args,**kwargs):
            move(j,*args,**kwargs)
            raise Cancelled('after quarantine')
        with ConversionQueue(self.state) as queue:
            job=queue.create(self.bad,self.root/'out','mp4',Options())
            with patch.object(Journal,'move',crash),patch('media_toolkit.converter.inspect',side_effect=MediaError()),self.assertRaises(Cancelled):
                queue.run(job,context(),Event())
        with ConversionQueue(self.state) as queue:
            queue.run(job,context(),Event())
            self.assertEqual(queue._counts(job),{'corrupt-confirmed':1})
        self.assertEqual((self.src/'Corupte'/self.bad.name).read_bytes(),self.data)

    def test_recursive_analyzer_and_duplicate_plan_share_root_and_undo(self):
        nested=self.src/'sub'
        nested.mkdir()
        original=nested/self.bad.name
        self.bad.rename(original)
        for action in (lambda:analyze(self.src,self.state,'Format',True,context()),
                       lambda:full_duplicates(self.src,self.state,'video','Strict',True,context())):
            action()
            self.assertFalse(original.exists())
            self.assertEqual(next((self.src/'Corupte').iterdir()).read_bytes(),self.data)
            with Journal(self.state/'journal.sqlite3') as journal:
                journal.undo(context())
            self.assertEqual(original.read_bytes(),self.data)

    def test_offset_evidence_is_review_only_both_orders(self):
        source=[fingerprint(721)]
        transformed=variants(source,'Strict',context())
        for name,cropped in transformed.items():
            if not name.startswith('crop-offset-'):continue
            for side,a,b in [('left',source,cropped),('right',cropped,source)]:
                result=compare_candidate(a,b,transformed,{(side,name)},'photo','Strict',context())
                self.assertEqual(result,(0,'review:'+side+':'+name))
