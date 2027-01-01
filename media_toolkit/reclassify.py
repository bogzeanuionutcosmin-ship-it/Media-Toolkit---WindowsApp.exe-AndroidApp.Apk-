"""Preview named groups and apply no-clobber renames using the existing journal."""
import json,re,uuid
from pathlib import Path
from .catalog import entries
from .files import identity,digest,Journal,direct_directory_identity
from .live_scan import Entry,video_labels,confirm_sequence,move_lock
from .quality_metadata import metadata
from .engine import MediaError

def prepare(root,state,ctx):
    ctx.quality_cache=Path(state)/'quality-v4'
    root=Path(root).absolute()
    direct_directory_identity(root)
    groups={}
    # Include the result folders that the ordinary inventory excludes.
    import os
    def walk(folder):
        with os.scandir(folder) as stream:
            for f in stream:
                ctx.check()
                if f.is_symlink() or f.is_junction():continue
                if f.is_dir():yield from walk(Path(f.path))
                elif f.is_file():yield Path(f.path)
    for path in walk(root):
        m=re.fullmatch(r'Video(\d+)_([a-z]+)',path.stem,re.I)
        if m:groups.setdefault((path.parent,m[1]),[]).append(path)
    rows=[]
    for done,((folder,number),paths) in enumerate(groups.items(),1):
        ctx.progress(done-1,len(groups),'Reclasificare · Video'+number)
        if len(paths)<2:continue
        items=[]
        details={}
        try:
            for p in paths:
                before=identity(p)
                info=metadata(p,ctx)
                if not info['duration'] or not info['video'].get('width') or not info['video'].get('height'):
                    raise MediaError('Metadate video incomplete; verificare manuală necesară')
                details[str(p)]=info
                v=info['video']
                key=digest(p,ctx)
                if identity(p)!=before:raise ValueError('Fișier schimbat')
                items.append(Entry(p,before,key,(info['duration'],v['width']*v['height'],info['fps'] or 0,info['bitrate'] or 0)))
            if any(not (e.key==items[0].key or confirm_sequence(e,items[0],0,1,ctx)) for e in items[1:]):
                raise ValueError('Apartenență la grup neconfirmată la același timp')
            labels=video_labels(items,ctx)
            for e,label in zip(items,labels):
                dest=e.path.with_name(f'Video{number}_{label}{e.path.suffix}')
                rows.append(dict(src=str(e.path),dst=str(dest),identity=e.before,hash=e.key,status='preview',group=number,metadata=details[str(e.path)],
                                 quality_score=getattr(e,'quality_score',None),quality_metrics=getattr(e,'quality_metrics',{}),
                                 reason=getattr(e,'quality_reason','Conținut identic SHA-256' if e.key==items[0].key else 'Verificare manuală necesară'),
                                 confidence=getattr(e,'quality_confidence','exactă' if e.key==items[0].key else 'orientativă')))
        except (ValueError,OSError,MediaError) as exc:
            rows.extend(dict(src=str(p),dst=str(p),status='ambiguous',reason=str(exc),group=number) for p in paths)
    state=Path(state)
    state.mkdir(parents=True,exist_ok=True)
    plan=state/('reclassify-'+uuid.uuid4().hex+'.json')
    plan.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    return plan

def apply(plan,state,ctx,*,allow_estimates=False):
    plan=Path(plan).absolute()
    if plan.parent!=Path(state).absolute() or plan.is_symlink() or not re.fullmatch('reclassify-[0-9a-f]{32}.json',plan.name):raise ValueError('Plan invalid')
    rows=json.loads(Path(plan).read_text('utf-8'))
    for r in rows:
        src,dst=Path(r['src']),Path(r['dst'])
        if not src.is_absolute() or src.parent!=dst.parent:raise ValueError('Cale de plan invalidă')
        direct_directory_identity(src.parent)
        if not re.fullmatch(r'Video\d+_[a-z]+',src.stem,re.I) or not re.fullmatch(r'Video\d+_[a-z]+',dst.stem,re.I) or src.suffix!=dst.suffix:raise ValueError('Nume invalid')
        if src.stem.split('_')[0].lower()!=dst.stem.split('_')[0].lower():raise ValueError('Grup diferit')
    if len({r['src'] for r in rows})!=len(rows) or len({r['dst'] for r in rows})!=len(rows):raise ValueError('Destinație ambiguă')
    changes=[r for r in rows if r['status']=='preview' and r['src']!=r['dst']]
    def save():
        import tempfile,os
        fd,name=tempfile.mkstemp(dir=plan.parent,prefix='reclassify-save-',suffix='.tmp')
        temporary=Path(name)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as stream:
                json.dump(rows,stream,ensure_ascii=False,indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(plan)
        finally:temporary.unlink(missing_ok=True)
    if any(r.get('temp') for r in changes):
        with move_lock,Journal(Path(state)/'journal.sqlite3') as journal:
            journal.reconcile(ctx)
            temporary={r['temp'] for r in changes if r.get('temp')}
            ops=[row[0] for row in journal.db.execute("SELECT id,src,dst FROM operations WHERE state='confirmed' ORDER BY id DESC")
                 if row[1] in temporary or row[2] in temporary]
            for op in ops:journal.undo(ctx,op)
        for r in changes:
            if digest(r['src'],ctx)!=r['hash']:raise ValueError('Recuperare neconfirmată')
            r['identity']=identity(r['src'])
            r.pop('temp',None)
        save()
    if not allow_estimates:
        uncertain={(str(Path(r['src']).parent),r.get('group')) for r in rows if r.get('confidence')!='exactă'}
        changes=[r for r in changes if (str(Path(r['src']).parent),r.get('group')) not in uncertain]
    sources={r['src'] for r in rows}
    for r in changes:
        if identity(r['src'])!=r['identity'] or digest(r['src'],ctx)!=r['hash']:raise ValueError('Sursă schimbată')
        if Path(r['dst']).exists() and r['dst'] not in sources:raise FileExistsError(r['dst'])
    ops=[]
    with move_lock,Journal(Path(state)/'journal.sqlite3') as journal:
        journal.reconcile(ctx)
        try:
            for r in changes:
                temp=Path(r['src']).with_name('.mt-reclass-'+uuid.uuid4().hex+Path(r['src']).suffix)
                r['temp']=str(temp)
                save()
                ops.append(journal.move(r['src'],temp,ctx,expected=r['identity']))
            for r in changes:
                ops.append(journal.move(r['temp'],r['dst'],ctx,expected=identity(r['temp'])))
                if digest(r['dst'],ctx)!=r['hash']:raise ValueError('Conținut schimbat după mutare')
            for r in changes:
                r['status']='applied'
            save()
            return f'{len(changes)} nume corectate'
        except BaseException:
            from threading import Event
            from .jobs import Context
            restore=Context(Event(),lambda *_:None,ctx.profile)
            for op in reversed(ops):journal.undo(restore,op)
            for r in changes:r.pop('temp',None)
            save()
            raise

