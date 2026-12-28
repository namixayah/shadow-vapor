"""Receives notifications from apps, over the usual desktop interface."""

import re
from dataclasses import dataclass, field

from gi.repository import Gio, GLib
from gi.repository import Gtk4LayerShell as LayerShell

from . import look

_INTERFACE = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="GetCapabilities"><arg type="as" direction="out"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/>
<arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal></interface></node>""").interfaces[0]
_PATH = "/org/freedesktop/Notifications"
KEPT = 30
EXPIRED, DISMISSED, CLOSED = 1, 2, 3


@dataclass
class Notice:
    number: int
    app: str
    summary: str
    body: str
    actions: list = field(default_factory=list)
    urgent: bool = False


def plain(text):
    """Apps may send simple HTML. Only the words are shown."""
    text = re.sub(r"<[^>]*>", "", text)
    for name, sign in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&")):
        text = text.replace(name, sign)
    return text


class Notices:
    def __init__(self, application):
        self._app = application
        self._bus = None
        self._next = 0
        self._shown = {}
        self.past = []
        self.quiet = False
        self._window = look.layer(application, "vapor-notices", LayerShell.Layer.OVERLAY,
                                  [LayerShell.Edge.TOP, LayerShell.Edge.RIGHT])
        LayerShell.set_margin(self._window, LayerShell.Edge.RIGHT, 24)
        self._box = look.column(spacing=10)
        self._window.set_child(self._box)
        Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.Notifications", Gio.BusNameOwnerFlags.REPLACE,
                         self._got_bus, None, None)

    def _got_bus(self, bus, _name):
        self._bus = bus
        bus.register_object(_PATH, _INTERFACE, self._called, None, None)

    def _called(self, _bus, _sender, _path, _interface, method, arguments, call):
        if method == "Notify":
            app, replaces, _icon, summary, body, actions, hints, timeout = arguments.unpack()
            urgent = hints.get("urgency", 1) == 2
            number = self._add(Notice(replaces, app, plain(summary), plain(body), actions, urgent), timeout)
            call.return_value(GLib.Variant("(u)", (number,)))
        elif method == "CloseNotification":
            self._hide(arguments.unpack()[0], CLOSED)
            call.return_value(None)
        elif method == "GetCapabilities":
            call.return_value(GLib.Variant("(as)", (["body", "actions", "persistence"],)))
        else:
            call.return_value(GLib.Variant("(ssss)", ("Vapor", "Shadow Vapor", "0.1.0", "1.2")))

    def show(self, summary, body, urgent=False):
        """A notice from the desktop itself."""
        return self._add(Notice(0, "", summary, body, [], urgent), -1)

    def _add(self, notice, timeout):
        if not notice.number:
            self._next += 1
            notice.number = self._next
        self._hide(notice.number, None)
        self.past = [notice, *(n for n in self.past if n.number != notice.number)][:KEPT]
        if self.quiet and not notice.urgent:
            return notice.number
        text = look.column(look.label(notice.summary, "ember"), spacing=4, width_request=360)
        if notice.body:
            text.append(look.label(notice.body, "small", wrap=True, lines=4, max_width_chars=44))
        text.add_css_class("notice")
        tap = look.Gtk.GestureClick()
        tap.connect("released", lambda *_: self.choose(notice))
        text.add_controller(tap)
        self._box.append(text)
        timer = 0
        if not notice.urgent and timeout != 0:
            timer = GLib.timeout_add(timeout if timeout > 0 else 5000, self._expire, notice.number)
        self._shown[notice.number] = (text, timer)
        self._window.present()
        return notice.number

    def _expire(self, number):
        widget, _ = self._shown[number]
        self._shown[number] = (widget, 0)
        self._hide(number, EXPIRED)
        return False

    def _hide(self, number, reason):
        widget, timer = self._shown.pop(number, (None, 0))
        if not widget:
            return
        if timer:
            GLib.source_remove(timer)
        self._box.remove(widget)
        if not self._shown:
            self._window.set_visible(False)
        else:
            self._window.set_default_size(-1, -1)
        if reason:
            self._signal("NotificationClosed", GLib.Variant("(uu)", (number, reason)))

    def _signal(self, name, arguments):
        if self._bus:
            self._bus.emit_signal(None, _PATH, "org.freedesktop.Notifications", name, arguments)

    def choose(self, notice):
        """Does what the notice offers, which usually opens the app it came from."""
        names = notice.actions[::2]
        if names:
            self._signal("ActionInvoked", GLib.Variant("(us)", (notice.number, "default" if "default" in names else names[0])))
        self._hide(notice.number, DISMISSED)
        self.past = [n for n in self.past if n is not notice]

    def forget(self):
        for number in list(self._shown):
            self._hide(number, DISMISSED)
        self.past = []
