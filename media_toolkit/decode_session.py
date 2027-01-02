"""One local input per job for short, seekable H.264 sampling windows."""
from time import monotonic


class Session:
    def __init__(self,path,ctx):
        self.container=None
        self.ctx=ctx
        import av
        try:
            self.container=av.open(str(path),options={'protocol_whitelist':'file,pipe'})
            self.video=self.container.streams.video[0]
            stream=self.video
            if (stream.codec_context.name!='h264' or stream.start_time!=0 or self.container.start_time!=0 or
                stream.width>3840 or stream.height>2160 or stream.average_rate and stream.average_rate>60 or
                stream.pix_fmt!='yuv420p' or len(self.container.streams.video)!=1 or
                not stream.average_rate or stream.average_rate!=stream.base_rate or
                not stream.frames or not stream.duration or
                abs(float(stream.duration*stream.time_base-stream.frames/stream.average_rate))>.001):
                raise ValueError('Flux variabil sau necunoscut')
            stream.thread_count=1
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.container is not None:
            self.container.close()
            self.container=None

    def frame(self,seconds,width,height):
        stream=self.video;target=round(seconds,6);deadline=monotonic()+45
        self.container.seek(int(target/stream.time_base),stream=stream)
        for frame in self.container.decode(stream):
            self.ctx.check()
            if monotonic()>deadline or frame.is_corrupt or frame.rotation or frame.pts is None:
                raise ValueError('Cadru nesigur')
            if frame.time+1e-8<target:continue
            if frame.interlaced_frame or frame.color_range not in (0,1) or frame.colorspace not in (1,2,5,6):
                raise ValueError('Conversie de culoare neconfirmată')
            return frame.reformat(width=width,height=height,format='rgb24',interpolation='AREA').to_ndarray().tobytes()
        raise ValueError('Cadru indisponibil')

    def read(self,start,length,rate,extras=()):
        import av
        stream=self.video
        deadline=monotonic()+120
        self.container.seek(int(start/stream.time_base),stream=stream)
        graphs={}
        for r in (rate,*extras):
            graph=av.filter.Graph()
            src=graph.add_buffer(template=stream)
            fps=graph.add('fps',str(r))
            resize=graph.add('scale','27:27:flags=area')
            fmt=graph.add('format','rgb24')
            sink=graph.add('buffersink')
            graph.link_nodes(src,fps,resize,fmt,sink)
            graph.configure()
            graphs[r]=(graph,src,sink,[])
        for frame in self.container.decode(stream):
            self.ctx.check()
            if monotonic()>deadline or frame.is_corrupt or frame.rotation or frame.pts is None:
                raise ValueError('Fereastră nesigură')
            if frame.time<start:continue
            frame.pts-=round(start/frame.time_base)
            for r,(_,src,sink,data) in graphs.items():
                if len(data)==r*length:continue
                src.push(frame)
                try:
                    while len(data)<r*length:
                        data.append(sink.pull().to_ndarray().tobytes())
                except BlockingIOError:pass
            if all(len(g[3])==r*length for r,g in graphs.items()):break
        if len(graphs[rate][3])!=rate*length:raise ValueError('Eșantion incomplet')
        return {r:b''.join(g[3]) for r,g in graphs.items() if len(g[3])==r*length}


class Throughput:
    """Compare completed sampled seconds per wall second after each warmup."""
    def __init__(self,now):
        self.level=2
        self.reset(now)

    def reset(self,now):
        self.start=now
        self.units=0
        self.best=0
        self.choice=self.level
        self.since=now
        self.rounds=0

    def observe(self,units):
        self.units+=units

    def choose(self,now,ceiling):
        if self.level>ceiling:
            self.level=ceiling
            self.reset(now)
        if now-self.start>=180:
            self.level=2
            self.reset(now)
        if self.rounds<4 and self.units and now-self.since>=12:
            throughput=self.units/(now-self.since)
            if throughput>self.best*1.05:
                self.best=throughput
                self.choice=self.level
            self.rounds+=1
            self.level=min(ceiling,self.level+2) if self.level<ceiling else self.choice
            if self.level==self.choice and self.rounds>1:self.rounds=4
            self.since=now
            self.units=0
        return self.level
