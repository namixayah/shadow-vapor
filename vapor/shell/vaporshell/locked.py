"""The lock screen."""

import getpass
import os
import pwd
import subprocess
import sys
import threading
import time

from gi.repository import Gdk, GLib, Gtk
from gi.repository import Gtk4SessionLock as SessionLock

from . import look
from .login import check_password


class SignIn:
    """The clock and the password line. Calls done() once the password is right."""

    def __init__(self, done):
        self._done = done
        self._busy = False
        self._clock, self._date = look.label("", "clock"), look.label("", "dim")
        self._name = getpass.getuser()
        user = look.label(pwd.getpwnam(self._name).pw_gecos.split(",")[0] or self._name, "title", margin_top=48)
        self.entry = Gtk.PasswordEntry(placeholder_text="Password", width_request=420, halign=Gtk.Align.START)
        self.entry.add_css_class("line")
        self.entry.connect("activate", lambda *_: self._try())
        self._status = look.label("Enter unlocks", "small", "dim")
        self._body = look.column(self._clock, self._date, user, self.entry, self._status, spacing=8,
                                 valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        picture = Gtk.Picture.new_for_filename(str(look.ART / "city.jpg"))
        picture.set_content_fit(Gtk.ContentFit.COVER)
        self.widget = Gtk.Overlay(child=picture)
        self.widget.add_overlay(self._body)
        self._tick()
        GLib.timeout_add_seconds(5, self._tick)

    def place(self, width):
        self._body.set_margin_start(int(width * 0.36))

    def _tick(self):
        now = GLib.DateTime.new_now_local()
        self._clock.set_text(now.format("%H:%M"))
        self._date.set_text(now.format("%A %-d %B"))
        return True

    def _try(self):
        if self._busy:
            return
        self._busy = True
        password = self.entry.get_text()
        self._status.set_text("Checking\u2026")
        self._status.remove_css_class("hot")

        # Checking takes a moment, so it happens away from the screen's thread.
        def work():
            GLib.idle_add(finished, check_password(self._name, password))

        def finished(right):
            self._busy = False
            if right:
                self._done()
                return
            self.entry.set_text("")
            self._status.set_text("That password did not work.")
            self._status.add_css_class("hot")
            self.entry.grab_focus()

        threading.Thread(target=work, daemon=True).start()


class Lock(Gtk.Application):
    def __init__(self, tell):
        super().__init__(application_id="org.shadowvapor.Lock")
        self._tell = tell
        self._lock = None

    def do_activate(self):
        if self._lock:
            return
        look.start_look()
        self._lock = SessionLock.Instance.new()
        self._lock.connect("monitor", self._cover)
        self._lock.connect("locked", lambda *_: os.write(self._tell, b"1"))
        self._lock.connect("unlocked", lambda *_: self.quit())
        self._lock.connect("failed", lambda *_: self.quit())
        self.hold()
        self._lock.lock()

    def _cover(self, _lock, monitor):
        window = Gtk.Window(application=self)
        window.add_css_class("solid")
        sign_in = SignIn(self._unlock)
        sign_in.place(monitor.get_geometry().width)
        # A screen that was just plugged in says its size a moment later.
        monitor.connect("notify::geometry", lambda m, _: sign_in.place(m.get_geometry().width))
        window.set_child(sign_in.widget)
        self._lock.assign_window_to_monitor(window, monitor)
        sign_in.entry.grab_focus()

    def _unlock(self):
        self._lock.unlock()
        # Wait for the compositor to hear it before leaving.
        Gdk.Display.get_default().sync()


def main():
    """Covers the screen, then leaves the lock running and returns, so that sleep can go ahead."""
    if len(sys.argv) > 1:
        return Lock(int(sys.argv[1])).run(sys.argv[:1])
    ready, tell = os.pipe()
    if os.fork():
        os.close(tell)
        return 0 if os.read(ready, 1) else 1
    os.setsid()
    # Vapor stays locked if the lock crashes, so there has to be a new one to unlock it.
    while subprocess.run([sys.argv[0], str(tell)], pass_fds=[tell], check=False).returncode < 0:
        time.sleep(0.5)
    return 0
