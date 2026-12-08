"""Native Windows Tk smoke; does not process personal media or verify visual layout."""
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


@unittest.skipUnless(os.name=='nt','Native Windows UI smoke only')
class WindowsUi(unittest.TestCase):
    def test_all_module_screens(self):
        from media_toolkit import ui
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui,'state_dir',return_value=Path(tmp)):
            app=ui.App()
            try:
                app.withdraw();app.update_idletasks()
                for name,_ in ui.MODULES:
                    app.open_module(name);app.update_idletasks();app.home();app.update_idletasks()
            finally:
                app.worker.close();app.destroy()
