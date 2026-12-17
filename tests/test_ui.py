"""Native Windows Tk smoke; does not process personal media or verify visual layout."""
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


@unittest.skipUnless(os.name=='nt','Native Windows UI smoke only')
class WindowsUi(unittest.TestCase):
    def test_blue_black_theme_and_home_modules(self):
        from media_toolkit import ui
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui,'state_dir',return_value=Path(tmp)):
            app=ui.App()
            try:
                app.withdraw();app.update_idletasks()
                self.assertEqual(app.title(),'Media Toolkit')
                self.assertEqual(app.cget('background'),ui.PALETTE['background'])
                self.assertEqual(app.style.lookup('TFrame','background'),ui.PALETTE['background'])
                self.assertEqual(app.style.lookup('Primary.TButton','background'),ui.PALETTE['blue'])
                self.assertEqual(app.style.lookup('Accent.Horizontal.TProgressbar','background'),ui.PALETTE['blue'])
                pending=list(app.body.winfo_children());texts=[]
                while pending:
                    widget=pending.pop()
                    if widget.winfo_class()=='TButton':texts.append(widget.cget('text'))
                    pending.extend(widget.winfo_children())
                for name,_ in ui.MODULES:
                    self.assertTrue(any(text.startswith(name+'   ') for text in texts),name)
            finally:
                app.worker.close();app.destroy()

    def test_all_module_screens(self):
        from media_toolkit import ui
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui,'state_dir',return_value=Path(tmp)):
            app=ui.App()
            try:
                app.withdraw();app.update_idletasks()
                app.history();app.update_idletasks()
                for name,_ in ui.MODULES:
                    app.open_module(name);app.update_idletasks();app.home();app.update_idletasks()
                app.duplicate_review_screen();app.update_idletasks();app.home();app.update_idletasks()
                app.intro_screen();app.update_idletasks();app.home();app.update_idletasks()
                app.conversion_queue_screen();app.update_idletasks();app.home();app.update_idletasks()
            finally:
                app.worker.close();app.destroy()


    def test_tk_accepts_raw_preview_ppm(self):
        import tkinter as tk
        from media_toolkit.playback import PPM_HEADER, FRAME_BYTES, WIDTH, HEIGHT
        app=tk.Tk()
        try:
            app.withdraw()
            preview=tk.PhotoImage(data=PPM_HEADER+bytes(FRAME_BYTES),format='PPM',master=app)
            self.assertEqual((preview.width(),preview.height()),(WIDTH,HEIGHT))
        finally:app.destroy()
