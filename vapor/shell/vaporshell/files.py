"""The window that the file manager runs in."""

import os
import tempfile
from pathlib import Path

from gi.repository import GLib, Vte

from .apps import App, app_window
from .terminal import make_screen, saved_size

PROGRAM = Path(__file__).resolve().parent.parent / "bin/vapor-browse"


class Files(App):
    def __init__(self):
        super().__init__("org.shadowvapor.Files", "folder")
        self._window = self._go = None
        self.connect("window-removed", self._closed)

    def read(self, word, command):
        return str(Path(command.get_cwd() or "/", os.path.expanduser(word)))

    def handle(self, folder):
        if self._window:
            self.bring_forward("Files")
            if folder:
                self._go.write_text(folder)
            return
        handle, name = tempfile.mkstemp(prefix="vapor-files-", dir=GLib.get_user_runtime_dir())
        os.close(handle)
        self._go = Path(name)
        terminal = make_screen(saved_size())
        self._window, note = app_window(self, "Files", "", terminal)
        terminal.connect("child-exited", lambda *_: self._window and self._window.close())
        # A dropped connection to the terminal ends the program in it as well.
        terminal.spawn_async(Vte.PtyFlags.DEFAULT, str(Path.home()), [str(PROGRAM), folder or str(Path.home())],
                             [*(f"{k}={v}" for k, v in os.environ.items()), f"VAPOR_FILES_GO={name}"],
                             GLib.SpawnFlags.DEFAULT, None, None, -1, None,
                             lambda _t, _pid, error: error and note.set_text(error.message))
        self._window.present()
        terminal.grab_focus()

    def _closed(self, *_):
        self._window = None
        self._go.unlink(missing_ok=True)
