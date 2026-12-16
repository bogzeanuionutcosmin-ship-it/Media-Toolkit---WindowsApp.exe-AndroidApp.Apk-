import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import sleep
import unittest
from unittest.mock import patch

from media_toolkit import windows_sharing as sharing
from media_toolkit.files import identity, move_file
from media_toolkit.jobs import Cancelled
from test_core import context


def locked():
    exc=PermissionError('sharing violation')
    exc.winerror=32
    return exc


class RetryPolicy(unittest.TestCase):
    def test_retry_only_sharing_and_recheck_before_each_attempt(self):
        with patch.object(sharing.os,'name','nt'),patch.object(sharing,'sleep'), \
             patch.object(sharing,'monotonic',return_value=0.), \
             patch.object(sharing,'delete_access_error',side_effect=[32,33,0]) as probe:
            sharing.wait_for_release('file')
            self.assertEqual(probe.call_count,3)
        calls=[]
        def check():calls.append('check')
        def op():
            calls.append('op')
            if calls.count('op')<3:raise locked()
            return 7
        with patch.object(sharing.os,'name','nt'),patch.object(sharing,'sleep'),patch.object(sharing,'monotonic',return_value=0.):
            self.assertEqual(sharing.retry_rename(op,check),7)
        self.assertEqual(calls,['check','op','check','op','check','op'])

    def test_permanent_lock_timeout_and_nonsharing_error(self):
        with patch.object(sharing.os,'name','nt'),patch.object(sharing,'sleep'), \
             patch.object(sharing,'monotonic',side_effect=[0.,0.,3.]), \
             patch.object(sharing,'delete_access_error',return_value=32):
            with self.assertRaises(OSError) as exc:sharing.wait_for_release('file')
            self.assertEqual(exc.exception.winerror,32)
        with patch.object(sharing.os,'name','nt'),patch.object(sharing,'delete_access_error',return_value=5) as probe:
            sharing.wait_for_release('file');probe.assert_called_once()
        with patch.object(sharing.os,'name','nt'),patch.object(sharing,'sleep') as delay:
            with self.assertRaises(PermissionError):
                sharing.retry_rename(lambda:(_ for _ in ()).throw(PermissionError('ACL')),lambda:None)
            delay.assert_not_called()

    def test_cancel_between_retries_does_not_repeat_operation(self):
        ctx=context();calls=[]
        def op():
            calls.append(1);ctx.cancel.set();raise locked()
        with patch.object(sharing.os,'name','nt'),patch.object(sharing,'sleep'),patch.object(sharing,'monotonic',return_value=0.):
            with self.assertRaises(Cancelled):sharing.retry_rename(op,ctx.check)
        self.assertEqual(calls,[1])


@unittest.skipUnless(os.name=='nt','Windows sharing semantics')
class NativeSharing(unittest.TestCase):
    def test_real_handle_without_delete_sharing_released_before_rename(self):
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'video.mp4';dst=Path(tmp)/'moved.mp4';src.write_bytes(b'original')
            # CPython Windows file handles normally omit FILE_SHARE_DELETE.
            with src.open('rb') as held:
                self.assertEqual(sharing.delete_access_error(src),32)
                before=identity(src)
                with self.assertRaises(OSError):sharing.wait_for_release(src,timeout=.05)
                self.assertTrue(src.exists());self.assertEqual(src.read_bytes(),b'original')
                release=Event()
                def unlock():
                    release.wait(5);sleep(.15);held.close()
                thread=Thread(target=unlock);thread.start()
                try:
                    release.set()
                    sharing.wait_for_release(src)
                    self.assertEqual(sharing.delete_access_error(src),0)
                    self.assertEqual(move_file(src,dst,context(),before),before)
                finally:release.set();thread.join(5)
            self.assertFalse(src.exists());self.assertEqual(dst.read_bytes(),b'original')

    def test_real_move_retries_transient_share_without_overwriting(self):
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'video.mp4';dst=Path(tmp)/'moved.mp4';src.write_bytes(b'original')
            before=identity(src)
            with src.open('rb') as held:
                self.assertEqual(sharing.delete_access_error(src),32)
                release=Event()
                def unlock():
                    release.wait(5);sleep(.2);held.close()
                thread=Thread(target=unlock);thread.start()
                try:
                    release.set()
                    self.assertEqual(move_file(src,dst,context(),before),before)
                finally:release.set();thread.join(5)
            self.assertEqual(dst.read_bytes(),b'original');self.assertFalse(src.exists())
