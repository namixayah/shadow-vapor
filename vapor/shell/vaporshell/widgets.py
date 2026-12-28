"""Menus and the one-line questions that the apps share. All of them work from the keyboard."""

from gi.repository import Gdk, GLib, Gtk

from . import look
from .look import button, column, label, row

CTRL, SHIFT, ALT = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType.ALT_MASK


class Question(Gtk.Box):
    """A line at the bottom of a window that asks one thing. Enter answers it, Esc drops it."""

    def __init__(self):
        super().__init__(spacing=16, visible=False)
        self._after = None
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)

    def _start(self, after, *children):
        look.clear(self)
        self._after = after
        for child in (*children, button("Esc", self.close, "small", "dim")):
            self.append(child)
        self.set_visible(True)

    def ask(self, text, done, value="", select=-1, changed=None, buttons=(), after=None):
        """Calls done(answer). `select` is how much of the value is marked, so typing replaces it."""
        entry = Gtk.Entry(text=value, hexpand=True)
        entry.connect("activate", lambda e: done(e.get_text()))
        if changed:
            entry.connect("changed", lambda e: changed(e.get_text()))
        self._start(after, label(text, "tide"), entry, *buttons)
        entry.grab_focus()
        entry.select_region(0, select)
        return entry

    def confirm(self, text, action, done, after=None):
        yes = button(action, lambda: (self.close(), done()), "hot")
        self._start(after, label(text, hexpand=True), yes)
        yes.grab_focus()

    def close(self):
        if self.get_visible():
            self.set_visible(False)
            look.clear(self)
            after, self._after = self._after, None
            if after:
                after()

    def _key(self, _controller, value, _code, _state):
        if value == Gdk.KEY_Escape:
            self.close()
            return True
        return False


def open_menu(parent, items, x=None, y=None, after=lambda: None):
    """Shows (text, shortcut, action) lines. None between them leaves a gap. `after` takes the keyboard back."""
    lines = column()
    menu = Gtk.Popover(child=Gtk.ScrolledWindow(child=lines, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                propagate_natural_height=True, propagate_natural_width=True, max_content_height=700),
                       has_arrow=False, halign=Gtk.Align.START)
    menu.set_parent(parent)
    if x is not None:
        place = Gdk.Rectangle()
        place.x, place.y, place.width, place.height = int(x), int(y), 1, 1
        menu.set_pointing_to(place)

    def closed():
        menu.unparent()
        after()
        return False

    def choose(action):
        menu.popdown()
        # After the menu gave the keyboard back.
        GLib.idle_add(lambda: action() and False)

    for item in items:
        if item is None:
            lines.append(Gtk.Box(height_request=12))
            continue
        text, shortcut, action = item
        line = Gtk.Button(child=row(label(text, hexpand=True), label(shortcut, "dim", "small", xalign=1), spacing=36))
        line.add_css_class("choice")
        line.update_property([Gtk.AccessibleProperty.LABEL], [text])
        line.connect("clicked", lambda *_, a=action: choose(a))
        lines.append(line)
    menu.connect("closed", lambda *_: GLib.idle_add(closed))
    menu.popup()
    return menu


def on_menu_request(widget, action):
    """Calls action(x, y) for a right click or a long press."""
    click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
    click.connect("pressed", lambda _g, _n, x, y: action(x, y))
    widget.add_controller(click)
    press = Gtk.GestureLongPress(touch_only=True)
    press.connect("pressed", lambda _g, x, y: action(x, y))
    widget.add_controller(press)


def shortcuts(widget, table):
    """Runs the action for a (modifiers, key) pair before anything inside the widget sees the key."""
    def key(_controller, value, _code, state):
        action = table.get((state & (CTRL | SHIFT | ALT), Gdk.keyval_to_lower(value)))
        return bool(action) and action() is not False

    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", key)
    widget.add_controller(keys)
