"""The parts of the Vapor desktop you see: background, top bar, command line and panels."""

import contextlib
from ctypes import CDLL

import gi

# The layer-shell library only works when it is loaded before GTK.
with contextlib.suppress(OSError):
    CDLL("libgtk4-layer-shell.so.0")

for _name, _version in {
    "Gdk": "4.0", "Gtk": "4.0", "Gtk4LayerShell": "1.0", "Gtk4SessionLock": "1.0", "NM": "1.0",
    "Polkit": "1.0", "PolkitAgent": "1.0", "Vte": "3.91",
}.items():
    with contextlib.suppress(ValueError):
        gi.require_version(_name, _version)
