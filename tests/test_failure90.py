import io,json,hashlib,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.failure_memory import FailureMemory,cacheable,CachedFailure
from media_toolkit.engine import MediaError
from media_toolkit.files import identity
from media_toolkit.video_memory import memory_path
from media_toolkit.live_scan import scan
from test_core import context

ERROR=MediaError('Decode error rate 0.88 exceeds maximum 0.666667')

class Memory(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)
  self.tool=self.root/'tool.exe';self.tool.write_bytes(b'fake runtime')
  self.patcher=patch('media_toolkit.failure_memory.find_tool',return_value=str(self.tool))
  self.patcher.start();self.addCleanup(self.patcher.stop)
  self.memo=FailureMemory(self.root)
  self.target=self.memo.target(Path('source.sig'))
 def test_roundtrip_and_transient_errors(self):
  for error in (OSError('I/O'),MediaError('ffprobe: timp maxim depășit'),MediaError('permission denied'),
                MediaError('moov atom not found; no space left'),MediaError('Codec indisponibil')):
   self.assertFalse(cacheable(error))
   self.memo.remember(self.target,error)
   self.assertIsNone(self.memo.recall(self.target))
  self.memo.remember(self.target,ERROR)
  found=self.memo.recall(self.target)
  self.assertIsInstance(found,CachedFailure);self.assertEqual(str(found),str(ERROR))
  self.assertFalse(cacheable(found))
  self.memo.forget(self.target);self.assertIsNone(self.memo.recall(self.target))
 def test_changed_runtime_and_source(self):
  self.assertNotEqual(self.memo.target(Path('source.sig'),['.mp4',4,False]),self.memo.target(Path('source.sig'),['.m1v',4,False]))
  self.assertNotEqual(self.memo.target(Path('source.sig'),['.mp4',4,False]),self.memo.target(Path('source.sig'),['.mp4',1,False]))
  self.memo.remember(self.target,ERROR)
  self.tool.write_bytes(b'new runtime data')
  self.assertNotEqual(FailureMemory(self.root).target(Path('source.sig')),self.target)
  source=self.root/'video.mp4';source.write_bytes(b'aaaa')
  before=identity(source);stamp=source.stat()
  a=memory_path(self.root,source,before,'Parțială','Rapid')
  source.write_bytes(b'bbbb');os.utime(source,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
  self.assertEqual(identity(source),before)
  b=memory_path(self.root,source,before,'Parțială','Rapid')
  self.assertNotEqual(a,b)
 def test_torn_invalid_and_unsupported_records(self):
  self.target.parent.mkdir()
  for raw in (b'{',bytes(9000)):
   self.target.write_bytes(raw);self.assertIsNone(self.memo.recall(self.target))
  for change in (dict(version=0),dict(created=float('nan')),dict(error='permission denied')):
   self.memo.remember(self.target,ERROR)
   record=json.loads(self.target.read_text())
   record['data'].update(change)
   record['sha256']=hashlib.sha256(json.dumps(record['data'],sort_keys=True).encode()).hexdigest()
   self.target.write_text(json.dumps(record))
   self.assertIsNone(self.memo.recall(self.target))
 def test_atomic_write_failure(self):
  with patch('media_toolkit.failure_memory.os.replace',side_effect=OSError('test')):
   self.memo.remember(self.target,ERROR)
  self.assertIsNone(self.memo.recall(self.target))
  self.assertEqual(list(self.memo.directory.glob('*.tmp')),[])

class Integration(unittest.TestCase):
 def test_skipped_failures_retry_and_successful_reuse(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'source';root.mkdir();state=Path(d)/'state'
   for i in range(4):(root/f'{i}.mp4').write_bytes(bytes([i])*10)
   before={p:p.read_bytes() for p in root.iterdir()}
   ctx=context();ctx.preview_only=True;ctx.retry_errors=False
   with patch('media_toolkit.live_scan.video_info',side_effect=ERROR) as decoder:
    result=scan(root,state,'video','Parțială','Rapid',lambda:2,ctx)
    self.assertEqual(decoder.call_count,4)
    self.assertIn('Erori memorate 0',result)
   with patch('media_toolkit.live_scan.video_info',side_effect=AssertionError('unexpected retry')):
    result=scan(root,state,'video','Parțială','Rapid',lambda:4,ctx)
    self.assertIn('Erori memorate 4',result)
   ctx.retry_errors=True
   with patch('media_toolkit.live_scan.video_info',return_value=dict(width=1,height=1,duration=1,fps=1)),patch('media_toolkit.live_scan.film',side_effect=lambda *a,**k:io.BytesIO(bytes(107))):
    result=scan(root,state,'video','Parțială','Rapid',lambda:2,ctx)
    self.assertIn('Erori 0',result)
   self.assertEqual(list((state/'decode-failures-v1').glob('*.json')),[])
   ctx.retry_errors=False
   with patch('media_toolkit.live_scan.video_info',side_effect=AssertionError('unexpected decode')):
    result=scan(root,state,'video','Parțială','Rapid',lambda:2,ctx)
    self.assertIn('Din memorie 4',result)
   self.assertEqual(before,{p:p.read_bytes() for p in root.iterdir()})

