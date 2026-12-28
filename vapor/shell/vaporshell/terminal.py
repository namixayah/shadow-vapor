"""The terminal: tabs, split views, searching, links and text size."""

import contextlib
import json
import os
import re
import signal
from pathlib import Path

from gi.repository import Gdk, Gio, GLib, Gtk, Pango, Vte

from . import look
from .apps import App, app_window
from .bus import tell_desktop
from .look import button, row
from .search import path_text
from .widgets import ALT, CTRL, SHIFT, Question, on_menu_request, open_menu, shortcuts

PALETTE = ["#0b2c40", "#ffb596", "#8ff5d0", "#f2e2a8", "#6cd3ff", "#b7c4ff", "#8fe3f5", "#e6f7ff",
           "#5f8ca3", "#ffcbb5", "#b8ffe6", "#fff0c2", "#a5e4ff", "#d3dbff", "#bff2ff", "#ffffff"]
SETTINGS = Path(GLib.get_user_config_dir()) / "vapor/terminal.json"
SIZE = 12
LINK = r"https?://[^\s<>\"'`]*[^\s<>\"'`.,;:!?)\]}]"
PCRE2_CASELESS, PCRE2_MULTILINE = 0x8, 0x400


def saved_size():
    try:
        return min(40, max(6, float(json.loads(SETTINGS.read_text())["size"])))
    except (OSError, ValueError, KeyError, TypeError):
        return SIZE


def _colour(text):
    colour = Gdk.RGBA()
    colour.parse(text)
    return colour


def make_screen(size):
    """A terminal with the desktop's colours and no background of its own."""
    terminal = Vte.Terminal(vexpand=True, hexpand=True, allow_hyperlink=True, scrollback_lines=20000,
                            cursor_blink_mode=Vte.CursorBlinkMode.OFF, scroll_on_output=False, scroll_on_keystroke=True)
    terminal.set_colors(_colour("#e6f7ff"), _colour("rgba(0, 0, 0, 0)"), [_colour(c) for c in PALETTE])
    terminal.set_color_cursor(_colour("#8ff5d0"))
    terminal.set_color_highlight(_colour("#6cd3ff"))
    terminal.set_color_highlight_foreground(_colour("#01050a"))
    terminal.set_clear_background(False)
    set_size(terminal, size)
    return terminal


def set_size(terminal, size):
    terminal.set_font(Pango.FontDescription(f"M PLUS 1 Code, monospace {size:g}"))


class Shell(App):
    def __init__(self):
        super().__init__("org.shadowvapor.Shell", "run")
        self.windows = []

    def handle(self, line):
        """Runs a line where the prompt is waiting, or in a new tab."""
        window = self.windows[0] if self.windows else None
        if not window:
            window = self.new_window()
        else:
            self.bring_forward(window.window.get_title())
        view = window.view if window.view.is_idle() else next((v for v in window.views() if v.is_idle()), None)
        if not view:
            view = window.view if window.view.is_new else window.new_tab()
        window.show(view)
        if line:
            view.run(line)

    def new_window(self, folder=None):
        used = {w.window.get_title() for w in self.windows}
        number = next(n for n in range(1, 100) if ("Shell" if n == 1 else f"Shell {n}") not in used)
        window = TerminalWindow(self, "Shell" if number == 1 else f"Shell {number}", folder)
        self.windows.insert(0, window)

        def closed(_app, gone):
            if gone is window.window:
                self.disconnect(handler)
                self.windows.remove(window)
                window.end()

        handler = self.connect("window-removed", closed)
        window.window.connect("notify::is-active", lambda w, _p: w.is_active() and self._used(window))
        return window

    def _used(self, window):
        if window in self.windows:
            self.windows.remove(window)
            self.windows.insert(0, window)


class View(Gtk.ScrolledWindow):
    """One shell with its screen."""

    def __init__(self, owner, folder):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, hexpand=True)
        self.owner, self.folder, self._pid, self._waiting = owner, None, None, []
        self.terminal = make_screen(owner.size)
        self.set_child(self.terminal)
        self.terminal.search_set_wrap_around(True)
        self.terminal.connect("child-exited", self._ended)
        self.terminal.connect("contents-changed", lambda *_: self._check_folder())
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: owner.focused(self))
        self.terminal.add_controller(focus)
        on_menu_request(self.terminal, lambda x, y: owner.menu(self.terminal, x, y))
        shell = os.environ.get("SHELL", "/bin/bash")
        folder = folder if folder and os.path.isdir(folder) else str(Path.home())
        self.terminal.spawn_async(Vte.PtyFlags.DEFAULT, folder, [shell], [*(f"{k}={v}" for k, v in os.environ.items()), "TERM_PROGRAM=vapor"],
                                  GLib.SpawnFlags.DEFAULT, None, None, -1, None, self._started)

    def _started(self, _terminal, pid, error):
        if error:
            self.terminal.feed(f"{error.message}\r\n".encode())
            return
        self._pid = pid
        self._check_folder()
        # The shell reads its settings first, and only then is ready for a command.
        GLib.timeout_add(250, self._run_waiting)

    def _run_waiting(self):
        for line in self._waiting:
            self.terminal.feed_child(line.encode() + b"\n")
        self._waiting = []
        return False

    def _ended(self, *_):
        self._pid = None
        self.owner.remove(self)

    def end(self):
        """Closes the shell, which tells what runs in it."""
        if self._pid:
            with contextlib.suppress(ProcessLookupError):
                os.kill(self._pid, signal.SIGHUP)

    @property
    def is_new(self):
        return self._pid is None

    def _front_process(self):
        if not self._pid or not self.terminal.get_pty():
            return None
        try:
            return os.tcgetpgrp(self.terminal.get_pty().get_fd())
        except OSError:
            return None

    def is_idle(self):
        """Whether the prompt is showing, rather than a program that would eat the command."""
        return self._front_process() == self._pid and self._pid is not None

    def program(self):
        """The name of what is running, or None at the prompt."""
        front = self._front_process()
        if front in (None, self._pid):
            return None
        try:
            return Path(f"/proc/{front}/comm").read_text().strip()
        except OSError:
            return None

    def run(self, line):
        if self._pid:
            # Ctrl+U empties anything half typed.
            self.terminal.feed_child(b"\x15" + line.encode() + b"\n")
        else:
            self._waiting.append(line)

    def _check_folder(self):
        try:
            folder = os.readlink(f"/proc/{self._pid}/cwd") if self._pid else None
        except OSError:
            return
        if folder and folder != self.folder:
            self.folder = folder
            self.owner.folder_changed(self)


class TerminalWindow:
    def __init__(self, application, title, folder=None):
        self._app, self.size, self._tabs, self.view = application, saved_size(), [], None
        self._stack = Gtk.Stack(vexpand=True)
        self._row = row(spacing=22, visible=False)
        self.question = Question()
        self._closing = False
        self.window, self._note = app_window(application, title, "", self._row, self._stack, self.question,
                                             buttons=[button("Menu", lambda: self.menu(self._note), "small", "tide")])
        self.window.connect("close-request", self._close_request)
        self.actions = [
            ("New tab", "Ctrl+Shift+T", lambda: self.new_tab(self.view.folder), (CTRL | SHIFT, "t")),
            ("New window", "Ctrl+Shift+N", lambda: self._app.new_window(self.view.folder), (CTRL | SHIFT, "n")),
            ("Next tab", "Ctrl+Tab", lambda: self._step(1), (CTRL, "Tab")),
            ("Split beside", "Ctrl+Shift+D", lambda: self.split(Gtk.Orientation.HORIZONTAL), (CTRL | SHIFT, "d")),
            ("Split below", "Ctrl+Shift+E", lambda: self.split(Gtk.Orientation.VERTICAL), (CTRL | SHIFT, "e")),
            ("Next split", "Ctrl+Shift+Right", lambda: self._step_view(1), (CTRL | SHIFT, "Right")),
            ("Close this", "Ctrl+Shift+W", self.close_view, (CTRL | SHIFT, "w")),
            None,
            ("Copy", "Ctrl+Shift+C", self._copy, (CTRL | SHIFT, "c")),
            ("Paste", "Ctrl+Shift+V", lambda: self.view.terminal.paste_clipboard(), (CTRL | SHIFT, "v")),
            ("Select all", "Ctrl+Shift+A", lambda: self.view.terminal.select_all(), (CTRL | SHIFT, "a")),
            ("Find", "Ctrl+Shift+F", self.find, (CTRL | SHIFT, "f")),
            ("Links", "Ctrl+Shift+L", self.links, (CTRL | SHIFT, "l")),
            None,
            ("Bigger text", "Ctrl++", lambda: self.resize(self.size + 1), (CTRL, "plus")),
            ("Smaller text", "Ctrl+-", lambda: self.resize(self.size - 1), (CTRL, "minus")),
            ("Normal text", "Ctrl+0", lambda: self.resize(SIZE), (CTRL, "0")),
            ("Show this folder in Files", "Ctrl+Shift+O", self._show_folder, (CTRL | SHIFT, "o")),
            ("Clear everything", "Ctrl+Shift+K", self._clear, (CTRL | SHIFT, "k")),
        ]
        table = {(mods, Gdk.keyval_from_name(name)): act for _, _, act, (mods, name) in filter(None, self.actions)}
        table |= {(CTRL | SHIFT, Gdk.KEY_plus): table[CTRL, Gdk.KEY_plus], (CTRL, Gdk.KEY_equal): table[CTRL, Gdk.KEY_plus],
                  (CTRL, Gdk.KEY_KP_Add): table[CTRL, Gdk.KEY_plus], (CTRL, Gdk.KEY_KP_Subtract): table[CTRL, Gdk.KEY_minus],
                  (CTRL | SHIFT, Gdk.KEY_ISO_Left_Tab): lambda: self._step(-1), (CTRL | SHIFT, Gdk.KEY_Left): lambda: self._step_view(-1),
                  (CTRL | SHIFT, Gdk.KEY_p): lambda: self.menu(self._note)}
        for number in range(9):
            table[ALT, Gdk.KEY_1 + number] = lambda n=number: self._show_tab(n)
        shortcuts(self.window, table)
        self.new_tab(folder)
        self.window.present()

    # Tabs. Each one holds a view, or splits with views in them.

    def views(self, tab=None):
        found = []

        def look_in(widget):
            if isinstance(widget, View):
                found.append(widget)
            elif isinstance(widget, Gtk.Paned):
                look_in(widget.get_start_child())
                look_in(widget.get_end_child())

        for holder in [tab] if tab else self._tabs:
            look_in(holder.get_first_child())
        return found

    def end(self):
        for view in self.views():
            view.end()

    def _tab_of(self, view):
        return next((t for t in self._tabs if view in self.views(t)), None)

    def _new_view(self, folder):
        return View(self, folder)

    def new_tab(self, folder=None):
        view = self._new_view(folder)
        tab = Gtk.Box()
        tab.append(view)
        self._stack.add_child(tab)
        self._tabs.append(tab)
        self.show(view)
        return view

    def show(self, view):
        self.view = view
        self._stack.set_visible_child(self._tab_of(view))
        view.terminal.grab_focus()
        self._draw_tabs()

    def focused(self, view):
        if view is not self.view and self._tab_of(view):
            self.view = view
            self._draw_tabs()

    def _show_tab(self, number):
        if number < len(self._tabs):
            views = self.views(self._tabs[number])
            self.show(self.view if self.view in views else views[0])
            return True
        return False

    def _step(self, by):
        at = self._tabs.index(self._tab_of(self.view))
        self._show_tab((at + by) % len(self._tabs))

    def _step_view(self, by):
        views = self.views(self._tab_of(self.view))
        self.show(views[(views.index(self.view) + by) % len(views)])

    def split(self, direction):
        old, new = self.view, self._new_view(self.view.folder)
        parent = old.get_parent()
        halves = Gtk.Paned(orientation=direction, resize_start_child=True, resize_end_child=True,
                           shrink_start_child=False, shrink_end_child=False)
        size = old.get_width() if direction == Gtk.Orientation.HORIZONTAL else old.get_height()
        self._put(parent, old, halves)
        halves.set_start_child(old)
        halves.set_end_child(new)
        halves.set_position(size // 2)
        self.show(new)

    @staticmethod
    def _put(parent, old, new):
        """Puts a widget where another one was."""
        if not isinstance(parent, Gtk.Paned):
            parent.remove(old)
            if new.get_parent():
                new.unparent()
            parent.append(new)
        elif parent.get_start_child() is old:
            parent.set_start_child(new)
        else:
            parent.set_end_child(new)

    def remove(self, view):
        """After its shell ended."""
        tab = self._tab_of(view)
        if not tab:
            return
        view.end()
        parent = view.get_parent()
        if isinstance(parent, Gtk.Paned):
            other = parent.get_end_child() if parent.get_start_child() is view else parent.get_start_child()
            parent.set_start_child(None)
            parent.set_end_child(None)
            self._put(parent.get_parent(), parent, other)
            stays = self.views(tab)[0]
        else:
            at = self._tabs.index(tab)
            self._tabs.remove(tab)
            self._stack.remove(tab)
            if not self._tabs:
                self._closing = True
                self.window.close()
                return
            stays = self.views(self._tabs[max(0, at - 1)])[0]
        self.question.close()
        self.show(self.view if self.view in self.views() and self.view is not view else stays)

    def close_view(self):
        view = self.view
        program = view.program()
        if program:
            self.question.confirm(f"{program} is still running.", "Close it", lambda: self.remove(view), self._back)
        else:
            self.remove(view)

    def _close_request(self, _window):
        busy = [p for p in (v.program() for v in self.views()) if p]
        if not busy or self._closing:
            return False

        def close():
            self._closing = True
            self.window.close()

        self.question.confirm(f"{', '.join(busy)} still running.", "Close anyway", close, self._back)
        return True

    def _back(self):
        self.view.terminal.grab_focus()

    def folder_changed(self, view):
        self._draw_tabs()
        if view is self.view:
            tell_desktop("folder", view.folder)

    def _draw_tabs(self):
        if not self.view:
            return
        self._note.set_text(path_text(self.view.folder) if self.view.folder else "")
        look.clear(self._row)
        self._row.set_visible(len(self._tabs) > 1)
        now = self._tab_of(self.view)
        for number, tab in enumerate(self._tabs):
            view = self.view if tab is now else self.views(tab)[0]
            name = path_text(view.folder).rsplit("/", 1)[-1] if view.folder else "shell"
            self._row.append(button(f"{number + 1} {name}", lambda n=number: self._show_tab(n), "small", "ember" if tab is now else "dim"))

    # The menu

    def menu(self, parent, x=None, y=None):
        self.view.terminal.grab_focus()
        open_menu(parent, [item and item[:3] for item in self.actions], x, y, self._back)

    def _copy(self):
        if self.view.terminal.get_has_selection():
            self.view.terminal.copy_clipboard_format(Vte.Format.TEXT)

    def _clear(self):
        self.view.terminal.reset(True, True)
        self.view.terminal.feed_child(b"\x0c")

    def _show_folder(self):
        if self.view.folder:
            GLib.spawn_async(["/usr/bin/env", "vapor-files", self.view.folder], flags=GLib.SpawnFlags.SEARCH_PATH)

    def resize(self, size):
        self.size = min(40, max(6, size))
        for view in self.views():
            set_size(view.terminal, self.size)
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps({"size": self.size}))
        except OSError:
            pass  # the size still holds until the window closes

    def find(self):
        terminal = self.view.terminal

        def changed(text):
            terminal.unselect_all()
            if not text:
                terminal.search_set_regex(None, 0)
                return
            literal = r"\Q" + text.replace(r"\E", r"\E\\E\Q") + r"\E"
            terminal.search_set_regex(Vte.Regex.new_for_search(literal, -1, PCRE2_CASELESS | PCRE2_MULTILINE), 0)
            found = terminal.search_find_previous()
            (entry.remove_css_class if found else entry.add_css_class)("hot")

        entry = self.question.ask("Find", lambda _text: terminal.search_find_previous(), changed=changed, after=self._back, buttons=[
            button("Up", terminal.search_find_previous, "tide"), button("Down", terminal.search_find_next, "tide")])
        shortcuts(entry, {(0, Gdk.KEY_Up): terminal.search_find_previous, (0, Gdk.KEY_Down): terminal.search_find_next})

    def links(self):
        """The mouse is off here, so the links on the screen are in a list."""
        text = self.view.terminal.get_text_format(Vte.Format.TEXT) or ""
        # A long link goes on in the next line, which the terminal gives back joined.
        found = list(dict.fromkeys(re.findall(LINK, text)))[::-1][:12]
        open_menu(self._note, [(link if len(link) < 70 else link[:67] + "...", "", lambda u=link: self._open_link(u)) for link in found]
                  or [("No links on the screen", "", self._back)], after=self._back)

    def _open_link(self, link):
        try:
            Gio.AppInfo.launch_default_for_uri(link, self.window.get_display().get_app_launch_context())
        except GLib.Error as error:
            self._note.set_text(error.message)
