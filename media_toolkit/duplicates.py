"""Exact duplicate stage with bounded whole-family SHA-256 preflight."""
from pathlib import Path
import re
import os
from .catalog import Catalog
from .files import Journal, digest, identity, available, route_empty_media, direct_directory_identity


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
    for folder in (root,root/'Duplicate exacte',root/'Duplicate probabile',root/'Duplicate posibile',root/'Corupte'):
        if folder.is_dir() and not folder.is_symlink() and not (hasattr(os.path,'isjunction') and os.path.isjunction(folder)):
            with os.scandir(folder) as stream:
                for entry in stream:
                    ctx.check();consider(entry.name)
    return number


def exact_duplicates(root,state,kind,recursive,ctx):
    root=Path(root).absolute(); prefix='Video' if kind=='video' else 'Foto'
    matches=groups=failed=corrupt=held_groups=partial_groups=0
    direct_directory_identity(root)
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
        index.db.execute('CREATE TEMP TABLE duplicate_groups AS SELECT size,digest,MIN(id) AS first_id,COUNT(*) AS members FROM media WHERE digest IS NOT NULL GROUP BY size,digest HAVING COUNT(*)>1')
        index.db.execute('CREATE INDEX temp.group_order ON duplicate_groups(first_id)')
        last=0
        while True:
            group=index.db.execute('SELECT size,digest,first_id,members FROM duplicate_groups WHERE first_id>? ORDER BY first_id LIMIT 1',(last,)).fetchone()
            if not group:break
            size,h,last,members=group; groups+=1
            query=('SELECT m.id,m.path,m.mtime,m.ext,i.dev,i.inode FROM media m '
                   'JOIN identities i ON i.id=m.id WHERE m.size=? AND m.digest=? ORDER BY m.id')
            # Stream a second complete content check for every member before
            # moving any member. No group-sized Python allocation.
            checked=0
            try:
                for _,path,mtime,ext,dev,inode in index.db.execute(query,(size,h)):
                    ctx.check()
                    expected=[int(dev),int(inode),size,mtime]
                    direct_directory_identity(Path(path).parent)
                    if identity(path)!=expected or digest(path,ctx)!=h or identity(path)!=expected:
                        raise ValueError('Conținut schimbat după identificarea grupului')
                    checked+=1
                if checked!=members:
                    raise ValueError('Inventar grup incomplet')
                if destination.exists() or destination.is_symlink():
                    direct_directory_identity(destination)
                else:
                    destination.mkdir()
                    direct_directory_identity(destination)
            except (OSError,ValueError):
                held_groups+=1;failed+=members
                ctx.progress(matches,total,f'Grup exact păstrat · erori: {failed}')
                continue
            # A new group number, no overwrite. A race after preflight can
            # still interrupt a group: stop its remaining moves, retain Undo.
            number+=1
            k=0
            for _,path,mtime,ext,dev,inode in index.db.execute(query,(size,h)):
                ctx.check()
                try:
                    src=Path(path);expected=[int(dev),int(inode),size,mtime]
                    direct_directory_identity(src.parent)
                    direct_directory_identity(destination)
                    suffix=letters(k)
                    if suffix=='ab':
                        k+=1;suffix=letters(k)
                    name=f'{prefix}{number}_{suffix}{ext}'
                    dest=available(destination/name)
                    journal.move(src,dest,ctx,expected=expected)
                    matches+=1;k+=1
                except (OSError,ValueError):
                    # Some moves may already have succeeded. Do not retry
                    # an uncertain journal operation or continue this group.
                    completed=index.db.execute(
                        'SELECT COUNT(*) FROM media WHERE size=? AND digest=? AND handled=1',(size,h)
                    ).fetchone()[0]
                    failed+=members-completed
                    if completed:partial_groups+=1
                    else:held_groups+=1
                    break
                index.db.execute('UPDATE media SET handled=1 WHERE path=?',(path,))
                ctx.progress(matches,total,f'Grupuri exacte: {groups}; mutate: {matches}; erori: {failed}')
    return (f'Etapă exactă: {groups} grupuri; {matches} fișiere mutate; {corrupt} fișiere goale în Corupte; '
            f'{failed} erori. Grupuri păstrate: {held_groups}; grupuri parțiale: {partial_groups}. Unice și probabile nemodificate.')
