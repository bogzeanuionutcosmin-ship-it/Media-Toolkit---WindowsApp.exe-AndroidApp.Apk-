"""Exact duplicate stage. Probable matching is a separate, not-yet-complete gate."""
from pathlib import Path
import re
import os
from .catalog import Catalog
from .files import Journal, digest, identity, available, route_empty_media


def letters(index):
    n=index+1; result=''
    while n:
        n,rem=divmod(n-1,26); result=chr(97+rem)+result
    return result


def existing_number(index, root, prefix, ctx):
    number=0
    rx=re.compile(rf'^{prefix}(\d+)(?:_|\.|$)',re.IGNORECASE)
    def consider(name):
        nonlocal number
        hit=rx.match(name)
        if hit:
            number=max(number,int(hit.group(1)))
    for (path,) in index.db.execute('SELECT path FROM media'):
        ctx.check();consider(Path(path).name)
    for folder in (root,root/'Duplicate exacte',root/'Duplicate probabile',root/'Corupte'):
        if folder.is_dir() and not folder.is_symlink() and not (hasattr(os.path,'isjunction') and os.path.isjunction(folder)):
            with os.scandir(folder) as stream:
                for entry in stream:
                    ctx.check();consider(entry.name)
    return number


def exact_duplicates(root,state,kind,recursive,ctx):
    root=Path(root).absolute(); prefix='Video' if kind=='video' else 'Foto'
    matches=groups=failed=corrupt=0
    destination=root/'Duplicate exacte'
    with Catalog(state) as index,Journal(state/'journal.sqlite3') as journal:
        total=index.scan(root,ctx,recursive,kind)
        number=existing_number(index,root,prefix,ctx)
        # Only sizes appearing more than once can contain identical byte streams.
        index.db.execute('CREATE TEMP TABLE candidates AS SELECT size FROM media GROUP BY size HAVING COUNT(*)>1')
        index.db.execute('CREATE INDEX temp.candidate_size ON candidates(size)')
        index.db.execute('CREATE TABLE identities(id INTEGER PRIMARY KEY, dev TEXT, inode TEXT)')
        for i,row in enumerate(index.rows(kind),1):
            ctx.check(); item,path,size,mtime,_,_=row
            if size==0:
                try:
                    if route_empty_media(path,root,journal,ctx):corrupt+=1
                except (OSError,ValueError):failed+=1
                continue
            if not index.db.execute('SELECT 1 FROM candidates WHERE size=?',(size,)).fetchone():continue
            try:
                before=identity(path)
                if before[2:]!=[size,mtime]: raise ValueError('Fișier schimbat')
                h=digest(path,ctx)
                if identity(path)!=before:raise ValueError('Fișier schimbat în timpul citirii')
                index.db.execute('UPDATE media SET digest=? WHERE id=?',(h,item))
                index.db.execute('INSERT INTO identities VALUES(?,?,?)',(item,str(before[0]),str(before[1])))
            except (OSError,ValueError): failed+=1
            if i%ctx.profile.scan_batch==0:index.db.commit()
            ctx.progress(i,total,f'Calcul hash · erori: {failed}')
        index.db.commit()
        index.db.execute('CREATE TEMP TABLE duplicate_groups AS SELECT size,digest,MIN(id) AS first_id FROM media WHERE digest IS NOT NULL GROUP BY size,digest HAVING COUNT(*)>1')
        index.db.execute('CREATE INDEX temp.group_order ON duplicate_groups(first_id)')
        last=0
        while True:
            group=index.db.execute('SELECT size,digest,first_id FROM duplicate_groups WHERE first_id>? ORDER BY first_id LIMIT 1',(last,)).fetchone()
            if not group:break
            size,h,last=group; groups+=1
            # Reserve a group identifier not already represented on disk. A prefix collision
            # is avoided by a new number, not by clobbering older results.
            number+=1
            destination.mkdir(exist_ok=True)
            # Path uniqueness is enforced by journal, even if an external program races.
            k=0
            for row in index.db.execute('SELECT m.id,m.path,m.mtime,m.ext,i.dev,i.inode FROM media m JOIN identities i ON i.id=m.id WHERE m.size=? AND m.digest=? ORDER BY m.id',(size,h)):
                ctx.check(); _,path,mtime,ext,dev,inode=row
                try:
                    src=Path(path); expected=[int(dev),int(inode),size,mtime]
                    if letters(k)=='ab':k+=1
                    name=f'{prefix}{number}_{letters(k)}{ext}'; dest=available(destination/name)
                    journal.move(src,dest,ctx,expected=expected); matches+=1; k+=1
                except (OSError,ValueError):failed+=1
                ctx.progress(matches,total,f'Grupuri exacte: {groups}; mutate: {matches}; erori: {failed}')
    return f'Etapă exactă: {groups} grupuri; {matches} fișiere mutate; {corrupt} fișiere goale în Corupte; {failed} erori. Unice și probabile nemodificate.'
