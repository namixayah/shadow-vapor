"""Panels that work from the keyboard, like nmtui: arrows, Enter and Esc. Fingers work too."""

from collections.abc import Callable
from dataclasses import dataclass, field

from gi.repository import Gdk, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

from . import look
from .look import column, label, row


@dataclass
class Item:
    """A line you can choose. Left and Right change a value when `change` is set."""

    text: str
    detail: str = ""
    value: str = ""
    act: Callable | None = None
    change: Callable | None = None   # change(-1) or change(1)
    keys: dict = field(default_factory=dict)  # letter: (what it does, function)
    style: str = ""


@dataclass
class Field:
    """A line you type into, or pick from when `choices` is set."""

    name: str
    text: str
    value: str = ""
    secret: bool = False
    hint: str = ""
    choices: dict | None = None


class Panel:
    """One panel at a time. Pages stack up, and Esc goes back one."""

    def __init__(self, application):
        self._app = application
        self._window = None
        self._pages = []
        self._lines = []
        self._at = 0

    @property
    def is_open(self):
        return self._window is not None

    # Pages are functions that call show_list or show_form, so going back redraws them fresh.

    def open(self, page):
        if not self._window:
            self._pages = []
            self._build()
        self._pages.append(page)
        self._at = 0
        page()

    def refresh(self, page=None):
        """Draws the page again if it is still the one in front."""
        if self._window and self._pages and page in (None, self._pages[-1]):
            self._pages[-1]()

    def back(self):
        self._pages.pop()
        if self._pages:
            self._at = 0
            self._pages[-1]()
        else:
            self.close()

    def replace(self, page):
        """Swaps the page in front for another one."""
        self._pages[-1] = page
        self._at = 0
        page()

    def leave(self, page):
        """Closes this page wherever it is, and goes on with what was under it."""
        if page in self._pages:
            in_front = self._pages[-1] is page
            self._pages.remove(page)
            if not self._pages:
                self.close()
            elif in_front:
                self._pages[-1]()

    def close(self):
        if self._window:
            self._window.destroy()
        self._window, self._pages, self._lines = None, [], []

    def _build(self):
        self._title = label("", "title")
        self._status = label("", "dim", "small", wrap=True, ellipsize=0)
        self._list = column(margin_top=14, margin_bottom=14)
        self._scroll = Gtk.ScrolledWindow(child=self._list, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True, max_content_height=520)
        self._help = label("", "dim", "small")
        self._command = label("", "tide", "small")
        close = look.button("Esc", self._leave, "small", "dim")
        box = column(row(self._title, close), self._status, self._scroll, self._command, self._help, spacing=2)
        self._title.set_hexpand(True)
        box.add_css_class("panel")
        self._window = look.layer(self._app, "vapor-panel", LayerShell.Layer.OVERLAY,
                                  keys=LayerShell.KeyboardMode.EXCLUSIVE)
        self._window.set_default_size(760, -1)
        self._window.set_child(box)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self._window.add_controller(keys)
        self._window.present()

    def _leave(self):
        page = self._pages[-1]
        cancel = getattr(page, "cancelled", None)
        if cancel:
            cancel()
        if self._window and self._pages and self._pages[-1] is page:
            self.back()

    def _start_page(self, title, status, command):
        self._title.set_text(title)
        self.say(status)
        self._command.set_text(command)
        self._command.set_visible(bool(command))
        look.clear(self._list)
        self._lines = []

    def say(self, status, bad=False):
        """A line under the title, for what is happening or what went wrong."""
        if self._window:
            self._status.set_text(status)
            self._status.set_visible(bool(status))
            (self._status.add_css_class if bad else self._status.remove_css_class)("hot")

    def show_list(self, title, items, status="", command=""):
        """`command` is what does the same from the command line."""
        old = self._lines[self._at][0].text if self._lines and isinstance(self._lines[self._at][0], Item) else None
        self._start_page(title, status, command)
        for index, item in enumerate(items):
            text = label(item.text, *([item.style] if item.style else []), hexpand=True)
            line = row(text, label(item.detail, "dim", "small"), label(item.value, "tide", xalign=1), spacing=22)
            line.add_css_class("choice")
            tap = Gtk.GestureClick()
            tap.connect("released", lambda *_, i=index: self._tapped(i))
            line.add_controller(tap)
            self._list.append(line)
            self._lines.append((item, line))
            if item.text == old:
                self._at = index
        self._window.set_focus(None)
        self._select(min(self._at, max(0, len(items) - 1)))

    def show_form(self, title, fields, done, status="", command="", action="Connect"):
        """Calls done(answers) with a dictionary of field names to values."""
        self._start_page(title, status, command)
        values = {f.name: f.value or (next(iter(f.choices)) if f.choices else "") for f in fields}
        for f in fields:
            name = label(f.text, "dim", width_chars=20)
            if f.choices:
                shown = label(f.choices[values[f.name]], "tide", hexpand=True)

                def change(step, f=f, shown=shown):
                    keys = list(f.choices)
                    values[f.name] = keys[(keys.index(values[f.name]) + step) % len(keys)]
                    shown.set_text(f.choices[values[f.name]])

                target = Item(f.text, change=change, act=lambda c=change: c(1))
                line = row(name, shown, spacing=12)
            else:
                entry = Gtk.PasswordEntry(show_peek_icon=False) if f.secret else Gtk.Entry(placeholder_text=f.hint)
                entry.set_text(f.value)
                entry.set_hexpand(True)
                entry.connect("changed", lambda e, n=f.name: values.__setitem__(n, e.get_text()))
                target = entry
                line = row(name, entry, spacing=12)
            line.add_css_class("choice")
            tap = Gtk.GestureClick()
            index = len(self._lines)
            tap.connect("released", lambda *_, i=index: self._tapped(i))
            line.add_controller(tap)
            self._list.append(line)
            self._lines.append((target, line))
        last = label(action, "ember")
        line = row(last)
        line.add_css_class("choice")
        tap = Gtk.GestureClick()
        index = len(self._lines)
        tap.connect("released", lambda *_: self._tapped(index))
        line.add_controller(tap)
        self._list.append(line)
        self._lines.append((Item(action, act=lambda: done(dict(values))), line))
        first_empty = next((i for i, f in enumerate(fields) if not f.choices and not f.value), 0)
        self._select(first_empty)

    def _select(self, index):
        self._at = index
        for i, (_, line) in enumerate(self._lines):
            (line.add_css_class if i == index else line.remove_css_class)("on")
        if not self._lines:
            self._help.set_text("Esc go back")
            return
        target, line = self._lines[index]
        if isinstance(target, Item):
            self._window.set_focus(None)
            parts = ["\u2191\u2193 move"]
            if target.act:
                parts.append("Enter choose")
            if target.change:
                parts.append("\u2190\u2192 change")
            parts += [f"{key.upper()} {what}" for key, (what, _) in target.keys.items()]
        else:
            target.grab_focus()
            parts = ["type, then Enter"]
        self._help.set_text("    ".join([*parts, "Esc go back"]))
        ok, bounds = line.compute_bounds(self._list)
        if ok:
            self._scroll.get_vadjustment().clamp_page(bounds.get_y(), bounds.get_y() + bounds.get_height())

    def _tapped(self, index):
        self._select(index)
        target = self._lines[index][0]
        if isinstance(target, Item) and target.act:
            target.act()

    def _key(self, _controller, value, _code, state):
        if value == Gdk.KEY_Escape:
            self._leave()
            return True
        if not self._lines:
            return False
        target = self._lines[self._at][0]
        is_item = isinstance(target, Item)
        if value in (Gdk.KEY_Down, Gdk.KEY_Tab) or (is_item and value == Gdk.KEY_j):
            self._select((self._at + 1) % len(self._lines))
        elif value in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab) or (is_item and value == Gdk.KEY_k):
            self._select((self._at - 1) % len(self._lines))
        elif value in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if not is_item:
                self._select(self._at + 1)
                # Enter in the last box sends the form.
                if self._at == len(self._lines) - 1:
                    self._lines[self._at][0].act()
            elif target.act:
                target.act()
        elif is_item and target.change and value in (Gdk.KEY_Left, Gdk.KEY_Right):
            target.change(1 if value == Gdk.KEY_Right else -1)
        elif is_item and not state & Gdk.ModifierType.CONTROL_MASK:
            letter = chr(Gdk.keyval_to_unicode(value)).lower() if Gdk.keyval_to_unicode(value) else ""
            if letter not in target.keys:
                return False
            target.keys[letter][1]()
        else:
            return False
        return True
