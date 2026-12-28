"""How the apps talk to the desktop."""

from gi.repository import Gio, GLib

DESKTOP = "org.shadowvapor.Desktop"


def tell_desktop(action, value):
    """Lets the command line know about a click or a change of folder."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    except GLib.Error:
        return
    bus.call(DESKTOP, "/" + DESKTOP.replace(".", "/"), "org.freedesktop.Application", "ActivateAction",
             GLib.Variant("(sava{sv})", (action, [GLib.Variant("s", value)], {})), None,
             Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)
