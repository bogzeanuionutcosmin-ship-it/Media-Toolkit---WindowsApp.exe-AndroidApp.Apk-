import subprocess
from unittest import TestCase
from unittest.mock import patch
from media_toolkit.engine import run_tool, MediaError
from media_toolkit.jobs import Cancelled
from test_core import context


class FinishedProcess:
    returncode = 0

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode


class EngineCompletion(TestCase):
    def run_finished(self, ctx, stdout=b'', stderr=b'', cancel=False, returncode=0):
        def launch(*args, **kwargs):
            kwargs['stdout'].write(stdout); kwargs['stdout'].flush()
            kwargs['stderr'].write(stderr); kwargs['stderr'].flush()
            if cancel:
                ctx.cancel.set()
            process = FinishedProcess(); process.returncode = returncode
            return process
        with patch('media_toolkit.engine.find_tool', return_value='fixture'), patch('media_toolkit.engine.subprocess.Popen', side_effect=launch):
            return run_tool('fixture', [], ctx, output_limit=16)

    def test_completion_rejects_stderr_over_limit(self):
        with self.assertRaisesRegex(MediaError, 'limita diagnosticelor'):
            self.run_finished(context(), stderr=b'x'*17)

    def test_completion_rejects_stdout_over_limit(self):
        with self.assertRaisesRegex(MediaError, 'limita diagnosticelor'):
            self.run_finished(context(), stdout=b'x'*17)

    def test_completion_honors_cancel(self):
        with self.assertRaises(Cancelled):
            self.run_finished(context(), stdout=b'ok', cancel=True)

    def test_small_output_and_error(self):
        self.assertEqual(self.run_finished(context(), stdout=b'ok'), b'ok')
        with self.assertRaisesRegex(MediaError, 'broken'):
            self.run_finished(context(), stderr=b'broken', returncode=1)


class WaitPolicy(TestCase):
    def launch(self,ctx,process,**kwargs):
        with patch('media_toolkit.engine.find_tool',return_value='fixture'), \
             patch('media_toolkit.engine.subprocess.Popen',return_value=process), \
             patch('media_toolkit.engine.time.sleep',side_effect=AssertionError('fixed sleep')):
            return run_tool('fixture',[],ctx,**kwargs)

    def test_wait_returns_when_child_finishes(self):
        class Child(FinishedProcess):
            returncode=None
            waits=[]
            def wait(self,timeout=None):
                self.waits.append(timeout);self.returncode=0;return 0
        child=Child()
        self.assertEqual(self.launch(context(),child),b'')
        self.assertEqual(child.waits,[.07,3])

    def test_guard_rechecked_after_wait_timeout(self):
        class Child(FinishedProcess):
            returncode=None
            waits=[]
            def wait(self,timeout=None):
                self.waits.append(timeout)
                if len(self.waits)==1:raise subprocess.TimeoutExpired('fixture',timeout)
                self.returncode=0;return 0
        child=Child();checks=[]
        self.assertEqual(self.launch(context(),child,guard=lambda:checks.append(1)),b'')
        self.assertEqual(checks,[1,1])
        self.assertEqual(child.waits,[.07,.07,3])

    def test_cancel_after_wait_cannot_publish_output(self):
        ctx=context()
        class Child(FinishedProcess):
            returncode=None
            def wait(self,timeout=None):
                ctx.cancel.set();self.returncode=0;return 0
        with self.assertRaises(Cancelled):self.launch(ctx,Child())

    def test_wait_respects_short_remaining_deadline(self):
        class Child(FinishedProcess):
            returncode=None
            waits=[]
            def wait(self,timeout=None):
                self.waits.append(timeout);self.returncode=0;return 0
        child=Child()
        with patch('media_toolkit.engine.time.monotonic',side_effect=[0.,.09]):
            self.assertEqual(self.launch(context(),child,timeout=.1),b'')
        self.assertAlmostEqual(child.waits[0],.01)
