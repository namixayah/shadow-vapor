"""Bluetooth through BlueZ, including the questions some devices ask while pairing."""

from dataclasses import dataclass

from gi.repository import Gio, GLib

_BLUEZ = "org.bluez"
_AGENT_PATH = "/org/shadowvapor/agent"
_AGENT = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="org.bluez.Agent1">
<method name="Release"/><method name="Cancel"/>
<method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
<method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
<method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>""").interfaces[0]


@dataclass
class Device:
    path: str
    name: str
    detail: str
    paired: bool
    connected: bool


class Bluetooth:
    """`question(kind, device name, code, answer)` asks the person and calls answer(value or None)."""

    def __init__(self, on_change, question):
        self._on_change, self._question = on_change, question
        self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self._bus.register_object(_AGENT_PATH, _AGENT, self._asked, None, None)
        self._manager = None
        Gio.DBusObjectManagerClient.new_for_bus(
            Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, _BLUEZ, "/",
            None, None, None, self._ready)

    def _ready(self, _source, result):
        try:
            self._manager = Gio.DBusObjectManagerClient.new_for_bus_finish(result)
        except GLib.Error:
            return
        for signal in ("object-added", "object-removed", "interface-proxy-properties-changed"):
            self._manager.connect(signal, lambda *_: self._on_change())
        self._manager.connect("notify::name-owner", lambda *_: self._register())
        self._register()

    def _register(self):
        self._on_change()
        if not self._manager.get_name_owner():
            return
        arguments = GLib.Variant("(os)", (_AGENT_PATH, "KeyboardDisplay"))
        self._call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", arguments,
                   lambda _m: self._call("/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent",
                                         GLib.Variant("(o)", (_AGENT_PATH,))))

    def _call(self, path, interface, method, arguments=None, done=None, timeout=60000):
        def finished(bus, result):
            message = None
            try:
                bus.call_finish(result)
            except GLib.Error as error:
                message = Gio.dbus_error_get_remote_error(error) or error.message
            if done:
                done(message)

        self._bus.call(_BLUEZ, path, interface, method, arguments, None, Gio.DBusCallFlags.NONE, timeout, None, finished)

    def _objects(self, interface):
        if not self._manager:
            return
        for item in self._manager.get_objects():
            proxy = item.get_interface(interface)
            if proxy:
                yield proxy

    @staticmethod
    def _get(proxy, name, default=None):
        value = proxy.get_cached_property(name)
        return value.unpack() if value else default

    def _adapter(self):
        return next(self._objects("org.bluez.Adapter1"), None)

    def present(self):
        return self._adapter() is not None

    def powered(self):
        adapter = self._adapter()
        return bool(adapter and self._get(adapter, "Powered", False))

    def discovering(self):
        adapter = self._adapter()
        return bool(adapter and self._get(adapter, "Discovering", False))

    def problem(self):
        if not self.present():
            return "No Bluetooth adapter was found."
        return None if self.powered() else "Bluetooth is off."

    def toggle(self):
        adapter = self._adapter()
        value = GLib.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", GLib.Variant("b", not self.powered())))
        self._call(adapter.get_object_path(), "org.freedesktop.DBus.Properties", "Set", value)

    def look(self, on):
        """Looks for new devices while the panel is open."""
        if self.powered() and on != self.discovering():
            self._call(self._adapter().get_object_path(), "org.bluez.Adapter1", "StartDiscovery" if on else "StopDiscovery")

    def devices(self):
        out = []
        for proxy in self._objects("org.bluez.Device1"):
            name = self._get(proxy, "Name")
            if not name:
                continue
            battery = proxy.get_object().get_interface("org.bluez.Battery1")
            detail = f"{self._get(battery, 'Percentage', 0)}% battery" if battery else ""
            out.append(Device(proxy.get_object_path(), name, detail, self._get(proxy, "Paired", False), self._get(proxy, "Connected", False)))
        return sorted(out, key=lambda d: (not d.connected, not d.paired, d.name.lower()))

    def forget(self, device):
        self._call(self._adapter().get_object_path(), "org.bluez.Adapter1", "RemoveDevice", GLib.Variant("(o)", (device.path,)))

    def use(self, device, done):
        """Connects, pairing first if needed, or disconnects."""
        def finished(message):
            done(f"{device.name} did not answer. Is it on and close by?" if message else None)

        def connect(message=None):
            if message and "AlreadyExists" not in message:
                finished(message)
            else:
                trust = GLib.Variant("(ssv)", ("org.bluez.Device1", "Trusted", GLib.Variant("b", True)))
                self._call(device.path, "org.freedesktop.DBus.Properties", "Set", trust)
                self._call(device.path, "org.bluez.Device1", "Connect", None, finished)

        if device.connected:
            self._call(device.path, "org.bluez.Device1", "Disconnect", None, finished)
        elif device.paired:
            connect()
        else:
            self._call(device.path, "org.bluez.Device1", "Pair", None, connect)

    def _asked(self, _bus, sender, _path, _interface, method, arguments, call):
        if not self._manager or sender != self._manager.get_name_owner():
            call.return_dbus_error("org.bluez.Error.Rejected", "Not Bluetooth")
            return
        values = arguments.unpack()
        if method in ("Release", "Cancel"):
            self._question("stop", "", "", lambda _v: None)
            call.return_value(None)
            return
        name = next((d.name for d in self.devices() if d.path == values[0]), "A device")

        def answer(value):
            if value is None:
                call.return_dbus_error("org.bluez.Error.Rejected", "Refused")
            elif method == "RequestPinCode":
                call.return_value(GLib.Variant("(s)", (value,)))
            elif method == "RequestPasskey":
                call.return_value(GLib.Variant("(u)", (int(value) if value.isdigit() else 0,)))
            else:
                call.return_value(None)

        if method in ("DisplayPinCode", "DisplayPasskey"):
            self._question("show", name, f"{values[1]:06d}" if method == "DisplayPasskey" else values[1], lambda _v: None)
            call.return_value(None)
        elif method in ("RequestPinCode", "RequestPasskey"):
            self._question("type", name, "", answer)
        elif method == "RequestConfirmation":
            self._question("same", name, f"{values[1]:06d}", answer)
        else:
            self._question("allow", name, "", answer)
