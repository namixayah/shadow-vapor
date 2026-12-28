"""How the apps talk to the desktop."""

import functools

from gi.repository import Gio, GLib

DESKTOP = "org.shadowvapor.Desktop"


@functools.cache
def _session():
    """Kept, because a connection that nobody holds closes before it has sent anything."""
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION)
    except GLib.Error:
        return None


def tell_desktop(action, value):
    """Lets the command line know about a click or a change of folder."""
    bus = _session()
    if not bus:
        return
    bus.call(DESKTOP, "/" + DESKTOP.replace(".", "/"), "org.freedesktop.Application", "ActivateAction",
             GLib.Variant("(sava{sv})", (action, [GLib.Variant("s", value)], {})), None,
             Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)
