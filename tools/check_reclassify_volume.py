"""Synthetic rename/Undo QA in an owned temporary directory on a chosen volume."""
import json,shutil,sys,tempfile,uuid
from pathlib import Path
from threading import Event
from unittest.mock import patch
from media_toolkit.files import identity,digest,Journal
from media_toolkit.jobs import Context,PROFILES,Cancelled
from media_toolkit.reclassify import apply,undo_latest
from media_toolkit import files

base=Path(sys.argv[1]).resolve(strict=True)
root=Path(tempfile.mkdtemp(dir=base,prefix='.MediaToolkit-QA-'))
try:
    for case in ('normal','interrupted-undo','cancelled-apply','resume-apply'):
        folder=root/case;folder.mkdir();state=folder/'state';state.mkdir()
        ctx=Context(Event(),lambda *_:None,PROFILES['Maxim'])
        a,b=folder/'Video1_a.mp4',folder/'Video1_b.mp4'
        a.write_bytes(b'QA quality');b.write_bytes(b'QA duration')
        rows=[dict(src=str(x),dst=str(y),identity=identity(x),hash=digest(x,ctx),status='preview',confidence='exactă')
              for x,y in ((a,b),(b,a))]
        plan=state/('reclassify-'+uuid.uuid4().hex+'.json');plan.write_text(json.dumps(rows))
        if case=='resume-apply':
            with Journal(state/'journal.sqlite3') as journal:
                for r in rows:
                    r['temp']=str(folder/('.mt-reclass-'+uuid.uuid4().hex+'.mp4'))
                    journal.move(r['src'],r['temp'],ctx,kind='reclassify:'+plan.stem,expected=r['identity'])
                journal.move(rows[0]['temp'],rows[0]['dst'],ctx,kind='reclassify:'+plan.stem,expected=identity(rows[0]['temp']))
            plan.write_text(json.dumps(rows))
        if case=='cancelled-apply':
            original=Journal.move;calls=[]
            def cancel(journal,*args,**kw):
                result=original(journal,*args,**kw);calls.append(1)
                if len(calls)==3:
                    ctx.cancel.set();raise Cancelled('QA after publication')
                return result
            with patch.object(Journal,'move',cancel):
                try:apply(plan,state,ctx)
                except Cancelled:pass
                else:raise AssertionError('Cancellation not observed')
            assert a.read_bytes()==b'QA quality' and b.read_bytes()==b'QA duration'
            ctx.cancel.clear()
        apply(plan,state,ctx)
        assert a.read_bytes()==b'QA duration'
        if case=='interrupted-undo':
            original=files.move_file
            def crash(*args,**kw):
                original(*args,**kw)
                raise KeyboardInterrupt('QA before journal commit')
            with patch('media_toolkit.files.move_file',crash):
                try:undo_latest(state,ctx)
                except KeyboardInterrupt:pass
                else:raise AssertionError('Interruption not observed')
        undo_latest(state,ctx)
        assert a.read_bytes()==b'QA quality' and b.read_bytes()==b'QA duration'
        assert not list(folder.glob('.mt-reclass-*'))
        assert not (state/'.reclassify-undo-intent.json').exists()
        print('PASS',case,flush=True)
finally:
    assert root.resolve().parent==base and root.name.startswith('.MediaToolkit-QA-') and not root.is_symlink()
    assert not any(p.is_symlink() or p.is_junction() for p in root.rglob('*'))
    shutil.rmtree(root)

