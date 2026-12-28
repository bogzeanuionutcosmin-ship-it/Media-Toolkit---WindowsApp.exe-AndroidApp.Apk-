"""Read-only, paginated inspection of saved duplicate plans."""
from contextlib import contextmanager
import math
import os
from pathlib import Path
import re
import sqlite3

from .engine import ffmpeg, probe, MediaError
from .files import identity, digest
from .jobs import Cancelled

PAGE_SIZE=50
WIDTH,HEIGHT=260,150
HEADER=f'P6\n{WIDTH} {HEIGHT}\n255\n'.encode('ascii')


def direct(path):
    path=Path(path).absolute()
    for part in (path,*path.parents):
        if part.is_symlink() or (hasattr(os.path,'isjunction') and os.path.isjunction(part)):
            raise ValueError('Cale redirecționată; verificare refuzată')
    return path


@contextmanager
def open_review(plan,state,ctx):
    ctx.check()
    plan=direct(plan);state=direct(state)
    if (plan.parent!=state or not plan.name.startswith('duplicate-plan-')
        or plan.suffix!='.sqlite3' or not plan.is_file()):
        raise ValueError('Alege un plan din directorul de stare Media Toolkit')
    db=sqlite3.connect(plan.as_uri()+'?mode=ro',uri=True,timeout=.2)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA cache_size=-2048')
        db.set_progress_handler(lambda:int(ctx.cancel.is_set()),1000)
        db.execute('BEGIN')
        info=dict(db.execute("SELECT key,value FROM run WHERE key IN ('status','root','kind','content_validation')"))
        if info.get('status') not in ('ready','finished') or info.get('kind') not in ('video','photo'):
            raise ValueError('Plan incomplet sau în curs de aplicare')
        if not Path(info.get('root','')).is_absolute():
            raise ValueError('Sursă de plan invalidă')
        yield db,info
    except sqlite3.Error:
        ctx.check()
        raise
    finally:
        db.close()


def page(plan,state,ctx,*,weak=True,cursor=None,previous=False):
    """Keyset pagination, bounded rows and no COUNT(*) over candidate table."""
    if cursor is not None and (type(cursor) is not int or cursor<1):
        raise ValueError('Pagină invalidă')
    if previous and cursor is None:raise ValueError('Pagină anterioară invalidă')
    with open_review(plan,state,ctx) as (db,info):
        where=['strong=0'] if weak else []
        params=[]
        if cursor is not None:
            where.append('rowid<?' if previous else 'rowid>?');params.append(cursor)
        sql='SELECT rowid,source,candidate,strong,evidence FROM candidates'
        if where:sql+=' WHERE '+' AND '.join(where)
        sql+=' ORDER BY rowid '+('DESC' if previous else 'ASC')+' LIMIT ?'
        rows=db.execute(sql,(*params,PAGE_SIZE+1)).fetchall()
        extra=len(rows)>PAGE_SIZE;rows=rows[:PAGE_SIZE]
        if previous:rows.reverse()
        ctx.check()
        return {'rows':rows,'previous':extra if previous else cursor is not None,
                'next':cursor is not None if previous else extra,'kind':info['kind']}


def _media(db,info,original,ctx,seconds):
    if info.get('content_validation')!='sha256-v1':
        raise ValueError('Plan vechi; repetă analiza pentru previzualizare verificată')
    rows=db.execute('SELECT src,dst,status,content_hash FROM moves WHERE src=? LIMIT 2',(original,)).fetchall()
    if len(rows)!=1:raise ValueError('Exemplar absent sau ambiguu în plan')
    src,dst,status,expected=rows[0]
    if status not in ('held','planned','unchanged','moved'):
        raise ValueError('Stare exemplar necunoscută')
    if not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):
        raise ValueError('Hash de conținut indisponibil')
    root=direct(info['root']);p=Path(dst if status=='moved' else src)
    if not p.is_absolute():raise ValueError('Cale invalidă')
    p=direct(p).resolve(strict=True)
    if not p.is_relative_to(root.resolve(strict=True)) or not p.is_file():
        raise ValueError('Exemplar în afara sursei')
    before=identity(p)
    if digest(p,ctx)!=expected or identity(p)!=before:
        raise ValueError('Conținut schimbat după analiză; repetă scanarea')
    position=0.
    if info['kind']=='video':
        meta=probe(p,ctx)
        duration=float(meta.get('duration') or 0)
        fps=float(meta.get('fps') or 0)
        if not math.isfinite(duration) or duration<=0:raise ValueError('Durată necunoscută')
        if not math.isfinite(fps) or fps<=0:fps=20.
        position=min(seconds,max(0.,duration-1/fps))
    seek=['-ss',f'{position:.6f}'] if position else []
    raw=ffmpeg([*seek,'-i',p,'-map','0:V:0' if info['kind']=='video' else '0:v:0','-frames:v','1','-an','-sn','-dn','-vf',
        f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2',
        '-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-'],ctx,timeout=20)
    if len(raw)!=WIDTH*HEIGHT*3 or identity(p)!=before:
        raise MediaError('Previzualizare incompletă sau fișier schimbat')
    return {'path':str(p),'position':position,'image':HEADER+raw,'error':''}


def preview_pair(plan,state,row,seconds,ctx):
    seconds=float(seconds)
    if not math.isfinite(seconds) or seconds<0:raise ValueError('Poziție invalidă')
    with open_review(plan,state,ctx) as (db,info):
        current=db.execute('SELECT rowid,source,candidate,strong,evidence FROM candidates WHERE rowid=?',
                           (row[0],)).fetchone()
        if current!=tuple(row):raise ValueError('Pereche schimbată; reîncarcă pagina')
        result=[]
        shift=re.fullmatch(r'manual:fragment:decalaj ([+-]\d{1,8}\.\d)s',current[4] or '')
        offset=float(shift[1]) if shift else 0.
        times=re.fullmatch(r'manual:fragment:(\d{1,9}\.\d)s / (\d{1,9}\.\d)s',current[4] or '')
        starts=tuple(map(float,times.groups())) if times else (max(0.,-offset),max(0.,offset))
        for original,delta in zip(current[1:3],starts):
            ctx.check()
            try:result.append(_media(db,info,original,ctx,seconds+delta))
            except Cancelled:raise
            except (OSError,ValueError,TypeError,MediaError) as e:
                result.append({'path':original,'position':0.,'image':None,'error':str(e)[:300]})
        return result
