"""The folders on the background: one for every window that is not in front."""

import cairo
from gi.repository import Gdk, Gio, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

from . import compositor, look
from .look import label

WIDTH, HEIGHT = 120, 108  # the compositor leaves a little more room than this


def _color(text):
    color = Gdk.RGBA()
    color.parse(text)
    return color


def app_name(app_id):
    app = None
    for name in (app_id, app_id.lower()):
        try:
            app = app or Gio.DesktopAppInfo.new(f"{name}.desktop")
        except TypeError:
            pass
    return app.get_display_name() if app else app_id.rsplit(".", 1)[-1].capitalize()


class Icon(Gtk.DrawingArea):
    """A folder as a faint shape of light, so that text on top of it stays readable."""

    def __init__(self):
        super().__init__(content_width=64, content_height=46, halign=Gtk.Align.CENTER)
        self.set_draw_func(self._draw)

    def _draw(self, _area, pen, width, height, *_):
        tide = _color(look.TIDE)

        def shape(points, alpha):
            pen.set_source_rgba(tide.red, tide.green, tide.blue, alpha)
            for x, y in points:
                pen.line_to(x * width, y * height)
            pen.close_path()
            pen.fill()

        shape([(0, 0), (0.38, 0), (0.48, 0.16), (1, 0.16), (1, 0.34), (0, 0.34)], 0.5)
        light = cairo.LinearGradient(0, 0.4 * height, 0, height)
        light.add_color_stop_rgba(0, tide.red, tide.green, tide.blue, 0.42)
        light.add_color_stop_rgba(1, tide.red, tide.green, tide.blue, 0.14)
        pen.set_source(light)
        pen.rectangle(0, 0.4 * height, width, 0.6 * height)
        pen.fill()


class Folder(Gtk.Button):
    def __init__(self, window_id):
        super().__init__(focus_on_click=False, focusable=False)
        self.add_css_class("folder")
        self.set_size_request(WIDTH, HEIGHT)
        self._name = label("", "small", xalign=0.5, max_width_chars=1, hexpand=True)
        self._title = label("", "tiny", "dim", xalign=0.5, max_width_chars=1, hexpand=True)
        self.set_child(look.column(Icon(), self._name, self._title, spacing=3, valign=Gtk.Align.CENTER))
        self.connect("clicked", lambda *_: compositor.ask(f"activate {window_id}"))

    def show(self, window):
        name = app_name(window["app"] or "Window")
        title = window["title"] if window["title"] != name else ""
        self._name.set_text(name)
        self._title.set_text(title)
        self.set_tooltip_text(None)
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{name} {title}".strip()])


class Folders:
    """The folders on one screen. Clicks next to a folder go to what is underneath."""

    def __init__(self, application, monitor):
        edge = LayerShell.Edge
        self._monitor, self._folders, self._spots = monitor, {}, []
        self._field = Gtk.Fixed()
        self.window = look.layer(application, "vapor-folders", LayerShell.Layer.BOTTOM,
                                 [edge.TOP, edge.BOTTOM, edge.LEFT, edge.RIGHT], zone=-1)
        LayerShell.set_monitor(self.window, monitor)
        self.window.set_child(self._field)
        self.window.connect("map", lambda *_: self._take_clicks())

    def update(self, windows):
        name = self._monitor.get_connector()
        places = {w["id"]: w for w in windows if "folder" in w and w["screen"] == name}
        for window_id in list(self._folders.keys() - places.keys()):
            self._field.remove(self._folders.pop(window_id))
        self._spots = []
        for window_id, window in places.items():
            x, y = window["folder"][0] - WIDTH // 2, window["folder"][1] - HEIGHT // 2
            self._spots.append((x, y))
            if window_id not in self._folders:
                self._folders[window_id] = Folder(window_id)
                self._field.put(self._folders[window_id], x, y)
            else:
                self._field.move(self._folders[window_id], x, y)
            self._folders[window_id].show(window)
        self.window.set_visible(bool(self._spots))
        self._take_clicks()

    def _take_clicks(self):
        surface = self.window.get_surface()
        if surface:
            surface.set_input_region(cairo.Region([cairo.RectangleInt(x, y, WIDTH, HEIGHT) for x, y in self._spots]))

    def close(self):
        self.window.destroy()
