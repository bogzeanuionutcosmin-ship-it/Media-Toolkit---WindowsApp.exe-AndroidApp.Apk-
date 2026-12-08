"""First complete vertical slice: File Analyzer (format/resolution/duration/FPS)."""
from pathlib import Path
from .catalog import Catalog
from .engine import probe, MediaError
from .files import Journal, available, identity, route_empty_media
from .formats import detect_format


def category(row, mode, ctx):
    _,path,_,_,kind,ext = row
    if mode=='Format':
        return detect_format(path,ctx)
    if mode in ('Durată','FPS') and kind!='video': return None
    meta=probe(path,ctx)
    if mode=='Rezoluție':
        return f"{meta['width']}x{meta['height']}" if meta['width'] and meta['height'] else None
    if mode=='Durată':
        d=meta['duration']
        if d is None or d<0: return None
        return '0-1 minut' if d<=60 else '1-5 minute' if d<=300 else '5-10 minute' if d<=600 else '+10 minute'
    if mode=='FPS':
        return f"{meta['fps']:.3f}".rstrip('0').rstrip('.')+' FPS' if meta['fps'] and meta['fps']>0 else None
    raise ValueError('Mod necunoscut')


def analyze(root, state, mode, recursive, ctx):
    root=Path(root).absolute()
    if mode not in ('Format','Durată','FPS','Rezoluție'): raise ValueError('Mod necunoscut')
    moved=skipped=failed=corrupt=0
    with Journal(state/'journal.sqlite3') as journal, Catalog(state) as index:
        n=index.scan(root,ctx,recursive)
        for i,row in enumerate(index.rows(),1):
            ctx.check(); _,p,size,mtime,_,_=row; src=Path(p)
            try:
                ident=identity(src)
                if ident[2:]!=[size,mtime]: raise ValueError('Fișier schimbat după scanare')
                if size==0 and route_empty_media(src,root,journal,ctx,ident):
                    corrupt+=1;ctx.progress(i,n,f'Corupte (goale): {corrupt}');continue
                label=category(row,mode,ctx)
                if not label: skipped+=1
                else:
                    dest=root/label/src.name
                    if src!=dest:
                        journal.move(src,available(dest),ctx,expected=ident); moved+=1
                    else: skipped+=1
            except (OSError,ValueError,MediaError) as e:
                failed+=1
                index.db.execute('INSERT INTO errors VALUES(?,?)',(p,str(e)))
            ctx.progress(i,n,f'Mutate: {moved} · omise: {skipped} · erori: {failed}')
        scan_errors=index.db.execute('SELECT COUNT(*) FROM errors').fetchone()[0]-failed
    return f'Mutate: {moved}; omise: {skipped}; corupte (goale): {corrupt}; erori: {failed+scan_errors}. Undo disponibil.'
