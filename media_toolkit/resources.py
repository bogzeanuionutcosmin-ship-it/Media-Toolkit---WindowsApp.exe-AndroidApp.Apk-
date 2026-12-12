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
