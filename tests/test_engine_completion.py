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
