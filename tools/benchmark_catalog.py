"""Synthetic inventory-only benchmark; does not decode media or touch user files."""
import argparse
from pathlib import Path
import sys
import tempfile
import threading
import time
import tracemalloc
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from media_toolkit.catalog import Catalog
from media_toolkit.jobs import Context, PROFILES

def main():
    p=argparse.ArgumentParser();p.add_argument('--count',type=int,default=25000);args=p.parse_args()
    if not 1<=args.count<=1000000:p.error('count must be 1..1,000,000')
    with tempfile.TemporaryDirectory() as d:
        base=Path(d);root=base/'files';root.mkdir()
        for i in range(args.count):(root/f'video{i}.mp4').touch()
        ctx=Context(threading.Event(),lambda *_:None,PROFILES['Echilibrat']);tracemalloc.start();begin=time.monotonic()
        with Catalog(base/'state') as c:
            count=c.scan(root,ctx);rows=sum(1 for _ in c.rows());elapsed=time.monotonic()-begin;_,peak=tracemalloc.get_traced_memory()
        tracemalloc.stop();print(f'count={count}, rows={rows}, elapsed={elapsed:.3f}s, python_peak={peak/1048576:.3f} MiB')
        if count!=args.count or rows!=count:raise SystemExit(1)

if __name__=='__main__':main()
