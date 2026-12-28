"""The desktop's own windows: Shell, Files and System."""

import os
import shlex
import signal
import sys
from pathlib import Path

from gi.repository import Gdk, Gio, GLib, Gtk, Pango, Vte

from . import compositor, look
from .look import button, column, label, row
from .search import path_text
from .system import GB, Programs, memory

DESKTOP = "org.shadowvapor.Desktop"
PALETTE = ["#0b2c40", "#ffb596", "#8ff5d0", "#f2e2a8", "#6cd3ff", "#b7c4ff", "#8fe3f5", "#e6f7ff",
           "#5f8ca3", "#ffcbb5", "#b8ffe6", "#fff0c2", "#a5e4ff", "#d3dbff", "#bff2ff", "#ffffff"]


def tell_desktop(action, value):
    """Lets the command line know about a click or a change of folder."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    bus.call(DESKTOP, "/" + DESKTOP.replace(".", "/"), "org.freedesktop.Application", "ActivateAction",
             GLib.Variant("(sava{sv})", (action, [GLib.Variant("s", value)], {})), None,
             Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)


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
        words = [w for w in command.get_arguments()[1:] if w != "--run"]
        self.handle(words[0] if words else "")
        return 0

    def handle(self, value):
        raise NotImplementedError

    def bring_forward(self, title):
        state = compositor.ask("state") or {"windows": []}
        for window in state["windows"]:
            if window["app"] == self.get_application_id() and window["title"] == title:
                compositor.ask(f"activate {window['id']}")
                return


def app_window(application, title, note, *children):
    """A window with a heading and no frame."""
    window = Gtk.ApplicationWindow(application=application, title=title, decorated=False)
    window.set_default_size(960, 640)
    note_label = label(note, "small", "dim", hexpand=True)
    close = button("Close", window.close, "small", "dim")
    window.set_child(column(row(label(title, "title"), note_label, close), *children, spacing=10,
                            margin_start=16, margin_end=16, margin_top=8, margin_bottom=8))
    return window, note_label


# Shell


class Shell(App):
    def __init__(self):
        super().__init__("org.shadowvapor.Shell", "run")
        self._windows = []

    def handle(self, line):
        window = next((w for w in self._windows if w.is_idle()), None) or ShellWindow(self, len(self._windows) + 1)
        if window not in self._windows:
            self._windows.append(window)
            window.window.connect("destroy", lambda *_: self._windows.remove(window))
        else:
            self.bring_forward(window.window.get_title())
        if line:
            window.run(line)


class ShellWindow:
    def __init__(self, application, number):
        self._terminal = Vte.Terminal(vexpand=True, hexpand=True, allow_hyperlink=True, scrollback_lines=20000,
                                      cursor_blink_mode=Vte.CursorBlinkMode.OFF)
        self._terminal.set_font(Pango.FontDescription("M PLUS 1 Code, monospace 12"))
        colours = []
        for text in ("#e6f7ff", *PALETTE):
            colour = Gdk.RGBA()
            colour.parse(text)
            colours.append(colour)
        clear = Gdk.RGBA()
        clear.parse("rgba(0, 0, 0, 0)")
        self._terminal.set_colors(colours[0], clear, colours[1:])
        self._terminal.set_color_cursor(colours[3])
        self._terminal.set_clear_background(False)
        title = "Shell" if number == 1 else f"Shell {number}"
        self.window, self._note = app_window(application, title, "", self._terminal)
        self._pid = None
        self._waiting = []
        self._terminal.connect("child-exited", lambda *_: self.window.close())
        self._terminal.connect("contents-changed", lambda *_: self._check_folder())
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self._terminal.add_controller(keys)
        shell = os.environ.get("SHELL", "/bin/bash")
        self._terminal.spawn_async(Vte.PtyFlags.DEFAULT, str(Path.home()), [shell], [*(f"{k}={v}" for k, v in os.environ.items()), "TERM_PROGRAM=vapor"],
                                   GLib.SpawnFlags.DEFAULT, None, None, -1, None, self._started)
        self._folder = None
        self.window.present()
        self._terminal.grab_focus()

    def _started(self, _terminal, pid, error):
        if error:
            self._terminal.feed(f"{error.message}\r\n".encode())
            return
        self._pid = pid
        self._check_folder()
        # The shell reads its settings first, and only then is ready for a command.
        GLib.timeout_add(250, self._run_waiting)

    def _run_waiting(self):
        for line in self._waiting:
            self._terminal.feed_child(line.encode() + b"\n")
        self._waiting = []
        return False

    def is_idle(self):
        """Whether the prompt is showing, rather than a program that would eat the command."""
        if not self._pid or not self._terminal.get_pty():
            return False
        try:
            return os.tcgetpgrp(self._terminal.get_pty().get_fd()) == self._pid
        except OSError:
            return False

    def run(self, line):
        if self._pid:
            # Ctrl+U empties anything half typed.
            self._terminal.feed_child(b"\x15" + line.encode() + b"\n")
        else:
            self._waiting.append(line)
        self._terminal.grab_focus()

    def _check_folder(self):
        try:
            folder = os.readlink(f"/proc/{self._pid}/cwd") if self._pid else None
        except OSError:
            return
        if folder and folder != self._folder:
            self._folder = folder
            self._note.set_text(path_text(folder))
            tell_desktop("folder", folder)

    def _key(self, _controller, value, _code, state):
        both = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
        if state & both != both:
            return False
        if value in (Gdk.KEY_C, Gdk.KEY_c):
            self._terminal.copy_clipboard_format(Vte.Format.TEXT)
        elif value in (Gdk.KEY_V, Gdk.KEY_v):
            self._terminal.paste_clipboard()
        else:
            return False
        return True


# Files


class Files(App):
    def __init__(self):
        super().__init__("org.shadowvapor.Files", "folder")
        self._window = None

    def handle(self, folder):
        folder = os.path.abspath(os.path.expanduser(folder or "~"))
        if self._window:
            self.bring_forward("Files")
        else:
            self._build()
        self._show(folder)

    def _build(self):
        self._grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12, column_spacing=10,
                                 row_spacing=16, homogeneous=True, valign=Gtk.Align.START)
        self._name = Gtk.Entry(placeholder_text="New folder name", hexpand=False)
        self._name.connect("activate", lambda *_: self._make())
        self._problem = label("", "small", "hot", hexpand=True)
        tools = row(button("Up", lambda: self._go(str(Path(self._folder).parent)), "tide"),
                    button("Home", lambda: self._go(str(Path.home())), "tide"),
                    button("Shell here", self._shell, "tide"), self._name, button("Create", self._make, "tide"), self._problem, spacing=22)
        area = Gtk.ScrolledWindow(child=self._grid, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._window, self._note = app_window(self, "Files", "", tools, area)
        self._window.connect("destroy", lambda *_: setattr(self, "_window", None))
        self._monitor = None
        self._window.present()

    def _go(self, folder):
        tell_desktop("clicked", f"cd {path_text(folder)}")
        self._show(folder)

    def _shell(self):
        line = f"cd {path_text(self._folder)}"
        GLib.spawn_async(["/usr/bin/env", "vapor-term", "--run", line], flags=GLib.SpawnFlags.SEARCH_PATH)

    def _show(self, folder):
        self._problem.set_text("")
        try:
            entries = [(e.name, e.is_dir()) for e in os.scandir(folder) if not e.name.startswith(".")]
        except OSError as error:
            self._problem.set_text(error.strerror)
            return
        self._folder = folder
        self._note.set_text(path_text(folder))
        self._grid.remove_all()
        for name, is_folder in sorted(entries, key=lambda e: (not e[1], e[0].lower())):
            self._grid.append(self._tile(name, is_folder))
        if not entries:
            self._grid.append(label("This folder is empty.", "dim"))
        self._monitor = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self._monitor.connect("changed", lambda *_: self._changed())
        self._again = 0

    def _changed(self):
        if not self._again:
            self._again = GLib.timeout_add(300, lambda: self._show(self._folder) and False)

    def _tile(self, name, is_folder):
        picture = Gtk.DrawingArea(content_width=74, content_height=62, halign=Gtk.Align.CENTER)
        picture.set_draw_func(_draw_folder if is_folder else _draw_page)
        text = label(name, "small", xalign=0.5, wrap=True, lines=2, max_width_chars=14, width_chars=14, wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER)
        item = Gtk.Button(child=column(picture, text, spacing=6), tooltip_text=name)
        item.connect("clicked", lambda *_: self._open(name, is_folder))
        item.update_property([Gtk.AccessibleProperty.LABEL], [name])
        return item

    def _open(self, name, is_folder):
        path = str(Path(self._folder, name))
        if is_folder:
            self._go(path)
            return
        tell_desktop("clicked", f"xdg-open {path_text(path)}")
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), self._window.get_display().get_app_launch_context())
        except GLib.Error:
            GLib.spawn_async(["/usr/bin/env", "vapor-term", "--run", f"nano {shlex.quote(path)}"], flags=GLib.SpawnFlags.SEARCH_PATH)

    def _make(self):
        name = self._name.get_text().strip()
        if not name:
            return
        try:
            os.mkdir(Path(self._folder, name))
        except OSError as error:
            self._problem.set_text(error.strerror)
            return
        self._name.set_text("")
        tell_desktop("clicked", f"mkdir {shlex.quote(name)}")
        self._show(self._folder)


def _draw_folder(_area, context, *_):
    context.set_source_rgba(0.42, 0.83, 1, 0.35)
    context.move_to(4, 8)
    for x, y in ((28, 8), (36, 17), (70, 17), (70, 58), (4, 58)):
        context.line_to(x, y)
    context.fill()
    context.set_source_rgba(0.42, 0.83, 1, 0.75)
    context.rectangle(4, 24, 66, 34)
    context.fill()


def _draw_page(_area, context, *_):
    context.set_source_rgba(0.9, 0.97, 1, 0.7)
    context.move_to(17, 3)
    for x, y in ((45, 3), (58, 16), (58, 59), (17, 59)):
        context.line_to(x, y)
    context.fill()
    context.set_source_rgba(0.56, 0.96, 0.82, 1)
    context.move_to(45, 3)
    context.line_to(58, 16)
    context.line_to(45, 16)
    context.fill()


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


def main(kind):
    return {"shell": Shell, "files": Files, "system": System}[kind]().run(sys.argv)
