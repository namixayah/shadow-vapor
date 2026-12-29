"""Colours, lettering and window helpers shared by every part of the desktop."""

import os
from pathlib import Path

from gi.repository import Gdk, Gtk, Pango
from gi.repository import Gtk4LayerShell as LayerShell

ART = Path(os.environ.get("VAPOR_ART", Path(__file__).resolve().parent.parent / "art"))

DEEP, ICE, MIST, TIDE, EMBER, HOT = "#01050a", "#e6f7ff", "#9cc3d6", "#6cd3ff", "#8ff5d0", "#ffb596"

CSS = f"""
window {{ background: none; color: {ICE}; font-family: "M PLUS 1 Code", "M+ 1 Code", monospace;
  font-size: 16px; text-shadow: 0 0 6px {DEEP}; }}
window.solid {{ background: {DEEP}; }}
button, entry, text, textview, list, row, scrolledwindow, flowbox, flowboxchild {{ background: none; border: none;
  box-shadow: none; outline: none; color: inherit; padding: 0; min-height: 0; border-radius: 0; }}
button {{ min-height: 40px; font-weight: 400; text-shadow: inherit; }}
button:hover, button:focus-visible {{ color: {EMBER}; }}
entry {{ caret-color: {EMBER}; }}
entry > text > placeholder {{ color: {MIST}; }}
entry > text > selection {{ background: {TIDE}; color: {DEEP}; }}
.small {{ font-size: 14px; }}
.tiny {{ font-size: 12px; }}
.dim {{ color: {MIST}; }}
.tide {{ color: {TIDE}; }}
.ember {{ color: {EMBER}; }}
.hot {{ color: {HOT}; }}
.title {{ font-size: 24px; font-weight: 300; }}
.ghost {{ color: #5f8ca3; }}
.line {{ font-size: 22px; }}
.typing {{ background: linear-gradient(to bottom, alpha({DEEP}, 0), alpha({DEEP}, 0.94) 40px); }}
.folder {{ padding: 0; }}
.folder:hover {{ background: alpha({TIDE}, 0.12); }}
.panel {{ background: alpha({DEEP}, 0.93); padding: 28px 36px; }}
.choice {{ padding: 5px 12px; }}
.choice.on {{ background: alpha({TIDE}, 0.16); color: {EMBER}; }}
.field {{ padding: 3px 0; }}
.notice {{ background: alpha({DEEP}, 0.88); padding: 14px 20px; }}
popover > contents {{ background: alpha({DEEP}, 0.95); border: none; border-radius: 0; box-shadow: none; padding: 12px;
  color: {ICE}; font-family: "M PLUS 1 Code", "M+ 1 Code", monospace; font-size: 15px; }}
popover .choice {{ min-height: 30px; }}
popover .choice:hover, popover .choice:focus {{ background: alpha({TIDE}, 0.16); color: {EMBER}; }}
paned > separator {{ background: alpha({TIDE}, 0.25) content-box; min-width: 1px; min-height: 1px; padding: 7px; }}
vte-terminal {{ background: none; }}
progressbar trough {{ background: alpha({TIDE}, 0.2); min-height: 8px; border: none; border-radius: 0; }}
progressbar progress {{ background: {ICE}; min-height: 8px; border: none; border-radius: 0; }}
progressbar.hot progress {{ background: {HOT}; }}
levelbar {{ min-height: 0; }}
scrollbar {{ background: none; border: none; }}
scrollbar slider {{ background: #2a5469; border: none; border-radius: 0; min-width: 4px; }}
.clock {{ font-size: 96px; font-weight: 100; }}
"""


def start_look():
    provider = Gtk.CssProvider()
    provider.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def label(text="", *classes, **properties):
    """Text that is cut short rather than pushing its neighbours away."""
    properties.setdefault("xalign", 0)
    properties.setdefault("ellipsize", Pango.EllipsizeMode.END)
    item = Gtk.Label(label=text, **properties)
    for name in classes:
        item.add_css_class(name)
    return item


def button(text, action, *classes):
    item = Gtk.Button(label=text, focus_on_click=False)
    item.add_css_class("flat")
    for name in classes:
        item.add_css_class(name)
    item.connect("clicked", lambda *_: action())
    return item


def row(*children, spacing=16, **properties):
    box = Gtk.Box(spacing=spacing, **properties)
    for child in children:
        box.append(child)
    return box


def column(*children, spacing=0, **properties):
    return row(*children, spacing=spacing, orientation=Gtk.Orientation.VERTICAL, **properties)


def clear(box):
    while child := box.get_first_child():
        box.remove(child)


def layer(application, name, place, edges=(), zone=0, keys=LayerShell.KeyboardMode.NONE):
    """A window that belongs to the desktop itself rather than to an app."""
    window = Gtk.Window(application=application)
    LayerShell.init_for_window(window)
    LayerShell.set_namespace(window, name)
    LayerShell.set_layer(window, place)
    LayerShell.set_keyboard_mode(window, keys)
    LayerShell.set_exclusive_zone(window, zone)
    for edge in edges:
        LayerShell.set_anchor(window, edge, True)
    return window
