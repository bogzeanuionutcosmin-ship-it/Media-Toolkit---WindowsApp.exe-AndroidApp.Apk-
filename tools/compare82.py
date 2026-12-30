from pathlib import Path
from time import perf_counter
import av,sys,subprocess
from media_toolkit.engine import ffmpeg
from test_core import context
from media_toolkit.visual_transforms import sample

def decode(path,parts,rate):
    with av.open(str(path),options={'protocol_whitelist':'file,pipe'}) as container:
        stream=container.streams.video[0]
        stream.thread_count=1
        for start,length in parts:
            container.seek(int(start/stream.time_base),stream=stream)
            graph=av.filter.Graph()
            src=graph.add_buffer(template=stream)
            fps=graph.add('fps',str(rate))
            resize=graph.add('scale','27:27:flags=area')
            fmt=graph.add('format','rgb24')
            out=graph.add('buffersink')
            graph.link_nodes(src,fps,resize,fmt,out)
            graph.configure()
            data=[]
            for frame in container.decode(stream):
                if frame.time<start:continue
                frame.pts-=round(start/frame.time_base)
                src.push(frame)
                try:
                    while len(data)<rate*length:
                        data.append(out.pull().to_ndarray().tobytes())
                except BlockingIOError:pass
                if len(data)>=rate*length:break
            yield b''.join(data)

def trial(path):
    ctx=context()
    parts=[(0,8),(13,6),(25,6)]
    for rate in (1,2,4):
        t=perf_counter()
        ref=[ffmpeg(['-ss',str(start),'-i',path,'-map','0:V:0','-t',str(length),
            '-vf',f'fps={rate},scale=27:27:flags=area,format=rgb24','-an','-threads','1',
            '-f','rawvideo','-'],ctx,timeout=60) for start,length in parts]
        mid=perf_counter()
        candidate=list(decode(path,parts,rate))
        end=perf_counter()
        print(rate,round(mid-t,3),round(end-mid,3),[sum(x!=y for x,y in zip(a,b)) for a,b in zip(ref,candidate)],list(map(len,candidate)),flush=True)
        for group in (ref,candidate):
            print(sum(sample(0,raw[i:i+2187]) is not None for raw in group for i in range(0,len(raw),2187)),flush=True)
if __name__=='__main__':trial(Path(sys.argv[1]))
