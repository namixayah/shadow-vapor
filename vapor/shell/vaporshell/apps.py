"""What the desktop's own apps share, and the System window."""

import os
import shlex
import signal
import sys

from gi.repository import Gio, GLib, Gtk

from . import compositor, look
from .bus import tell_desktop
from .look import button, column, label, row
from .system import GB, Programs, memory


class App(Gtk.Application):
    """An app with one action that brings it forward with something to do."""

    def __init__(self, app_id, action):
        super().__init__(application_id=app_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self._action = action

    def do_startup(self):
        Gtk.Application.do_startup(self)
        look.start_look()
        action = Gio.SimpleAction.new(self._action, GLib.VariantType.new("s"))
        action.connect("activate", lambda _a, value: self.handle(value.get_string()))
        self.add_action(action)

    def do_command_line(self, command):
        words = command.get_arguments()[1:]
        if words[:1] == ["-e"]:  # how terminals are asked to run a program
            self.handle(shlex.join(words[1:]))
            return 0
        words = words[1:] if words[:1] == ["--run"] else words
        self.handle(self.read(words[0], command) if words else "")
        return 0

    def read(self, word, _command):
        """What a word on the command line means."""
        return word

    def handle(self, value):
        raise NotImplementedError

    def bring_forward(self, title):
        state = compositor.ask("state") or {"windows": []}
        for window in state["windows"]:
            if window["app"] == self.get_application_id() and window["title"] == title:
                compositor.ask(f"activate {window['id']}")
                return


def app_window(application, title, note, *children, buttons=()):
    """A window with a heading and no frame."""
    window = Gtk.ApplicationWindow(application=application, title=title, decorated=False)
    window.set_default_size(960, 640)
    note_label = label(note, "small", "dim", hexpand=True)
    close = button("Close", window.close, "small", "dim")
    window.set_child(column(row(label(title, "title"), note_label, *buttons, close, spacing=22), *children, spacing=10,
                            margin_start=16, margin_end=16, margin_top=8, margin_bottom=8))
    return window, note_label


# System


class System(App):
    ROWS = 14

    def __init__(self):
        super().__init__("org.shadowvapor.System", "show")
        self._window = None

    def handle(self, _value):
        if self._window:
            self.bring_forward("System")
            return
        self._programs = Programs()
        self._busy = self._programs.cores()
        self._programs.list()
        self._cores = Gtk.DrawingArea(content_height=92, hexpand=True)
        self._cores.set_draw_func(self._draw_cores)
        self._memory_text = label("")
        self._bar = Gtk.ProgressBar()
        self._rows = column()
        area = Gtk.ScrolledWindow(child=self._rows, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._window, _ = app_window(self, "System", "what is running", label(f"{len(self._busy)} cores"),
                                     self._cores, self._memory_text, self._bar, area)
        timer = GLib.timeout_add_seconds(2, self._update)
        self._window.connect("destroy", lambda *_: (GLib.source_remove(timer), setattr(self, "_window", None)))
        self._update()
        self._window.present()

    def _update(self):
        self._busy = self._programs.cores()
        self._cores.queue_draw()
        used, total = memory()
        self._memory_text.set_text(f"Memory {used / GB:.1f} of {total / GB:.0f} GB")
        self._bar.set_fraction(used / total)
        look.clear(self._rows)
        for pid, name, busy, size, mine in self._programs.list()[: self.ROWS]:
            style = ["hot"] if busy > 80 else []
            stop = button("Stop", lambda p=pid: self._stop(p), "tide") if mine and pid != os.getpid() else label("")
            stop.set_size_request(60, 38)
            self._rows.append(row(label(str(pid), "dim", width_chars=7), label(name, *style, hexpand=True),
                                  label(f"{busy:.0f}%", *style, width_chars=6, xalign=1),
                                  label(f"{size / GB:.1f} GB", width_chars=8, xalign=1), stop))
        return True

    def _stop(self, pid):
        tell_desktop("clicked", f"kill {pid}")
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        self._update()

    def _draw_cores(self, _area, context, width, height):
        count = max(1, len(self._busy))
        step = width / count
        for index, busy in enumerate(self._busy):
            context.set_source_rgb(*((1, 0.71, 0.59) if busy > 0.85 else (0.42, 0.83, 1)))
            tall = max(2, busy * height)
            context.rectangle(index * step, height - tall, step - 4, tall)
            context.fill()


def main(app):
    return app().run(sys.argv)
