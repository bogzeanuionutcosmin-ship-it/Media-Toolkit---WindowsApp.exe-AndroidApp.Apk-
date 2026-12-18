"""Sample Windows performance counters outside Tk."""
import ctypes as c
from threading import Event, Thread
from .resources import cpu_times, cpu_load, available_memory


class Value(c.Structure):
    _fields_=[('status',c.c_uint32),('number',c.c_double)]


class Meter:
    def __init__(self):
        self.text='CPU …  RAM …  GPU …  HDD …'
        self.stop=Event()
        Thread(target=self.run,daemon=True).start()

    def run(self):
        pdh=c.windll.pdh
        query=c.c_void_p()
        counters=[]
        total=c.c_ulonglong()
        c.windll.kernel32.GetPhysicallyInstalledSystemMemory(c.byref(total))
        previous=cpu_times()
        try:
            if not pdh.PdhOpenQueryW(None,0,c.byref(query)):
                for path in (r'\GPU Engine(*)\Utilization Percentage',r'\PhysicalDisk(_Total)\% Idle Time'):
                    h=c.c_void_p()
                    pdh.PdhAddEnglishCounterW(query,path,0,c.byref(h))
                    counters.append(h)
                pdh.PdhCollectQueryData(query)
            while not self.stop.wait(2):
                current=cpu_times()
                load=cpu_load(previous,current)
                previous=current
                free=available_memory()
                ram=100*(1-free/(1024*total.value)) if free and total.value else None
                gpu=disk=None
                if query.value and not pdh.PdhCollectQueryData(query):
                    v=Value()
                    if counters[1].value and not pdh.PdhGetFormattedCounterValue(counters[1],512,None,c.byref(v)) and v.status<2:
                        disk=100-v.number
                    if counters[0].value:
                        gpu=peak(pdh,counters[0])
                def fmt(n):
                    return '—' if n is None else f'{min(100,max(0,n)):.0f}%'
                self.text=f'CPU {fmt(load*100 if load is not None else None)}  RAM {fmt(ram)}  GPU {fmt(gpu)}  HDD {fmt(disk)}'
        finally:
            if query.value:pdh.PdhCloseQuery(query)


class Item(c.Structure):
    _fields_=[('name',c.c_wchar_p),('value',Value)]


def peak(pdh,handle):
    size,count=c.c_ulong(),c.c_ulong()
    args=(handle,512,c.byref(size),c.byref(count))
    pdh.PdhGetFormattedCounterArrayW(*args,None)
    if not 0<size.value<4194304:return None
    buf=c.create_string_buffer(size.value)
    if pdh.PdhGetFormattedCounterArrayW(*args,buf):return None
    engines={}
    for i in (Item*count.value).from_buffer(buf):
        if i.value.status<2:
            k=i.name.partition('_luid_')[2]
            engines[k]=engines.get(k,0)+i.value.number
    return max(engines.values(),default=None)
