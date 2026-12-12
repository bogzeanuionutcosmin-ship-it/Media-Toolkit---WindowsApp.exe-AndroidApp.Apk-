from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch
import zlib

from media_toolkit.engine import ffmpeg
from media_toolkit.files import identity,digest
from media_toolkit.visual_cache import VisualCache,optional_cache,MAX_RAW,unpack
from media_toolkit.visual_transforms import sample,RGB_BYTES
from media_toolkit.duplicate_plan import full_duplicates
from test_core import context


class CacheSafety(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.tool=self.root/'tool.exe';self.tool.write_bytes(b'tool')
        self.file=self.root/'media.jpg';self.file.write_bytes(b'a'*40000)
        rgb=bytes((i%256 for i in range(RGB_BYTES)));self.sig=[sample(0.,rgb)]
        self.assertIsNotNone(self.sig[0])
    def tearDown(self):self.temp.cleanup()
    def test_roundtrip_version_level_and_anchor_invalidates_same_metadata(self):
        expected=identity(self.file)
        with_cache=VisualCache(self.root,[self.tool])
        try:with_cache.put(self.file,expected,'photo','Rapid',640*480,0.,0.,self.sig,context())
        finally:with_cache.close()
        cache=VisualCache(self.root,[self.tool])
        try:
            self.assertEqual(cache.get(self.file,expected,'photo','Rapid',context()),(640*480,0.,0.,self.sig))
            self.assertIsNone(cache.get(self.file,expected,'photo','Strict',context()))
            atime=self.file.stat().st_atime_ns
            self.file.write_bytes(b'b'*40000);os.utime(self.file,ns=(atime,expected[3]))
            self.assertEqual(identity(self.file),expected)
            self.assertIsNone(cache.get(self.file,expected,'photo','Rapid',context()))
            self.assertEqual(cache.hits,1)
        finally:cache.close()
    def test_edit_outside_legacy_anchor_invalidates_cache(self):
        expected=identity(self.file)
        cache=VisualCache(self.root,[self.tool])
        try:
            cache.put(self.file,expected,'photo','Rapid',100,0.,0.,self.sig,context())
            atime=self.file.stat().st_atime_ns
            # 10000 lies outside the three previously sampled 8 KiB ranges.
            with self.file.open('r+b') as stream:
                stream.seek(10000);stream.write(b'X')
            os.utime(self.file,ns=(atime,expected[3]))
            self.assertEqual(identity(self.file),expected)
            self.assertIsNone(cache.get(self.file,expected,'photo','Rapid',context()))
        finally:cache.close()

    def test_eviction_and_corrupt_payload(self):
        files=[self.root/f'{i}.jpg' for i in range(3)]
        for p in files:p.write_bytes(b'photo')
        cache=VisualCache(self.root,[self.tool],max_rows=2)
        try:
            for p in files:
                cache.put(p,identity(p),'photo','Rapid',100,0.,0.,self.sig,context())
            self.assertEqual(cache.count,2);self.assertIsNone(cache.get(files[0],identity(files[0]),'photo','Rapid',context()))
            self.assertIsNotNone(cache.get(files[2],identity(files[2]),'photo','Rapid',context()))
            key=cache._key(files[2],identity(files[2]),'photo','Rapid')
            cache.db.execute('UPDATE signatures SET payload=? WHERE key=?',(b'invalid',key));cache.db.commit()
            self.assertIsNone(cache.get(files[2],identity(files[2]),'photo','Rapid',context()))
            self.assertLessEqual(cache.used,cache.max_bytes)
        finally:cache.close()
        with self.assertRaises(ValueError):unpack(zlib.compress(b'x'*(MAX_RAW+1)))
    def test_lru_read_refresh_and_reopen_legacy_ties(self):
        files=[self.root/f'order{i}.jpg' for i in range(4)]
        for p in files:p.write_bytes(b'photo')
        cache=VisualCache(self.root,[self.tool],max_rows=3)
        try:
            for p in files[:3]:
                cache.put(p,identity(p),'photo','Rapid',100,0.,0.,self.sig,context())
            # Simulate the equal wall-clock timestamps of a legacy cache.
            cache.db.execute('UPDATE signatures SET accessed=1800000000000000000')
            cache.db.commit()
        finally:cache.close()
        cache=VisualCache(self.root,[self.tool],max_rows=3)
        try:
            for p in files[:3]:
                self.assertIsNotNone(cache.get(p,identity(p),'photo','Rapid',context()))
            self.assertEqual(cache.db.execute('SELECT COUNT(DISTINCT accessed) FROM signatures').fetchone()[0],3)
        finally:cache.close()
        cache=VisualCache(self.root,[self.tool],max_rows=3)
        try:
            cache.put(files[3],identity(files[3]),'photo','Rapid',100,0.,0.,self.sig,context())
            self.assertIsNone(cache.get(files[0],identity(files[0]),'photo','Rapid',context()))
            for p in files[1:]:
                self.assertIsNotNone(cache.get(p,identity(p),'photo','Rapid',context()))
        finally:cache.close()

    def test_tool_identity_and_optional_lease(self):
        expected=identity(self.file)
        cache=VisualCache(self.root,[self.tool])
        try:
            cache.put(self.file,expected,'photo','Rapid',100,0.,0.,self.sig,context())
            with optional_cache(self.root,[self.tool]) as blocked:self.assertIsNone(blocked)
        finally:cache.close()
        self.tool.write_bytes(b'new tool')
        cache=VisualCache(self.root,[self.tool])
        try:self.assertIsNone(cache.get(self.file,expected,'photo','Rapid',context()))
        finally:cache.close()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class CacheRealMedia(unittest.TestCase):
    def test_repeat_dry_plan_reuses_visual_not_hash(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=root.parent/'state'
            a=root/'a.png';b=root/'b.png';c=root/'c.jpg'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=1','-frames:v','1',a],context())
            shutil.copyfile(a,b);ffmpeg(['-i',a,'-vf','scale=96:72','-frames:v','1',c],context())
            originals={p.name:p.read_bytes() for p in (a,b,c)}
            first=full_duplicates(root,state,'photo','Medie',False,context(),apply=False)
            self.assertIn('0 reutilizate, 2 noi',first)
            with patch('media_toolkit.duplicate_plan.probe',side_effect=AssertionError('reprobe')),patch('media_toolkit.duplicate_plan.rich_samples',side_effect=AssertionError('redecode')),patch('media_toolkit.duplicate_plan.digest',wraps=digest) as hashes:
                second=full_duplicates(root,state,'photo','Medie',False,context(),apply=False)
                self.assertEqual(hashes.call_count,3)
            self.assertIn('2 reutilizate, 0 noi',second)
            plans=list(state.glob('duplicate-plan-*.sqlite3'));self.assertEqual(len(plans),2)
            results=[]
            for plan in plans:
                db=sqlite3.connect(plan)
                try:results.append(db.execute('SELECT src,dst,category,status FROM moves ORDER BY src').fetchall())
                finally:db.close()
            self.assertEqual(results[0],results[1])
            self.assertEqual({p.name:p.read_bytes() for p in (a,b,c)},originals)
