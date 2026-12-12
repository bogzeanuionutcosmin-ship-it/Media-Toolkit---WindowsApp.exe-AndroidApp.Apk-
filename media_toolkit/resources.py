"""Conservative CPU budget and scoped Windows background scheduling.

The OS scheduler can yield to foreground work. This is not a hard CPU limit,
a Netflix detector, or proof of responsive playback on a particular PC.
"""
from contextlib import contextmanager
import ctypes
import os

MIB = 1024 * 1024


def available_memory():
    """Available physical memory, or None when the platform cannot report it."""
    try:
        if os.name == 'nt':
            class Memory(ctypes.Structure):
                _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong),
                            *[(n, ctypes.c_uint64) for n in
                              ('total','available','page_total','page_available',
                               'virtual_total','virtual_available','extended')]]
            data = Memory()
            data.length = ctypes.sizeof(data)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)):
                return int(data.available)
        elif hasattr(os, 'sysconf'):
            return os.sysconf('SC_AVPHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    except (OSError, ValueError, AttributeError):
        pass
    return None


def thread_budget(name, logical_cpus=None, memory_bytes=None):
    """Select a starting thread request; never change media analysis depth."""
    cpus = max(1, int(logical_cpus or 1))
    # Keep one logical CPU worth of headroom where possible. Encoder thread
    # requests do not constrain every internal codec/filter worker.
    if name == 'Economic':
        threads = 1
    elif name == 'Echilibrat':
        threads = min(8, max(1, cpus * 3 // 4), max(1, cpus - 1))
    elif name == 'Maxim':
        threads = min(16, max(1, cpus * 9 // 10), max(1, cpus - 1))
    else:
        raise ValueError('Profil invalid')
    if memory_bytes is not None:
        if memory_bytes < 1024 * MIB:
            threads = 1
        elif memory_bytes < 2048 * MIB:
            threads = min(threads, 2)
    return threads


@contextmanager
def background_worker():
    """Lower only this Windows worker thread's CPU/I/O/memory scheduling.

    Never set background mode on the GUI/main thread or the whole app.
    FFmpeg processes retain their separately configured below-normal priority.
    Unsupported Windows APIs fall back to normal scheduling.
    """
    kernel = handle = None
    enabled = False
    if os.name == 'nt':
        try:
            from ctypes import wintypes
            kernel = ctypes.windll.kernel32
            kernel.GetCurrentThread.argtypes = []
            kernel.GetCurrentThread.restype = wintypes.HANDLE
            kernel.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
            kernel.SetThreadPriority.restype = wintypes.BOOL
            handle = kernel.GetCurrentThread()
            enabled = bool(kernel.SetThreadPriority(handle, 0x00010000))
        except (OSError, AttributeError):
            enabled = False
    try:
        yield enabled
    finally:
        if enabled:
            try:
                kernel.SetThreadPriority(handle, 0x00020000)
            except (OSError, AttributeError):
                pass


def cpu_times():
    """Aggregate Windows idle/total scheduling ticks, or None if unavailable."""
    if os.name != 'nt':
        return None
    try:
        from ctypes import wintypes
        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        get = ctypes.windll.kernel32.GetSystemTimes
        get.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
        get.restype = wintypes.BOOL
        if not get(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        def value(t):
            return (int(t.dwHighDateTime) << 32) | int(t.dwLowDateTime)
        # Kernel ticks include idle time.
        return value(idle), value(kernel) + value(user)
    except (OSError, AttributeError):
        return None


def cpu_load(previous, current):
    if previous is None or current is None:
        return None
    idle = current[0] - previous[0]
    total = current[1] - previous[1]
    if total <= 0 or idle < 0 or idle > total:
        return None
    return 1 - idle / total


class AdaptiveBudget:
    """Adjust future thread requests without interrupting an active encoder.

    Sampling is cheap and rate-limited by the caller. Total system CPU usage
    includes our own work. Conservative hysteresis prevents rapid oscillation.
    """
    def __init__(self, maximum, initial):
        self.maximum = max(1, maximum)
        self.threads = max(1, min(self.maximum, initial))
        self.high = self.low = 0

    def update(self, load, memory):
        ceiling = self.maximum
        if memory is not None:
            if memory < 1024 * MIB:
                ceiling = 1
            elif memory < 2048 * MIB:
                ceiling = min(2, ceiling)
        if self.threads > ceiling:
            self.threads = ceiling
            self.high = self.low = 0
            return self.threads
        if load is not None and load >= .92:
            self.high += 1
            self.low = 0
            if self.high >= 2:
                self.threads = max(1, self.threads - 1)
                self.high = 0
        elif (load is not None and load <= .70 and
              memory is not None and memory >= 3072 * MIB):
            self.low += 1
            self.high = 0
            if self.low >= 3:
                self.threads = min(ceiling, self.threads + 1)
                self.low = 0
        else:
            self.high = self.low = 0
        return self.threads
