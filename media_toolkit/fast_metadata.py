"""Bounded ISO BMFF movie and video headers for duplicate scans."""
import os
from threading import BoundedSemaphore
from .engine import probe,MediaError

headers=BoundedSemaphore(2)


def read_mp4(path,ctx):
    if path.suffix.lower() not in ('.mp4','.mov','.m4v','.3gp','.3gpp','.qt'):return None
    with path.open('rb',buffering=65536) as src:
        remaining=256
        def read(pos,length):
            src.seek(pos)
            data=src.read(length)
            if len(data)!=length:raise ValueError('Antet incomplet')
            return data

        def boxes(start,end):
            nonlocal remaining
            while start<end:
                ctx.check()
                remaining-=1
                if remaining<0:raise ValueError('Prea multe blocuri')
                header=read(start,8)
                size=int.from_bytes(header[:4],'big')
                offset=8
                if size==1:
                    size=int.from_bytes(read(start+8,8),'big')
                    offset=16
                if size<offset or start+size>end:raise ValueError('Bloc invalid')
                yield header[4:],(start+offset,start+size)
                start+=size

        def field(box,pos,n):
            start,end=box
            if start+pos+n>end:raise ValueError('Câmp incomplet')
            return int.from_bytes(read(start+pos,n),'big')

        top={}
        for tag,bounds in boxes(0,os.fstat(src.fileno()).st_size):
            top[tag]=bounds
            if b'moov' in top and b'mdat' in top:break
        if b'mdat' not in top:return None
        movie=list(boxes(*top[b'moov']))
        fragmented=b'moof' in top and b'mvex' in dict(movie)
        mvhd=dict(movie)[b'mvhd']
        version=field(mvhd,0,1)
        if version>1:return None
        offset=12+8*version
        duration=field(mvhd,offset+4,4+4*version)/field(mvhd,offset,4)
        if not 0<duration<=604800:return None
        for tag,track in movie:
            if tag!=b'trak':continue
            children=dict(boxes(*track))
            media=dict(boxes(*children[b'mdia']))
            if field(media[b'hdlr'],8,4)!=int.from_bytes(b'vide','big'):continue
            info=dict(boxes(*media[b'minf']))
            table=dict(boxes(*info[b'stbl']))
            desc=table[b'stsd']
            width,height=field(desc,40,2),field(desc,42,2)
            count=field(table[b'stsz'],8,4)
            if fragmented and not count and width and height:
                # The initialization segment can declare the full duration even
                # when the sample counts are stored separately in each fragment.
                return dict(width=width,height=height,duration=duration,fps=None)
            if not width or not height or count<2 or count/duration>500:return None
            return dict(width=width,height=height,duration=duration,fps=count/duration)


def video_info(path,ctx,probes,update):
    while not headers.acquire(timeout=.2):ctx.check()
    try:
        update(10,'antet local')
        try:
            meta=read_mp4(path,ctx)
            if meta:return meta
        except (OSError,ValueError,KeyError,ZeroDivisionError):
            ctx.check()
    finally:headers.release()
    update(10,'aștept FFprobe')
    while not probes.acquire(timeout=.2):ctx.check()
    try:
        update(10,'FFprobe')
        try:
            meta=probe(path,ctx,quick=True)
            if not meta['duration']:raise MediaError('Durată necunoscută')
            return meta
        except MediaError as exc:
            update(10,'reîncerc metadatele · '+str(exc)[:65])
            return probe(path,ctx,timeout=120)
    finally:probes.release()
