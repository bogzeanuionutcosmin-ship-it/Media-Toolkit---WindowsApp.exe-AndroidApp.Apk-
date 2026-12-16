import errno
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit.engine import probe
from media_toolkit.files import Journal, history_page, identity, move_file, publish_file
from test_core import context


class History(unittest.TestCase):
    def test_read_only_snapshot_while_writer_active(self):
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/'jurnal #1.sqlite3'
            self.assertEqual(history_page(db),[])
            self.assertFalse(db.exists())
            with Journal(db) as journal:
                journal.db.executemany("INSERT INTO operations(kind,src,dst,before,state) VALUES ('move','a','b','[]',?)",
                                       [('confirmed',)]*52+[('uncertain',)])
                journal.db.commit()
                first=history_page(db)
                self.assertEqual(len(first),51)
                self.assertEqual([r[0] for r in history_page(db,first[49][0])],[3,2,1])
                self.assertEqual(history_page(db,conflicts=True),first[:1])

    def test_published_copy_replaced_source_survives(self):
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'a'
            dst=Path(tmp)/'b'
            src.write_bytes(b'original')
            def swap(path, target):
                if path==src:raise OSError(errno.EXDEV,'different volume')
                publish_file(path,target)
                target.rename(target.with_suffix('.saved'))
                target.write_bytes(b'changed')
            with patch('media_toolkit.files.publish_file',side_effect=swap),self.assertRaises(ValueError):
                move_file(src,dst,context(),identity(src))
            self.assertEqual(src.read_bytes(),b'original')
            self.assertEqual(dst.read_bytes(),b'changed')

    def test_cover_before_video(self):
        metadata={'streams':[{'width':1024,'disposition':{'attached_pic':1}},
                             {'width':640,'height':360,'codec_name':'h264'}]}
        with patch('media_toolkit.engine.run_tool',return_value=json.dumps(metadata).encode()):
            self.assertEqual(probe('video.mp4',context())['width'],640)
