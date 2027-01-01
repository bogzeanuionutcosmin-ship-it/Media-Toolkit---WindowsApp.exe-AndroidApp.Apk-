import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
from media_toolkit.files import digest,identity,Journal
from media_toolkit.reclassify import apply
from test_core import context

class Rename(unittest.TestCase):
 def test_swap_and_undo(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   state=root/'state'
   state.mkdir()
   a,b=root/'Video148_ab.mp4',root/'Video148_c.mp4'
   a.write_bytes(b'old low');b.write_bytes(b'old high')
   ctx=context()
   rows=[dict(src=str(x),dst=str(y),identity=identity(x),hash=digest(x,ctx),status='preview',confidence='exactă') for x,y in [(a,b),(b,a)]]
   plan=state/('reclassify-'+'a'*32+'.json')
   plan.write_text(json.dumps(rows))
   apply(plan,state,ctx)
   self.assertEqual(a.read_bytes(),b'old high')
   with Journal(state/'journal.sqlite3') as j:
    for _ in range(4):j.undo(ctx)
   self.assertEqual(a.read_bytes(),b'old low')
   self.assertEqual(b.read_bytes(),b'old high')
 def test_collision(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);state=root/'state';state.mkdir()
   a,b=root/'Video1_a.mp4',root/'Video1_b.mp4'
   a.write_bytes(b'a');b.write_bytes(b'b')
   ctx=context();plan=state/('reclassify-'+'b'*32+'.json')
   plan.write_text(json.dumps([dict(src=str(a),dst=str(b),identity=identity(a),hash=digest(a,ctx),status='preview',confidence='exactă')]))
   with self.assertRaises(FileExistsError):apply(plan,state,ctx)
   self.assertEqual(a.read_bytes(),b'a')

