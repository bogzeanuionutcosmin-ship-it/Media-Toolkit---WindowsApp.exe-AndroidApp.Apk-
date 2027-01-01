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

def _save(plan,rows):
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


def _load(plan,state):
    plan=Path(plan).absolute()
    if plan.parent!=Path(state).absolute() or plan.is_symlink() or not re.fullmatch('reclassify-[0-9a-f]{32}.json',plan.name):raise ValueError('Plan invalid')
    direct_directory_identity(plan.parent)
    rows=json.loads(Path(plan).read_text('utf-8'))
    if not isinstance(rows,list):raise ValueError('Structură plan invalidă')
    for r in rows:
        src,dst=Path(r['src']),Path(r['dst'])
        if not src.is_absolute() or src.parent!=dst.parent:raise ValueError('Cale de plan invalidă')
        direct_directory_identity(src.parent)
        if not re.fullmatch(r'Video\d+_[a-z]+',src.stem,re.I) or not re.fullmatch(r'Video\d+_[a-z]+',dst.stem,re.I) or src.suffix!=dst.suffix:raise ValueError('Nume invalid')
        if src.stem.split('_')[0].lower()!=dst.stem.split('_')[0].lower():raise ValueError('Grup diferit')
        if r.get('temp'):
            temp=Path(r['temp'])
            if temp.parent!=src.parent or not re.fullmatch(r'\.mt-reclass-[0-9a-f]{32}'+re.escape(src.suffix),temp.name):
                raise ValueError('Nume temporar invalid')
    if len({r['src'] for r in rows})!=len(rows) or len({r['dst'] for r in rows})!=len(rows):raise ValueError('Destinație ambiguă')
    return plan,rows


def _restore(journal,changes,plan,ctx,begin):
    """Prove all bytes and reverse this transaction, including exFAT identities."""
    from collections import Counter
    from threading import Event
    from .jobs import Context
    from .files import verified_presence
    journal.reconcile(ctx)
    expected=Counter(r['hash'] for r in changes)
    locations={Path(r[k]) for r in changes for k in ('src','dst','temp') if r.get(k)}
    found=Counter()
    verified={}
    for path in locations:
        ctx.check()
        if not verified_presence(path):continue
        if path.is_symlink() or not path.is_file():raise ValueError('Conflict Undo: cale redirecționată')
        before=identity(path)
        checksum=digest(path,ctx)
        found[checksum]+=1
        if identity(path)!=before:raise ValueError('Conflict Undo: fișier schimbat')
        verified[str(path)]=(before,checksum)
    if found!=expected:raise ValueError('Conflict Undo: conținut schimbat sau fișier suplimentar; nu am redenumit nimic')
    temporary={r['temp'] for r in changes if r.get('temp')}
    allowed={str(p) for p in locations}
    ops=[]
    edges=set()
    checksums={r['temp']:r['hash'] for r in changes if r.get('temp')}
    recovered=[]
    for op,src,dst,kind,status,after in journal.db.execute('SELECT id,src,dst,kind,state,after FROM operations ORDER BY id DESC'):
        if src not in temporary and dst not in temporary:continue
        if status=='undone' and (src not in allowed or dst not in allowed):continue
        if src not in allowed or dst not in allowed:raise ValueError('Jurnal incompatibil cu planul')
        checksum=checksums.get(src) or checksums.get(dst)
        if status in ('pending','undoing','uncertain'):
            if src in verified and verified[src][1]==checksum and dst not in verified:
                status='undone'
            elif dst in verified and verified[dst][1]==checksum and src not in verified:
                status='confirmed'
                after=json.dumps(verified[dst][0])
            else:raise ValueError('Jurnal neconfirmat; este necesară reconcilierea')
            recovered.append((status,after,op))
        if status in ('confirmed','undone'):edges.add((src,dst))
        if status=='confirmed':ops.append((op,src,dst,after,checksum))
    for r in changes:
        if r.get('undo_origin',r['status'])=='applied':
            if not r.get('temp') or (r['src'],r['temp']) not in edges or (r['temp'],r['dst']) not in edges:
                raise ValueError('Jurnal incomplet; nu pot restaura în siguranță')
    ctx.check();begin()
    journal.db.executemany('UPDATE operations SET state=?,after=? WHERE id=?',recovered)
    journal.db.commit()
    # This phase only renames on the same volume. Finish it despite a
    # cancellation request so ordinary Undo never leaves hidden stages.
    restore=Context(Event(),ctx._publish,ctx.profile)
    for i,(op,src,dst,after,checksum) in enumerate(ops,1):
        current=identity(dst)
        if dst not in verified or verified[dst]!=(current,checksum):
            raise ValueError('Conținut neconfirmat în timpul Undo')
        old=json.loads(after)
        if current!=old:
            # exFAT changes file IDs on rename. Bind only the bytes
            # hashed in this transaction, never an arbitrary new file.
            if old is not None and current[2:]!=old[2:]:
                raise ValueError('Metadate schimbate în timpul Undo')
            journal.db.execute("UPDATE operations SET after=?,error=? WHERE id=? AND state='confirmed'",
                (json.dumps(current),'Identitate refăcută după verificare SHA-256 pentru Undo',op))
            journal.db.commit()
        journal.undo(restore,op)
        verified.pop(dst)
        verified[src]=(identity(src),checksum)
        restore.progress(i,len(ops),'Restaurez numele originale în siguranță')
    if any(not verified_presence(r['src']) or (r.get('temp') and verified_presence(r['temp'])) for r in changes):
        raise ValueError('Restaurare incompletă; intentul Undo a fost păstrat')

def _begin_undo(plan,rows,changes):
    for r in changes:
        r.setdefault('undo_origin',r['status']);r['status']='undoing'
    _save(plan,rows)
    _save(plan.parent/'.reclassify-undo-intent.json',dict(plan=plan.name))


def _verify_originals(changes,ctx):
    for r in changes:
        before=identity(r['src'])
        if digest(r['src'],ctx)!=r['hash'] or identity(r['src'])!=before:
            raise ValueError('Verificarea SHA-256 după Undo a eșuat')
        r['identity']=before


def apply(plan,state,ctx,*,allow_estimates=False):
    plan,rows=_load(plan,state)
    if any(r['status']=='undoing' for r in rows):raise ValueError('Finalizează Undo înainte de reaplicare')
    changes=[r for r in rows if r['status']=='preview' and r['src']!=r['dst']]
    def save():
        _save(plan,rows)
    def restore_all(journal,control):
        _restore(journal,changes,plan,control,lambda:_begin_undo(plan,rows,changes))
        _verify_originals(changes,control)
        for r in changes:
            r['status']='preview';r.pop('temp',None);r.pop('undo_origin',None)
        save()
        (plan.parent/'.reclassify-undo-intent.json').unlink(missing_ok=True)
    if any(r.get('temp') for r in changes):
        with move_lock,Journal(Path(state)/'journal.sqlite3') as journal:restore_all(journal,ctx)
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
                ops.append(journal.move(r['src'],temp,ctx,kind='reclassify:'+plan.stem,expected=r['identity']))
            for r in changes:
                ops.append(journal.move(r['temp'],r['dst'],ctx,kind='reclassify:'+plan.stem,expected=identity(r['temp'])))
                if digest(r['dst'],ctx)!=r['hash']:raise ValueError('Conținut schimbat după mutare')
            for r in changes:
                r['status']='applied'
            save()
            return f'{len(changes)} nume corectate'
        except BaseException:
            from threading import Event
            from .jobs import Context
            restore_all(journal,Context(Event(),ctx._publish,ctx.profile))
            raise


def undo(plan,state,ctx):
    """Restore a complete rename transaction, including an interrupted Undo."""
    from collections import Counter
    from threading import Event
    from .jobs import Context
    from .files import verified_presence
    plan,rows=_load(plan,state)
    intent=Path(state)/'.reclassify-undo-intent.json'
    def check_intent():
        if intent.exists():
            if intent.is_symlink() or json.loads(intent.read_text('utf-8')).get('plan')!=plan.name:
                raise ValueError('Finalizează mai întâi Undo-ul deja început')
    changes=[r for r in rows if r['status'] in ('applied','undoing')]
    if any(r['status']=='preview' and r.get('temp') for r in rows):
        changes.extend(r for r in rows if r['status']=='preview' and r['src']!=r['dst'])
    verify=[r for r in rows if r['status']=='undone' and not r.get('undo_verified')]
    if not changes and not verify:
        with move_lock:
            check_intent()
            intent.unlink(missing_ok=True)
        return 'Nicio reclasificare de anulat.'
    with move_lock,Journal(Path(state)/'journal.sqlite3') as journal:
        check_intent()
        journal.reconcile(ctx)
        if changes:
            _restore(journal,changes,plan,ctx,lambda:_begin_undo(plan,rows,changes))
            for r in changes:
                r['status']='undone'
                r['undo_verified']=False
            _save(plan,rows)
            verify=changes
        for i,r in enumerate(verify,1):
            before=identity(r['src'])
            if digest(r['src'],ctx)!=r['hash'] or identity(r['src'])!=before:
                raise ValueError('Verificarea SHA-256 după Undo a eșuat')
            ctx.progress(i,len(verify),'Verific conținutul restaurat')
        for r in verify:r['undo_verified']=True
        _save(plan,rows)
        intent.unlink(missing_ok=True)
    return f'{len(verify)} nume originale restaurate și verificate'


def undo_latest(state,ctx):
    """Dispatch the global Undo button without exposing staging renames."""
    intent=Path(state)/'.reclassify-undo-intent.json'
    if intent.exists():
        if intent.is_symlink():raise ValueError('Intent Undo redirecționat')
        name=json.loads(intent.read_text('utf-8')).get('plan','')
        if not re.fullmatch('reclassify-[0-9a-f]{32}.json',name):raise ValueError('Intent Undo invalid')
        return undo(Path(state)/name,state,ctx)
    with Journal(Path(state)/'journal.sqlite3') as journal:
        journal.reconcile(ctx)
        row=journal.db.execute("SELECT kind FROM operations WHERE state='confirmed' ORDER BY id DESC LIMIT 1").fetchone()
        if not row or not row[0].startswith('reclassify:'):return journal.undo(ctx)
        name=row[0].partition(':')[2]
        if not re.fullmatch('reclassify-[0-9a-f]{32}',name):raise ValueError('Identificator Undo invalid')
    return undo(Path(state)/(name+'.json'),state,ctx)

