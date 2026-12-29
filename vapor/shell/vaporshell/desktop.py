"""The desktop itself: background, top bar, command line, panels and services."""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from gi.repository import Gdk, Gio, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

from . import compositor, look
from .admin import AdminPrompt
from .bluetooth import Bluetooth
from .console import Console
from .defaults import ShowInFolder
from .folders import Folders
from .look import label
from .network import Networks
from .notices import Notices
from .pages import Pages
from .panel import Field, Item, Panel
from .search import Match, finds, path_text
from .system import GB, OPACITY, Battery, memory, saved_screens, saved_sizes

APP_ID = "org.shadowvapor.Desktop"
SHELL_ID = "org.shadowvapor.Shell"
FILE_LIMIT = 4000


def start(command):
    """Runs a program on its own, so that it outlives the desktop."""
    subprocess.Popen(["/bin/sh", "-c", command], start_new_session=True, cwd=Path.home())


def tell_app(app_id, action, value, fallback):
    """Sends an action to a running app, or starts the app when it is not running."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    path = "/" + app_id.replace(".", "/")
    arguments = GLib.Variant("(sava{sv})", (action, [GLib.Variant("s", value)], {}))

    def sent(_bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error:
            fallback()

    bus.call(app_id, path, "org.freedesktop.Application", "ActivateAction", arguments, None,
             Gio.DBusCallFlags.NO_AUTO_START, 3000, None, sent)


class Desktop(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self._files = []

    def do_startup(self):
        Gtk.Application.do_startup(self)
        look.start_look()
        for name, function in (("clicked", self._clicked), ("panel", self._open_panel), ("folder", self._set_folder)):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
            action.connect("activate", lambda _a, value, f=function: f(value.get_string()))
            self.add_action(action)

    def do_activate(self):
        if hasattr(self, "panel"):
            return
        self._backgrounds, self._folders = {}, {}
        self.panel = Panel(self)
        self.notices = Notices(self)
        self.networks = Networks(self._network_changed)
        self.bluetooth = Bluetooth(self._bluetooth_changed, self._pairing_question)
        self.pages = Pages(self.panel, self.networks, self.bluetooth, self.notices, start, self.run_line)
        self._build_bar()
        self.console = Console(self, self._things, self.run_line)
        AdminPrompt(self.panel)
        self._show_in_folder = ShowInFolder(self.open_files)
        monitors = Gdk.Display.get_default().get_monitors()
        monitors.connect("items-changed", lambda *_: self._arrange())
        self._arrange()
        self.battery = Battery(self._battery_changed)
        self.watcher = compositor.Watcher(self._state_changed, self._event)
        opacity = saved_sizes().get(OPACITY)
        if opacity:
            compositor.ask(f"opacity {float(opacity)}")
        self._tick()
        GLib.timeout_add_seconds(2, self._tick)
        self._network_changed()
        self._read_files()
        GLib.timeout_add_seconds(60, self._read_files)

    # Background and top bar

    def _arrange(self):
        monitors = list(Gdk.Display.get_default().get_monitors())
        for monitor, window in list(self._backgrounds.items()):
            if monitor not in monitors:
                window.destroy()
                del self._backgrounds[monitor]
                self._folders.pop(monitor).close()
        edges = [LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT]
        for monitor in monitors:
            if monitor not in self._backgrounds:
                window = look.layer(self, "vapor-background", LayerShell.Layer.BACKGROUND, edges, zone=-1)
                window.add_css_class("solid")
                LayerShell.set_monitor(window, monitor)
                window.set_child(Gtk.Picture.new_for_filename(str(look.ART / "city.jpg")))
                window.get_child().set_content_fit(Gtk.ContentFit.COVER)
                window.present()
                self._backgrounds[monitor] = window
                self._folders[monitor] = Folders(self, monitor)
                size = saved_sizes().get(monitor.get_connector())
                if size:
                    start(f"wlr-randr --output {shlex.quote(monitor.get_connector())} --scale {float(size)}")
                monitor.connect("notify::geometry", lambda *_: self._arrange())
        self._place_screens({monitor.get_connector() for monitor in monitors})

    @staticmethod
    def _place_screens(connected):
        """Puts screens where they were chosen to be, also when one is plugged in again."""
        chosen = saved_screens()
        now = {screen["name"]: screen for screen in (compositor.ask("state") or {}).get("screens", [])}
        for name in connected & now.keys():
            if name == chosen.get("main") and not now[name]["main"]:
                compositor.ask(f"main {name}")
            side = chosen.get("sides", {}).get(name)
            if side and side != now[name]["side"]:
                compositor.ask(f"place {name} {side}")

    def _build_bar(self):
        edge = LayerShell.Edge
        self._bar = look.layer(self, "vapor-bar", LayerShell.Layer.TOP, [edge.TOP, edge.LEFT, edge.RIGHT], zone=44)
        self._place = label("Home", "small")
        self._mode = look.button("Mouse on", lambda: compositor.ask("mouse toggle"), "small", "dim")
        self._note = label("", "small", "ember", hexpand=True)
        self._network = look.button("Offline", lambda: (self.pages.scan(), None), "small", "dim")
        self._hide = look.button("Minimize", lambda: compositor.ask("minimize"), "small", "tide")
        self._size = look.button("Maximize", lambda: compositor.ask("maximize"), "small", "tide")
        self._send = look.button("Other screen", lambda: compositor.ask("send"), "small", "tide")
        self._shut = look.button("Close", lambda: compositor.ask("close"), "small", "tide")
        for thing in (self._hide, self._size, self._send, self._shut):
            thing.set_visible(False)
        self._touch = look.button("Touch on", lambda: compositor.ask("touch toggle"), "small", "dim")
        self._memory, self._battery = label("", "small", "dim"), label("", "small", "dim", visible=False)
        self._clock = look.button("", lambda: self.panel.open(self.pages.notice_list), "small")
        box = look.row(
            self._place, self._mode, self._note,
            self._hide, self._size, self._send, self._shut,
            look.button("Type", lambda: compositor.ask("console on"), "small", "dim"),
            look.button("Windows", lambda: compositor.ask("overview toggle"), "small", "dim"),
            look.button("Settings", lambda: self.panel.open(self.pages.settings), "small", "dim"),
            self._touch, self._network, self._memory, self._battery, self._clock, spacing=22)
        box.set_margin_start(24)
        box.set_margin_end(24)
        box.set_size_request(-1, 44)
        self._bar.set_child(box)
        self._bar.present()

    def _tick(self):
        used, total = memory()
        self._memory.set_text(f"{used / GB:.1f} of {total / GB:.0f} GB")
        self._clock.set_label(GLib.DateTime.new_now_local().format("%a %-d %b  %H:%M"))
        return True

    def _battery_changed(self, text, low):
        self._battery.set_visible(text is not None)
        self._battery.set_text(text or "")
        (self._battery.add_css_class if low else self._battery.remove_css_class)("hot")
        if low and not getattr(self, "_warned", False):
            self.notices.show("Battery is low", text, urgent=True)
        self._warned = low

    def _state_changed(self, state):
        self._mode.set_label("Mouse off" if state["mode"] == "keys" else "Mouse held on" if state["mouse_stays"] else "Mouse on")
        for folders in self._folders.values():
            folders.update(state["windows"])
        self._touch.set_label("Touch on" if state["touch"] else "Touch off")
        self.console.set_open(state["console"])
        front = next((w for w in state["windows"] if w["front"]), None)
        self._hide.set_visible(front is not None)
        self._size.set_visible(front is not None)
        self._size.set_label("Restore" if front and front["maximized"] else "Maximize")
        self._send.set_visible(front is not None and len(state["screens"]) > 1)
        self._shut.set_visible(front is not None)

    def _event(self, name):
        if name == "mouse-is-off":
            self._note.set_text("The mouse is off while you type. Windows+M turns it on, Alt+Tab changes window.")
            GLib.timeout_add_seconds(4, lambda: self._note.set_text(""))

    # Searching and running

    def _things(self):
        out = [Match("Settings", "every setting", "settings", action=lambda: self.panel.open(self.pages.settings))]
        out += [Match(name, f"setting: {words}", f"settings {name.lower()}", action=lambda p=page: self.panel.open(p)) for name, words, page in self.pages.all()]
        for window in self.watcher.state["windows"]:
            out.append(Match(window["title"] or window["app"], "open window", "Alt+Tab", action=lambda w=window: compositor.ask(f"activate {w['id']}")))
        out.append(Match("Mouse on or off", "keep the mouse on while typing", "Windows+M", action=lambda: compositor.ask("mouse toggle")))
        out.append(Match("Minimize", "make the window a folder on the background", "Windows+Down", action=lambda: compositor.ask("minimize")))
        out.append(Match("See all windows", "windows", "Windows+Tab", action=lambda: compositor.ask("overview on")))
        for app in Gio.AppInfo.get_all():
            if app.should_show():
                command = re.sub(r"\s*%\w", "", app.get_commandline() or "").rsplit("/", 1)[-1]
                out.append(Match(app.get_display_name(), "app", command, action=lambda a=app: self._launch(a)))
        return out + self._files

    def _read_files(self):
        """Lists files a few folders deep, in the background, so searching never waits for the disk."""
        def work(task, _source, _data, _cancel):
            home, out = Path.home(), []
            queue = [(home, 0)]
            while queue and len(out) < FILE_LIMIT:
                folder, depth = queue.pop(0)
                try:
                    entries = sorted(os.scandir(folder), key=lambda e: e.name)
                except OSError:
                    continue
                for entry in entries:
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    is_folder = entry.is_dir()
                    where = path_text(folder)
                    command = ("cd " if is_folder else "xdg-open ") + path_text(entry.path)
                    out.append((entry.name, f"{'folder' if is_folder else 'file'} in {where}", command, entry.path, is_folder))
                    if is_folder and depth < 3:
                        queue.append((entry.path, depth + 1))
            GLib.idle_add(finished, out)
            task.return_boolean(True)

        def finished(found):
            self._files = [
                Match(name, kind, command, action=(lambda p=path: self.open_files(p)) if is_folder else (lambda p=path: self._open_file(p)))
                for name, kind, command, path, is_folder in found]
            return False

        Gio.Task.new(None, None, None).run_in_thread(work)
        return True

    def _open_file(self, path):
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), self._context())
        except GLib.Error:
            self.run_line(f"nano {path_text(path)}")

    def open_files(self, folder):
        tell_app("org.shadowvapor.Files", "folder", folder, lambda: start(f"vapor-files {shlex.quote(folder)}"))

    @staticmethod
    def _context():
        return Gdk.Display.get_default().get_app_launch_context()

    def _launch(self, app):
        try:
            app.launch([], self._context())
        except GLib.Error as error:
            self.notices.show(f"{app.get_display_name()} did not open", error.message, urgent=True)

    def run_line(self, line):
        """Apps with windows open on their own. Everything else goes to the shell."""
        words = line.split()
        if words[0] == "settings":
            self._open_panel(" ".join(words[1:]))
            return
        if len(words) == 1:
            for app in Gio.AppInfo.get_all():
                if os.path.basename(app.get_executable() or "") == words[0] and isinstance(app, Gio.DesktopAppInfo) and not app.get_boolean("Terminal"):
                    self._launch(app)
                    return
        tell_app(SHELL_ID, "run", line, lambda: start(f"vapor-term --run {shlex.quote(line)}"))

    def _clicked(self, command):
        self.console.clicked(command)

    def _set_folder(self, folder):
        self.console.set_folder(folder)
        self._place.set_text("Home" if folder == str(Path.home()) else path_text(folder))

    def _open_panel(self, name):
        page = next((p for n, words, p in self.pages.all() if name and finds(Match(n, words, ""), name)), self.pages.settings)
        self.panel.open(page)

    # Services

    def _network_changed(self):
        self._network.set_label(self.networks.summary())
        self.panel.refresh(self.pages.wifi)

    def _bluetooth_changed(self):
        self.panel.refresh(self.pages.bluetooth_devices)

    def _pairing_question(self, kind, name, code, answer):
        if kind == "stop":
            if getattr(self, "_pairing", None):
                self.panel.leave(self._pairing)
            return
        answered = []

        def give(value):
            if not answered:
                answered.append(True)
                self.panel.leave(page)
                answer(value)

        def page():
            if kind == "type":
                self.panel.show_form(f"Pair with {name}", [Field("code", "Code from the device")], lambda a: give(a["code"]), action="Pair")
            elif kind == "show":
                self.panel.show_list(f"Pair with {name}", [Item("Done", act=lambda: give(""))], f"Type {code} on {name}, then Enter.")
            else:
                text = f"Does {name} show {code}?" if kind == "same" else f"Let {name} connect?"
                self.panel.show_list(f"Pair with {name}", [Item("Yes", act=lambda: give("")), Item("No", act=lambda: give(None))], text)

        page.cancelled = lambda: give(None)
        self._pairing = page
        self.panel.open(page)


def main():
    return Desktop().run(sys.argv[:1])
