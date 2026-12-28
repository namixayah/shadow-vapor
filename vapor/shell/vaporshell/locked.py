"""The lock screen and the login screen, which look the same."""

import getpass
import os
import pwd
import subprocess
import sys
import threading
from pathlib import Path

from gi.repository import Gdk, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell
from gi.repository import Gtk4SessionLock as SessionLock

from . import look
from .login import Greetd, check_password

LAST_USER = Path("/var/lib/vapor/last-user")


class SignIn:
    """The clock and the password line. `check(user, password)` returns None or what went wrong."""

    def __init__(self, users, check, done, extra=()):
        self._users, self._check, self._done = users, check, done
        self._busy = False
        self._at = 0
        self._clock, self._date = look.label("", "clock"), look.label("", "dim")
        self._user = look.button("", self._next_user, "title")
        self._user.set_halign(Gtk.Align.START)
        self.entry = Gtk.PasswordEntry(placeholder_text="Password", show_peek_icon=False, width_request=420, halign=Gtk.Align.START)
        self.entry.add_css_class("line")
        self.entry.connect("activate", lambda *_: self._try())
        self._status = look.label("Enter signs in", "small", "dim")
        middle = look.column(self._clock, self._date, self._user, self.entry, self._status, spacing=8,
                             valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        self._user.set_margin_top(48)
        body = look.column(middle, look.row(*extra, spacing=28), margin_start=0, margin_bottom=36)
        middle.set_vexpand(True)
        self.widget = Gtk.Overlay(child=Gtk.Picture.new_for_filename(str(look.ART / "city.jpg")))
        self.widget.get_child().set_content_fit(Gtk.ContentFit.COVER)
        body.set_halign(Gtk.Align.START)
        self.widget.add_overlay(body)
        self._body = body
        self._tick()
        GLib.timeout_add_seconds(5, self._tick)
        self._show_user()

    def place(self, width):
        self._body.set_margin_start(int(width * 0.36))

    def _tick(self):
        now = GLib.DateTime.new_now_local()
        self._clock.set_text(now.format("%H:%M"))
        self._date.set_text(now.format("%A %-d %B"))
        return True

    def _show_user(self):
        name = self._users[self._at]
        self._user.set_label(pwd.getpwnam(name).pw_gecos.split(",")[0] or name)
        self._user.set_sensitive(len(self._users) > 1)

    def _next_user(self):
        self._at = (self._at + 1) % len(self._users)
        self._show_user()
        self.entry.grab_focus()

    def _try(self):
        if self._busy:
            return
        self._busy = True
        user, password = self._users[self._at], self.entry.get_text()
        self._status.set_text("Checking\u2026")
        self._status.remove_css_class("hot")

        def work():
            try:
                problem = self._check(user, password)
            except (OSError, ValueError) as error:
                problem = str(error)
            GLib.idle_add(finished, problem)

        def finished(problem):
            self._busy = False
            if problem is None:
                self._done(user)
            else:
                self.entry.set_text("")
                self._status.set_text(problem)
                self._status.add_css_class("hot")
                self.entry.grab_focus()

        threading.Thread(target=work, daemon=True).start()


class Lock(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.shadowvapor.Lock")
        self._lock = None

    def do_activate(self):
        if self._lock:
            return
        look.start_look()
        self._windows = {}
        self._lock = SessionLock.Instance.new()
        self._lock.connect("monitor", self._cover)
        self._lock.connect("unlocked", lambda *_: self.quit())
        self._lock.connect("failed", lambda *_: self.quit())
        self.hold()
        self._lock.lock()

    def _cover(self, _lock, monitor):
        window = Gtk.Window(application=self)
        window.add_css_class("solid")

        def check(user, password):
            return None if check_password(user, password) else "That password did not work."

        sign_in = SignIn([getpass.getuser()], check, lambda _user: self._unlock())
        sign_in.place(monitor.get_geometry().width)
        window.set_child(sign_in.widget)
        self._lock.assign_window_to_monitor(window, monitor)
        sign_in.entry.grab_focus()

    def _unlock(self):
        self._lock.unlock()
        # Wait for the compositor to hear it before leaving.
        Gdk.Display.get_default().sync()


def people():
    """Users who can sign in, the last one first."""
    names = [p.pw_name for p in pwd.getpwall() if 1000 <= p.pw_uid < 60000 and not p.pw_shell.endswith(("nologin", "false"))]
    try:
        last = LAST_USER.read_text().strip()
    except OSError:
        last = ""
    return sorted(names, key=lambda n: (n != last, n)) or ["root"]


class Greeter(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.shadowvapor.Greeter")

    def do_activate(self):
        look.start_look()
        session = os.environ.get("VAPOR_SESSION", "vapor-session").split()
        edges = [LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT]
        window = look.layer(self, "vapor-login", LayerShell.Layer.TOP, edges, zone=-1, keys=LayerShell.KeyboardMode.EXCLUSIVE)
        window.add_css_class("solid")

        def power(verb):
            subprocess.run(["systemctl", verb], check=False)

        sign_in = SignIn(people(), lambda user, password: Greetd().sign_in(user, password, session), self._welcome, [
            look.button("Sleep", lambda: power("suspend"), "dim"), look.button("Restart", lambda: power("reboot"), "dim"),
            look.button("Shut down", lambda: power("poweroff"), "dim")])
        sign_in.place(list(Gdk.Display.get_default().get_monitors())[0].get_geometry().width)
        window.set_child(sign_in.widget)
        window.present()
        sign_in.entry.grab_focus()

    def _welcome(self, user):
        try:
            LAST_USER.write_text(user)
        except OSError:
            pass
        self.quit()
        # greetd starts the desktop once this whole session has ended.
        from .compositor import ask
        ask("exit")


def main(kind):
    return {"lock": Lock, "greeter": Greeter}[kind]().run(sys.argv[:1])
