"""The one line at the bottom: it searches, runs commands and explains them as you type."""

import os
import shutil
from pathlib import Path

from gi.repository import Gdk, GLib, Gtk, Pango
from gi.repository import Gtk4LayerShell as LayerShell

from . import compositor, look
from .look import label
from .search import is_command_line, path_text, programs, suggest
from .words import explain

RESTING_HEIGHT = 92


class Console:
    """`things()` lists what can be searched, `run(line)` sends a command to the shell."""

    def __init__(self, application, things, run):
        self._things, self._run = things, run
        self._past, self._place = [], 0
        self._matches, self._pick = [], 0
        self._known = programs()
        self._open, self._width = False, None
        self.folder = str(Path.home())

        self._prompt = label("~", "tide", "line", max_width_chars=26, ellipsize=Pango.EllipsizeMode.START)
        self._entry = Gtk.Entry(placeholder_text="Search or type a command", hexpand=True)
        self._entry.add_css_class("line")
        self._ghost = label("", "ghost", "line", xalign=0, can_target=False)
        self._tip = label("Windows key to type", "dim", "small")
        over = Gtk.Overlay(child=self._entry, hexpand=True)
        over.add_overlay(self._ghost)
        self._say = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8, column_spacing=22,
                                min_children_per_line=1, homogeneous=False)
        self._list = look.column()
        self._more = look.column(self._say, self._list, spacing=8, visible=False)
        self._did = label("", "small", "ember", visible=False)
        self._box = look.column(look.row(self._prompt, over, self._tip, spacing=12), self._did, self._more, spacing=4)
        self._box.set_margin_start(16)
        self._box.set_margin_end(16)
        self._box.set_margin_top(12)
        self._box.set_margin_bottom(20)

        edge = LayerShell.Edge
        self.window = look.layer(application, "vapor-console", LayerShell.Layer.TOP,
                                 [edge.BOTTOM, edge.LEFT, edge.RIGHT], RESTING_HEIGHT, LayerShell.KeyboardMode.ON_DEMAND)
        self.window.set_default_size(-1, RESTING_HEIGHT)
        self.window.set_child(self._box)
        self._entry.connect("changed", lambda *_: self._changed())
        self._entry.connect("activate", lambda *_: self._enter())
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.window.add_controller(keys)
        self.window.present()

    def place(self, width):
        """Lines up with the front window, whose left edge is the compositor's to choose."""
        if width != self._width:
            self._width = width
            LayerShell.set_margin(self.window, LayerShell.Edge.LEFT, int(width * 0.3) if width >= 1000 else 0)

    def set_folder(self, folder):
        self.folder = folder
        self._prompt.set_text(path_text(folder).replace("'", ""))

    def set_open(self, is_open):
        if is_open == self._open:
            return
        self._open = is_open
        (self.window.add_css_class if is_open else self.window.remove_css_class)("typing")
        self._tip.set_text("Esc gives the mouse back" if is_open else "Windows key to type")
        self._more.set_visible(is_open)
        self._did.set_visible(False)
        if is_open:
            self._known = programs()
            self._entry.grab_focus()
        else:
            self._entry.set_text("")
        self._changed()

    def clicked(self, command):
        """Shows the command that does the same as what was just clicked."""
        self._did.set_text(f"{command}   your click did this")
        self._did.set_visible(not self._open)
        GLib.timeout_add_seconds(6, lambda: self._did.set_visible(False))

    def _changed(self):
        line = self._entry.get_text()
        self._place = len(self._past)
        self._matches = suggest(line, self.folder, self._known, self._things()) if line else []
        self._pick = 0
        self._draw_words(line)
        self._draw_matches()

    def _draw_words(self, line):
        self._say.remove_all()
        searching = line and not is_command_line(line, self._known)
        words = [(line.strip(), "search" if self._matches else "nothing found", False)] if searching else explain(line, self._exists)
        for word, meaning, risky in words:
            text = look.column(label(word, "hot" if risky else "ember", max_width_chars=30),
                               label(meaning, "small", "hot" if risky else "dim", max_width_chars=44))
            self._say.append(text)
            text.get_parent().set_focusable(False)

    def _exists(self, name):
        return name in self._known or shutil.which(name, path=os.environ.get("PATH")) is not None or name in _BUILT_IN

    def _draw_matches(self):
        look.clear(self._list)
        line = self._entry.get_text()
        for index, match in enumerate(self._matches):
            name = label(match.text, *(["ember"] if index == self._pick else []), hexpand=True)
            parts = look.row(name, label(match.kind, "dim", "small", width_chars=18, max_width_chars=30),
                             label(match.command, "tide", "small", xalign=1, width_chars=24, max_width_chars=34), spacing=18)
            parts.set_size_request(-1, 32)
            tap = Gtk.GestureClick()
            tap.connect("released", lambda *_, m=match: self._use(m))
            parts.add_controller(tap)
            self._list.append(parts)
        best = self._matches[self._pick] if self._matches else None
        rest = best and (best.fill or best.text)
        shown = rest[len(line):] if line and rest and rest.lower().startswith(line.lower()) else ""
        self._ghost.set_text(shown.rstrip())
        self._ghost.set_margin_start(self._entry_width(line))

    def _entry_width(self, text):
        layout = self._entry.create_pango_layout(text)
        return layout.get_pixel_size()[0] if text else 0

    def _fill(self, match):
        text = match.fill or match.command
        self._entry.set_text(text)
        self._entry.set_position(-1)

    def _use(self, match):
        """Opens what was chosen, or puts it on the line when there is more to type."""
        if not match.action:
            self._fill(match)
            return
        self.leave()
        match.action()

    def _enter(self):
        line = self._entry.get_text().strip()
        if not line:
            return
        chosen = self._matches[self._pick] if self._matches else None
        if self._pick == 0 and is_command_line(line, self._known):
            self._past.append(line)
            self.leave()
            self._run(line)
        elif chosen:
            self._use(chosen)

    def leave(self):
        compositor.ask("console off")

    def _key(self, _controller, value, _code, _state):
        if value == Gdk.KEY_Escape:
            self.leave()
        elif value == Gdk.KEY_Tab:
            if self._matches:
                self._fill(self._matches[self._pick])
        elif value in (Gdk.KEY_Down, Gdk.KEY_Up):
            step = 1 if value == Gdk.KEY_Down else -1
            line = self._entry.get_text()
            if self._matches and not (line in self._past and self._pick == 0 and step < 0):
                self._pick = max(0, min(len(self._matches) - 1, self._pick + step))
                self._draw_matches()
            elif self._past:
                place = max(0, min(len(self._past), self._place + step))
                self._entry.set_text(self._past[place] if place < len(self._past) else "")
                self._entry.set_position(-1)
                self._place = place
        else:
            return False
        return True


_BUILT_IN = {"cd", "echo", "exit", "export", "help", "history", "alias", "source", "jobs", "fg", "bg", "type", "set", "unset",
             "for", "while", "if", "read", "test", "true", "false", "pwd", "kill"}
