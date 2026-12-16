"""First complete vertical slice: File Analyzer (format/resolution/duration/FPS)."""
from pathlib import Path
import csv
import math
import os
import tempfile
from .catalog import Catalog
from .engine import probe, MediaError
from .files import Journal, available, identity
from .formats import detect_format
from .media_health import structural_damage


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
        if d is None or not math.isfinite(d) or d<=0: return None
        return '0-1 minut' if d<=60 else '1-5 minute' if d<=300 else '5-10 minute' if d<=600 else '+10 minute'
    if mode=='FPS':
        return f"{meta['fps']:.3f}".rstrip('0').rstrip('.')+' FPS' if meta['fps'] and math.isfinite(meta['fps']) and meta['fps']>0 else None
    raise ValueError('Mod necunoscut')


def _csv_value(value):
    # Avoid interpreting file names or decoder diagnostics as formulas in Excel.
    if isinstance(value,str) and (value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n'))):
        return "'"+value
    return value


def analyze(root, state, mode, recursive, ctx):
    root=Path(root).absolute();state=Path(state)
    if mode not in ('Format','Durată','FPS','Rezoluție'): raise ValueError('Mod necunoscut')
    moved=skipped=failed=corrupt=damaged=scan_errors=0
    state.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='analyzer-',suffix='.csv',dir=state)
    # Stream results to disk; no per-file list in RAM. The journal remains
    # authoritative for Undo, including when a report is incomplete.
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        def record(*values):
            writer.writerow([_csv_value(v) for v in values])
        record('sursă','destinație','mod','categorie','stare','detalii','operațiune Undo')
        stream.flush()
        try:
            with Journal(state/'journal.sqlite3') as journal, Catalog(state) as index:
                n=index.scan(root,ctx,recursive)
                for path,error in index.db.execute('SELECT path,error FROM errors'):
                    ctx.check();record(path,'',mode,'','scan-error',error,'');scan_errors+=1
                for i,row in enumerate(index.rows(),1):
                    ctx.check(); _,p,size,mtime,_,_=row; src=Path(p)
                    label='';destination='';operation=None
                    try:
                        ident=identity(src)
                        if ident[2:]!=[size,mtime]: raise ValueError('Fișier schimbat după scanare')
                        damage=structural_damage(src,ident) if row[4]=='video' and size else None
                        if size==0 or damage:
                            kind='corrupt-confirmed' if damage else 'corrupt-empty'
                            label='Corupte';dest=root/label/src.name
                            if src!=dest:
                                dest=available(dest);destination=str(dest)
                                operation=journal.move(src,dest,ctx,kind=kind,expected=ident)
                            else:destination=str(src)
                            if damage:damaged+=1
                            else:corrupt+=1
                            status=kind;detail=damage or 'Fișier gol confirmat'
                        else:
                            label=category(row,mode,ctx)
                            if not label:
                                skipped+=1;status='skipped';detail='Categorie indisponibilă sau neaplicabilă'
                            else:
                                dest=root/label/src.name
                                if src!=dest:
                                    dest=available(dest);destination=str(dest)
                                    operation=journal.move(src,dest,ctx,expected=ident)
                                    moved+=1;status='moved';detail=''
                                else:
                                    skipped+=1;status='skipped';detail='Deja în categorie';destination=str(src)
                    except (OSError,ValueError,MediaError) as e:
                        failed+=1;status='error';detail=str(e)
                    record(p,destination,mode,label or '',status,detail,operation if operation is not None else '')
                    if i%ctx.profile.scan_batch==0:stream.flush()
                    ctx.progress(i,n,f'Mutate: {moved} · omise: {skipped} · erori: {failed} · corupte: {corrupt+damaged}')
            record('','',mode,'','completed',f'Mutate: {moved}; omise: {skipped}; corupte: {corrupt+damaged}; erori: {failed+scan_errors}','')
        except Exception as e:
            record('','',mode,'','incomplete',str(e),'')
            raise
    return f'Mutate: {moved}; omise: {skipped}; corupte (goale): {corrupt}; structurale: {damaged}; erori: {failed+scan_errors}. Undo disponibil. Raport CSV: {name}'
