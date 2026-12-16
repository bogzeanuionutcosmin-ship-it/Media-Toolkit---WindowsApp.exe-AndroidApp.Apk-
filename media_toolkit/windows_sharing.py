"""Bounded Windows sharing checks; never rename/delete a file to test it."""
import os
from pathlib import Path
from time import monotonic, sleep

SHARING_ERRORS = (32, 33)
RELEASE_TIMEOUT = 3.0
RETRY_INTERVAL = .05


def sharing_error(error):
    return getattr(error, 'winerror', None) in SHARING_ERRORS


def delete_access_error(path):
    """Ask for DELETE access, share all existing accesses, close immediately.

    OPEN_EXISTING without DELETE_ON_CLOSE does not modify the source. A
    non-sharing error (e.g. ACL denial) does not prove a decoder is alive;
    the actual filesystem operation retains its normal permission checks.
    """
    if os.name != 'nt':
        return 0
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    handle = create(str(Path(path).absolute()), 0x10000, 7, None, 3,
                    0x00200000, None)  # FILE_FLAG_OPEN_REPARSE_POINT
    if handle == ctypes.c_void_p(-1).value:
        return ctypes.get_last_error()
    if not close(handle):
        raise ctypes.WinError(ctypes.get_last_error())
    return 0


def wait_for_release(path, *, timeout=RELEASE_TIMEOUT):
    """Wait only on a sharing violation, never on a permanent permission error.

    No process-name search, foreign process termination or filesystem changes.
    This is a point-in-time check, not a reservation against a future opener.
    """
    if os.name != 'nt':
        return
    deadline = monotonic() + timeout
    while True:
        error = delete_access_error(path)
        if error not in SHARING_ERRORS:
            return
        remaining = deadline - monotonic()
        if remaining <= 0:
            exc = OSError('Fișierul este încă utilizat de un proces; încearcă din nou după închiderea redării sau a programului care îl folosește')
            exc.winerror = error
            raise exc
        sleep(min(RETRY_INTERVAL, remaining))


def retry_rename(operation, check, *, timeout=RELEASE_TIMEOUT):
    """Retry only a failed Windows sharing violation, checking safety each time.

    No retry on other I/O errors, no retry after a successful operation.
    """
    deadline = monotonic() + timeout
    while True:
        check()
        try:
            return operation()
        except OSError as exc:
            if os.name != 'nt' or not sharing_error(exc):
                raise
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise
            sleep(min(RETRY_INTERVAL, remaining))
