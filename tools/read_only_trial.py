import os,sys,time,json
from pathlib import Path
from media_toolkit import live_scan as mod
from media_toolkit.jobs import PROFILES
from test_core import context
from collections import Counter
root=Path(sys.argv[1]).resolve(strict=True)
state=Path(os.environ['LOCALAPPDATA'])/'MediaToolkit'
def forbid(*args,**kw):raise AssertionError('read only')
mod.Journal=forbid
mod.Groups.pair=forbid
ctx=context()
ctx.preview_only=True
ctx.profile=PROFILES['Maxim']
start=time.monotonic()
last=0
def publish(done,total,msg):
    global last
    now=time.monotonic()
    if now-last>=20 or done==total:
        last=now
        if ' · Duplicate ' in msg:print(round(now-start),done,total,msg,flush=True)
ctx._publish=publish
print(mod.scan(root,state,'video','Parțială','Rapid',lambda:0,ctx),time.monotonic()-start,flush=True)
