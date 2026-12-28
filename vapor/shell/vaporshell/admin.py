"""Asks for a password when an app needs the administrator, through polkit."""

import os
import pwd

from gi.repository import Gio, GLib, Polkit, PolkitAgent

from .panel import Field

_PATH = "/org/shadowvapor/PolicyAgent"
_INTERFACE = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="org.freedesktop.PolicyKit1.AuthenticationAgent">
<method name="BeginAuthentication"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="a{ss}" direction="in"/><arg type="s" direction="in"/><arg type="a(sa{sv})" direction="in"/></method>
<method name="CancelAuthentication"><arg type="s" direction="in"/></method></interface></node>""").interfaces[0]
_POLKIT = "org.freedesktop.PolicyKit1"


class AdminPrompt:
    def __init__(self, panel):
        self._panel = panel
        self._now = None   # (cookie, call, page, session)
        self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self._bus.register_object(_PATH, _INTERFACE, self._called, None, None)
        Gio.bus_watch_name_on_connection(self._bus, _POLKIT, Gio.BusNameWatcherFlags.NONE, self._register, None)

    def _register(self, *_):
        try:
            session = Polkit.UnixSession.new_for_process_sync(os.getpid(), None)
        except GLib.Error:
            return   # not a real login, so nothing can be allowed from here
        subject = ("unix-session", {"session-id": GLib.Variant("s", session.get_session_id())})
        locale = os.environ.get("LANG", "C")
        self._bus.call(_POLKIT, "/org/freedesktop/PolicyKit1/Authority", _POLKIT + ".Authority",
                       "RegisterAuthenticationAgent", GLib.Variant("((sa{sv})ss)", (subject, locale, _PATH)),
                       None, Gio.DBusCallFlags.NONE, -1, None, None)

    def _is_polkit(self, sender):
        owner = self._bus.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "GetNameOwner",
                                    GLib.Variant("(s)", (_POLKIT,)), None, Gio.DBusCallFlags.NONE, -1, None)
        return owner.unpack()[0] == sender

    def _called(self, _bus, sender, _path, _interface, method, arguments, call):
        if not self._is_polkit(sender):
            call.return_dbus_error(_POLKIT + ".Error.Failed", "Only polkit may ask")
        elif method == "CancelAuthentication":
            if self._now and self._now["cookie"] == arguments.unpack()[0]:
                self._finish(False)
            call.return_value(None)
        elif self._now:
            call.return_dbus_error(_POLKIT + ".Error.Failed", "Another question is open")
        else:
            _action, message, _icon, _details, cookie, identities = arguments.unpack()
            users = [who["uid"] for kind, who in identities if kind == "unix-user"]
            mine = os.getuid()
            uid = mine if mine in users or not users else users[0]
            self._now = {"cookie": cookie, "call": call, "uid": uid, "message": message, "session": None}
            self._show("")

    def _show(self, problem):
        user = pwd.getpwuid(self._now["uid"]).pw_name

        def page():
            self._panel.show_form("Permission needed", [Field("password", f"Password for {user}", secret=True)],
                                  self._answer, self._now["message"], action="Allow")
            if problem:
                self._panel.say(f"{problem} {self._now['message']}", bad=True)

        page.cancelled = lambda: self._finish(False)
        if "page" in self._now:
            self._panel.replace(page)
        else:
            self._panel.open(page)
        self._now["page"] = page

    def _answer(self, answers):
        self._panel.say("Checking\u2026")
        session = PolkitAgent.Session.new(Polkit.UnixUser.new(self._now["uid"]), self._now["cookie"])
        self._now["session"] = session
        session.connect("request", lambda s, _text, _echo: s.response(answers["password"]))
        session.connect("completed", self._completed)
        session.initiate()

    def _completed(self, _session, allowed):
        if not self._now:
            return
        if allowed:
            self._finish(True)
        else:
            self._show("That password did not work.")

    def _finish(self, allowed):
        now, self._now = self._now, None
        if not now:
            return
        if allowed:
            now["call"].return_value(None)
        else:
            if now["session"]:
                now["session"].cancel()
            now["call"].return_dbus_error(_POLKIT + ".Error.Cancelled", "Cancelled")
        self._panel.leave(now["page"])
