"""Local synthetic workload for the owner's PC, not an automatic Netflix test."""
import json
import os
from pathlib import Path
import tempfile
from time import monotonic

from .converter import direct_directory,disk_guard
from .engine import ffmpeg
from .files import available,publish_file,verified_presence
from .jobs import Cancelled
from .media_health import verified_video
from .resources import available_memory,cpu_times,cpu_load

WIDTH,HEIGHT,FPS=1920,1080,30
DEFAULT_DURATION=20


class ResourceSamples:
    """Constant-memory measurements of aggregate system load during encoding."""
    def __init__(self):
        self.last=monotonic();self.cpu=cpu_times()
        self.min_memory=available_memory()
        self.cpu_sum=0.;self.cpu_peak=None;self.count=0

    def sample(self,force=False):
        now=monotonic()
        if not force and now-self.last<.5:return
        current=cpu_times()
        value=cpu_load(self.cpu,current)
        if value is not None:
            self.cpu_sum+=value;self.count+=1
            self.cpu_peak=value if self.cpu_peak is None else max(self.cpu_peak,value)
        self.cpu=current;self.last=now
        memory=available_memory()
        if memory is not None:
            self.min_memory=memory if self.min_memory is None else min(self.min_memory,memory)

    def report(self):
        return {'aggregate_cpu_samples':self.count,
                'aggregate_cpu_mean_pct':round(100*self.cpu_sum/self.count,2) if self.count else None,
                'aggregate_cpu_peak_pct':round(100*self.cpu_peak,2) if self.cpu_peak is not None else None,
                'min_available_physical_bytes':self.min_memory,
                'scope':'system-wide sampled load during encoding, not app-only CPU or peak RAM'}


def run_target_load(output,ctx,*,duration=DEFAULT_DURATION):
    """Generate and verify one bounded synthetic 1080p H264/AAC workload.

    No personal-media reads, network, browser automation, or foreground
    application inspection. User can observe normal PC use independently.
    """
    if type(duration) is not int or not 1<=duration<=60:
        raise ValueError('Durata fixture trebuie să fie între 1 și 60 secunde')
    ctx.check()
    output=Path(output).absolute();parent=direct_directory(output.parent)
    if verified_presence(output):raise FileExistsError(output)
    report={'schema':1,'ready':False,'scope':'local synthetic workload; not final PC acceptance',
            'profile':ctx.profile.name,'logical_cpus':os.cpu_count(),
            'width':WIDTH,'height':HEIGHT,'fps':FPS,'duration':duration,
            'expected_frames':FPS*duration,'requested_encode_threads':ctx.profile.threads,
            'status':'not-run','foreground_playback_measured':False}
    with tempfile.TemporaryDirectory(prefix='.mt-target-load-',dir=parent) as tmp:
        sample=Path(tmp)/'synthetic.mp4'
        try:
            space=disk_guard(Path(tmp));samples=ResourceSamples()
            ctx.progress(0,2,'Test sarcină Full HD · codare sintetică',force=True)
            start=monotonic()
            def guard():
                space();samples.sample()
            ffmpeg(['-xerror','-f','lavfi','-i',f'testsrc2=size={WIDTH}x{HEIGHT}:rate={FPS}',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                    '-t',str(duration),'-c:v','libx264','-preset','medium','-crf','20',
                    '-pix_fmt','yuv420p','-threads',str(report['requested_encode_threads']),
                    '-c:a','aac',sample],ctx,timeout=600,guard=guard)
            elapsed=monotonic()-start;samples.sample(force=True)
            report.update(encode_seconds=round(elapsed,3),
                          encode_realtime_ratio=round(duration/elapsed,3) if elapsed>0 else None,
                          resource_samples=samples.report(),bytes=sample.stat().st_size,
                          requested_threads_after_encode=ctx.profile.threads)
            ctx.progress(1,2,'Test sarcină Full HD · verificare decodare',force=True)
            verify_start=monotonic()
            meta=verified_video(sample,ctx)
            if (meta['width'],meta['height'],meta['decoded_frames'],len(meta['audio']))!=(WIDTH,HEIGHT,FPS*duration,1):
                raise ValueError('Rezultat Full HD diferit de fixture')
            report.update(status='pass',ready=True,decoded_frames=meta['decoded_frames'],
                          verify_seconds=round(monotonic()-verify_start,3))
        except Cancelled:raise
        except Exception as e:report.update(status='failed',error=str(e)[:1200])
    ctx.check()
    fd,temp=tempfile.mkstemp(prefix='.mt-target-report-',suffix='.json',dir=parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.flush();os.fsync(stream.fileno())
        ctx.check();publish_file(temp,output)
    finally:Path(temp).unlink(missing_ok=True)
    ctx.progress(2,2,'Test sarcină salvat',force=True)
    return report


def target_load_report(state,ctx):
    path=available(Path(state)/'target-load.json')
    result=run_target_load(path,ctx)
    return f"Test Full HD: {result['status']}; profil {result['profile']}; raport: {path}"
