import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
from media_toolkit.reclassify import apply,undo,undo_latest
from media_toolkit.files import digest,identity,Journal
from media_toolkit.jobs import Cancelled
from test_core import context

class GroupUndo(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name);self.state=self.root/'state';self.state.mkdir()
  self.ctx=context()
  self.a=self.root/'Video12_a.mp4';self.b=self.root/'Video12_b.mp4'
  self.a.write_bytes(b'quality');self.b.write_bytes(b'duration')
  self.plan=self.state/('reclassify-'+'d'*32+'.json')
  self.rows=[dict(src=str(x),dst=str(y),identity=identity(x),hash=digest(x,self.ctx),status='preview',confidence='exactă') for x,y in ((self.a,self.b),(self.b,self.a))]
  self.plan.write_text(json.dumps(self.rows))
 def assert_restored(self):
  self.assertEqual(self.a.read_bytes(),b'quality')
  self.assertEqual(self.b.read_bytes(),b'duration')
  self.assertEqual(list(self.root.glob('.mt-reclass-*')),[])
 def test_global_undo_restores_whole_plan(self):
  apply(self.plan,self.state,self.ctx)
  self.assertEqual(self.a.read_bytes(),b'duration')
  undo_latest(self.state,self.ctx)
  self.assert_restored()
  self.assertTrue(all(r['undo_verified'] for r in json.loads(self.plan.read_text())))
 def test_conflict_blocks_every_rename(self):
  apply(self.plan,self.state,self.ctx)
  self.a.write_bytes(b'changed')
  with self.assertRaises(ValueError):undo(self.plan,self.state,self.ctx)
  self.assertEqual(self.a.read_bytes(),b'changed');self.assertEqual(self.b.read_bytes(),b'quality')
 def test_cancel_before_changes_and_during_critical_phase(self):
  apply(self.plan,self.state,self.ctx)
  self.ctx.cancel.set()
  with self.assertRaises(Cancelled):undo(self.plan,self.state,self.ctx)
  self.assertEqual(self.a.read_bytes(),b'duration')
  self.ctx.cancel.clear()
  original=Journal.undo
  def cancel(journal,ctx,operation=None):
   result=original(journal,ctx,operation)
   self.ctx.cancel.set()
   return result
  with patch.object(Journal,'undo',cancel):
   with self.assertRaises(Cancelled):undo(self.plan,self.state,self.ctx)
  self.assert_restored()
  self.ctx.cancel.clear()
  undo_latest(self.state,self.ctx)
  self.assertTrue(all(r['undo_verified'] for r in json.loads(self.plan.read_text())))
  self.assertFalse((self.state/'.reclassify-undo-intent.json').exists())
 def test_resume_after_process_interruption(self):
  apply(self.plan,self.state,self.ctx)
  original=Journal.undo;calls=[]
  def crash(journal,ctx,operation=None):
   if calls:raise KeyboardInterrupt('simulated process interruption')
   calls.append(1)
   return original(journal,ctx,operation)
  with patch.object(Journal,'undo',crash):
   with self.assertRaises(KeyboardInterrupt):undo(self.plan,self.state,self.ctx)
  self.assertTrue(all(r['status']=='undoing' for r in json.loads(self.plan.read_text())))
  undo_latest(self.state,self.ctx)
  self.assert_restored()
 def test_partial_apply_can_be_undone(self):
  rows=self.rows
  temp=self.root/('.mt-reclass-'+'e'*32+'.mp4')
  rows[0]['temp']=str(temp)
  self.plan.write_text(json.dumps(rows))
  with Journal(self.state/'journal.sqlite3') as journal:
   journal.move(self.a,temp,self.ctx,kind='reclassify:'+self.plan.stem,expected=identity(self.a))
  undo_latest(self.state,self.ctx)
  self.assert_restored()
 def test_crash_after_last_rename_resumes_from_intent(self):
  apply(self.plan,self.state,self.ctx)
  original=Journal.undo;calls=[]
  def crash(journal,ctx,operation=None):
   result=original(journal,ctx,operation);calls.append(1)
   if len(calls)==4:raise KeyboardInterrupt('after last rename')
   return result
  with patch.object(Journal,'undo',crash):
   with self.assertRaises(KeyboardInterrupt):undo(self.plan,self.state,self.ctx)
  self.assert_restored()
  undo_latest(self.state,self.ctx)
  self.assertTrue(all(r['undo_verified'] for r in json.loads(self.plan.read_text())))
 def test_retry_after_rolled_back_apply(self):
  original=Journal.move;calls=[]
  def cancel(journal,*args,**kw):
   if calls:raise Cancelled('test')
   calls.append(1);return original(journal,*args,**kw)
  with patch.object(Journal,'move',cancel):
   with self.assertRaises(Cancelled):apply(self.plan,self.state,self.ctx)
  apply(self.plan,self.state,self.ctx)
  undo_latest(self.state,self.ctx);self.assert_restored()
 def test_invalid_intent_is_not_followed(self):
  pointer=self.state/'.reclassify-undo-intent.json'
  pointer.write_text(json.dumps(dict(plan='../../personal.json')))
  with self.assertRaises(ValueError):undo_latest(self.state,self.ctx)
  self.assert_restored()
 def test_changing_file_ids_are_bound_only_after_sha256(self):
  from itertools import count
  from media_toolkit import files
  real_identity=files.identity;real_publish=files.publish_file
  numbers=count(1000);ids={}
  def fingerprint(path):
   data=real_identity(path);key=str(Path(path))
   if key not in ids:ids[key]=next(numbers)
   return [data[0],ids[key],*data[2:]]
  def rename(source,target):
   real_publish(source,target)
   ids.pop(str(Path(source)),None);ids[str(Path(target))]=next(numbers)
  with patch('media_toolkit.files.identity',fingerprint),patch('media_toolkit.reclassify.identity',fingerprint),patch('media_toolkit.files.publish_file',rename):
   for row in self.rows:row['identity']=fingerprint(row['src'])
   self.plan.write_text(json.dumps(self.rows))
   apply(self.plan,self.state,self.ctx)
   undo_latest(self.state,self.ctx)
   self.assert_restored()
   with Journal(self.state/'journal.sqlite3') as journal:
    self.assertGreater(journal.db.execute("SELECT COUNT(*) FROM operations WHERE error LIKE '%SHA-256%'").fetchone()[0],0)
 def test_missing_journal_is_refused(self):
  apply(self.plan,self.state,self.ctx)
  with Journal(self.state/'journal.sqlite3') as journal:
   journal.db.execute('DELETE FROM operations');journal.db.commit()
  with self.assertRaisesRegex(ValueError,'Jurnal incomplet'):undo(self.plan,self.state,self.ctx)
  self.assertEqual(self.a.read_bytes(),b'duration');self.assertEqual(self.b.read_bytes(),b'quality')
 def test_legacy_plan_and_generic_undo(self):
  apply(self.plan,self.state,self.ctx)
  with Journal(self.state/'journal.sqlite3') as journal:
   journal.db.execute("UPDATE operations SET kind='move'");journal.db.commit()
  undo(self.plan,self.state,self.ctx)
  self.assert_restored()
  extra=self.root/'other.txt';extra.write_bytes(b'other')
  with Journal(self.state/'journal.sqlite3') as journal:
   journal.move(extra,self.root/'renamed.txt',self.ctx,expected=identity(extra))
  undo_latest(self.state,self.ctx)
  self.assertEqual(extra.read_bytes(),b'other')

