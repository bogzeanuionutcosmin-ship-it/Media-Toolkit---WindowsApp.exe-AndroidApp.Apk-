"""Read-only comparison of explicitly supplied local videos. No Journal or renaming."""
import json,sys,time
from pathlib import Path
from media_toolkit.files import identity
from media_toolkit.live_scan import Entry,video_labels
from media_toolkit.quality_metadata import metadata
from media_toolkit.jobs import Context,PROFILES
from threading import Event
ctx=Context(Event(),lambda *_:None,PROFILES['Maxim'])
ctx.quality_cache=Path.home()/'AppData/Local/MediaToolkit/quality-v4'
items=[];meta=[]
started=time.monotonic()
for arg in sys.argv[1:]:
    path=Path(arg).resolve(strict=True)
    before=identity(path)
    m=metadata(path,ctx);meta.append(m)
    items.append(Entry(path,before,None,(m['duration'],m['video']['width']*m['video']['height'],m['fps'] or 0,m['bitrate'] or 0)))
labels=video_labels(items,ctx)
assert all(identity(e.path)==e.before for e in items)
print(json.dumps(dict(seconds=time.monotonic()-started,items=[
    dict(name=e.path.name,label=label,duration=m['duration'],fps=m['fps'],bitrate=m['bitrate'],
        score=getattr(e,'quality_score',None),metrics=getattr(e,'quality_metrics',{}),
        confidence=getattr(e,'quality_confidence','unknown'))
    for e,label,m in zip(items,labels,meta)]),ensure_ascii=False,indent=2))

