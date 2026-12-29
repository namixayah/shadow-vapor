"""What the panels show: Wi-Fi, Bluetooth, sound, screen, power and the rest."""

import json
import re
import shlex
import subprocess

from gi.repository import Gio, GLib

from . import compositor, defaults, system, updates
from .network import (
    EAP,
    EAP192,
    EAP_METHODS,
    OPEN,
    OWE,
    PSK,
    SAE,
    SECURITY_NAMES,
    Network,
)
from .panel import Field, Item


def output_of(*command):
    """What a command printed, or None when it is missing or failed."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


SIDES = ["left", "right", "above", "below"]


def screen_name(output):
    if output["name"].startswith("eDP"):
        return "the laptop"
    model = (output.get("model") or "").strip()
    return model if model and not model.startswith("0x") else output["name"]


class Pages:
    def __init__(self, panel, networks, bluetooth, notices, start, run_line):
        self.panel, self.networks, self.bluetooth = panel, networks, bluetooth
        self.notices, self.start, self.run_line = notices, start, run_line
        self._updates, self._checking = None, False

    def all(self):
        """(name, words to find it by, page) for the search line."""
        return [
            ("Wi-Fi", "network, internet, wireless", self.wifi),
            ("VPN", "private network", self.vpn),
            ("Bluetooth", "headphones, mice, keyboards", self.bluetooth_devices),
            ("Sound", "volume, speakers, microphone", self.sound),
            ("Screen", "brightness, size, monitors, transparent windows, moving background", self.screen),
            ("Default apps", "open with, browser, pictures, videos, music, pdf", self.default_apps),
            ("Updates", "update, upgrade, new version, install", self.update),
            ("Power", "sleep, restart, shut down, lock", self.power),
            ("Notices", "notifications you missed", self.notice_list),
            ("Keys", "keyboard shortcuts, help", self.keys),
        ]

    def settings(self):
        self.panel.show_list("Settings", [
            Item(name, words, act=lambda p=page: self.panel.open(p)) for name, words, page in self.all()])

    # Wi-Fi

    def wifi(self):
        nets = self.networks
        items = []
        problem = nets.wifi_problem()
        if not problem:
            for net in nets.list():
                keys = {"f": ("forget", lambda n=net: self._forget(n))} if net.saved else {}
                if net.active:
                    keys["d"] = ("disconnect", nets.leave)
                detail = ("Connected" if net.active else "Saved" if net.saved else "")
                items.append(Item(net.ssid, f"{SECURITY_NAMES[net.security]}   {net.strength}%", detail,
                                  act=lambda n=net: self._choose(n), keys=keys, style="ember" if net.active else ""))
            items.append(Item("Another network", "one that hides its name", act=lambda: self.panel.open(self._hidden)))
        if nets.needs_sign_in():
            items.insert(0, Item("Open the sign-in page", "this network asks for it", style="hot",
                                 act=lambda: self.start("xdg-open http://nmcheck.gnome.org/")))
        on = nets.client.wireless_get_enabled()
        items.append(Item("Wi-Fi", value="On" if on else "Off", act=lambda: nets.set_wifi(not on),
                          change=lambda _step: nets.set_wifi(not on)))
        self.panel.show_list("Wi-Fi", items, problem or "", "nmcli device wifi list")

    def scan(self):
        self.networks.scan(lambda _message: self.panel.refresh(self.wifi))
        self.panel.open(self.wifi)

    def _forget(self, net):
        self.networks.forget(net.saved)

    def _choose(self, net):
        if net.active:
            return
        if net.saved:
            self._join(net, None, lambda: self._ask(net))
        elif net.security in (OPEN, OWE):
            self._join(net, {}, None)
        else:
            self._ask(net)

    def _ask(self, net):
        def simple():
            self.panel.show_form(net.ssid, [Field("password", "Password", secret=True)],
                                 lambda answers: self._join(net, answers, None),
                                 command=f"nmcli --ask device wifi connect {shlex.quote(net.ssid)}")

        def method():
            self.panel.show_list(net.ssid, [
                Item(text, act=lambda m=name: self.panel.open(lambda: self._enterprise(net, m)))
                for name, text in EAP_METHODS.items()
            ], "This is a work or school network. How do you sign in? If you do not know, use the first one.")

        self.panel.open(method if net.security in (EAP, EAP192) else simple)

    def _enterprise(self, net, method):
        fields = [Field("identity", "User name", hint="often your email address")]
        if method == "tls":
            fields += [Field("certificate", "Your certificate", hint="~/me.pem"),
                       Field("key", "Your key", hint="~/me.key, or empty if it is in the same file"),
                       Field("key_password", "Key password", secret=True)]
        else:
            fields.append(Field("password", "Password", secret=True))
        if method != "pwd":
            fields += [
                Field("domain", "Server name", hint="radius.example.com, from your IT desk"),
                Field("check", "Check the server", choices={"system": "With the usual certificates", "file": "With a certificate file",
                                             "none": "Do not check, not safe"}),
                Field("ca", "Certificate file", hint="only if you chose a file"),
            ]
        if method == "peap":
            fields.append(Field("inner", "Inside", choices={"mschapv2": "MSCHAPv2", "gtc": "GTC", "md5": "MD5"}))
        if method == "ttls":
            fields.append(Field("inner", "Inside", choices={"mschapv2": "MSCHAPv2", "pap": "PAP", "mschap": "MSCHAP", "chap": "CHAP"}))
        if method != "tls":
            fields.append(Field("anonymous", "Outer name", hint="usually empty"))
        self.panel.show_form(net.ssid, fields, lambda answers: self._join(net, {**answers, "method": method}, None))

    def _hidden(self):
        kinds = {k: SECURITY_NAMES[k] for k in (PSK, SAE, EAP, OPEN, OWE)}

        def chosen(answers):
            net = Network(answers["ssid"], answers["security"], 0, False, None, None)
            if not net.ssid:
                self.panel.say("Type the network's name.", bad=True)
            elif net.security in (OPEN, OWE):
                self._join(net, {}, None)
            else:
                self._ask(net)

        self.panel.show_form("Another network", [Field("ssid", "Name"), Field("security", "Sign-in", choices=kinds)],
                             chosen, action="Next")

    def _join(self, net, answers, on_refused):
        self.panel.say(f"Joining {net.ssid}\u2026")

        def done(message):
            if message is None:
                self.panel.close()
                self.notices.show("Wi-Fi", f"Connected to {net.ssid}")
            elif on_refused:
                on_refused()
                self.panel.say(message, bad=True)
            else:
                self.panel.say(message, bad=True)

        self.networks.join(net, answers, done)

    def vpn(self):
        def switch(profile, active):
            self.panel.say("Disconnecting\u2026" if active else f"Connecting to {profile.get_id()}\u2026")
            self.networks.set_vpn(profile, active, lambda m: self.panel.say(m, True) if m else self.panel.refresh(self.vpn))

        items = [Item(p.get_id(), value="On" if active else "Off", act=lambda p=p, a=active: switch(p, a))
                 for p, active in self.networks.vpns()]
        items.append(Item("Add or edit", "opens a window", act=lambda: self._leave_and("nm-connection-editor")))
        self.panel.show_list("VPN", items, "" if len(items) > 1 else "None are set up yet.",
                             "nmcli connection import type openvpn file my.ovpn")

    def _leave_and(self, command):
        self.panel.close()
        self.start(command)

    # Bluetooth

    def bluetooth_devices(self):
        blue = self.bluetooth
        problem = blue.problem()
        items = []
        if not problem:
            for device in blue.devices():
                keys = {"f": ("forget", lambda d=device: blue.forget(d))} if device.paired else {}
                items.append(Item(device.name, device.detail, "Connected" if device.connected else "Paired" if device.paired else "",
                                  act=lambda d=device: self._use_device(d), keys=keys, style="ember" if device.connected else ""))
        if blue.present():
            items.append(Item("Bluetooth", value="On" if blue.powered() else "Off", act=blue.toggle, change=lambda _s: blue.toggle()))
        status = problem or ("Looking for devices\u2026" if blue.discovering() else "")
        self.panel.show_list("Bluetooth", items, status, "bluetoothctl")

    def _use_device(self, device):
        self.panel.say(("Disconnecting " if device.connected else "Connecting to ") + device.name + "\u2026")
        self.bluetooth.use(device, lambda message: self.panel.say(message, True) if message else self.panel.refresh(self.bluetooth_devices))

    # Sound and screen

    def sound(self):
        items = []
        for kind, name, title in (("sink", "@DEFAULT_AUDIO_SINK@", "Volume"), ("source", "@DEFAULT_AUDIO_SOURCE@", "Microphone")):
            text = output_of("wpctl", "get-volume", name)
            found = re.search(r"([\d.]+)( \[MUTED\])?", text or "")
            if not found:
                continue
            level = f"{float(found[1]) * 100:.0f}%"

            def change(step, name=name):
                output_of("wpctl", "set-volume", "-l", "1", name, "5%+" if step > 0 else "5%-")
                self.panel.refresh()

            def mute(name=name):
                output_of("wpctl", "set-mute", name, "toggle")
                self.panel.refresh()

            items.append(Item(title, value="Muted" if found[2] else level, change=change, act=mute))
            default = (output_of("pactl", f"get-default-{kind}") or "").strip()
            for device in json.loads(output_of("pactl", "-f", "json", "list", f"{kind}s") or "[]"):
                if ".monitor" in device["name"]:
                    continue

                def choose(kind=kind, device=device):
                    output_of("pactl", f"set-default-{kind}", device["name"])
                    self.panel.refresh()

                chosen = device["name"] == default
                items.append(Item("   " + device["description"], value="In use" if chosen else "", act=choose, style="ember" if chosen else ""))
        self.panel.show_list("Sound", items, "" if items else "No sound devices were found.",
                             "wpctl set-volume @DEFAULT_AUDIO_SINK@ 50%")

    def screen(self):
        items = []
        now = output_of("brightnessctl", "-m", "-c", "backlight")
        if now:
            percent = now.split(",")[3]

            def brighter(step):
                output_of("brightnessctl", "-c", "backlight", "--min-value=1", "set", "5%+" if step > 0 else "5%-")
                self.panel.refresh()

            items.append(Item("Brightness", value=percent, change=brighter))
        outputs = json.loads(output_of("wlr-randr", "--json") or "[]")
        for output in outputs:
            name = output["name"]
            if output["enabled"]:
                scale = output.get("scale", 1)

                def resize(step, name=name, scale=scale):
                    size = min(3, max(1, scale + step * 0.25))
                    output_of("wlr-randr", "--output", name, "--scale", str(size))
                    system.save_size(name, size)
                    self.panel.refresh()

                items.append(Item(f"Size of things on {screen_name(output)}", value=f"{scale * 100:.0f}%", change=resize))
        state = compositor.ask("state") or {}
        if len(outputs) > 1:
            items += self._several_screens(outputs, state.get("screens", []))
        opacity = state.get("opacity", 1)

        def fade(step):
            value = round(min(1, max(0.3, opacity - step * 0.05)), 2)
            compositor.ask(f"opacity {value}")
            system.save_size(system.OPACITY, value)
            self.panel.refresh()

        items.append(Item("See-through apps", value=f"{(1 - opacity) * 100:.0f}%", change=fade))
        still = system.STILL.exists()

        def move(_step=0):
            if still:
                system.STILL.unlink()
            else:
                system.STILL.parent.mkdir(parents=True, exist_ok=True)
                system.STILL.touch()
            output_of("systemctl", "--user", "start" if still else "stop", "vapor-sky.service")
            self.panel.refresh()

        items.append(Item("Moving background", value="Off" if still else "On", act=move, change=move))
        self.panel.show_list("Screen", items, "", "wlr-randr")

    def _several_screens(self, outputs, used):
        """Which screen has the bar, where the others stand, and turning them on and off."""
        names = {output["name"]: screen_name(output) for output in outputs}
        middle = next((s["name"] for s in used if s["main"]), "")
        order = [s["name"] for s in used]
        items = []

        def main(step=1):
            name = order[(order.index(middle) + step) % len(order)]
            compositor.ask(f"main {name}")
            system.save_screens(main=name)
            self.panel.refresh()

        if len(used) > 1:
            items.append(Item("Bar and command line on", value=names.get(middle, middle), act=main, change=main))
        for screen in used:
            if screen["main"]:
                continue

            def move(step=1, screen=screen):
                side = SIDES[(SIDES.index(screen["side"]) + step) % len(SIDES)]
                compositor.ask(f"place {screen['name']} {side}")
                system.save_screens(side=(screen["name"], side))
                self.panel.refresh()

            place = {"left": "Left of it", "right": "Right of it", "above": "Above it", "below": "Below it"}[screen["side"]]
            items.append(Item(f"Place of {names.get(screen['name'], screen['name'])}", value=place, act=move, change=move))
        for output in outputs:
            on = output["enabled"]
            if on and len(used) < 2:
                continue  # the last one stays on

            def switch(_step=0, output=output, on=on):
                output_of("wlr-randr", "--output", output["name"], "--off" if on else "--on")
                self.panel.refresh()

            items.append(Item(f"Use {names[output['name']]}", value="On" if on else "Off", act=switch, change=switch))
        return items

    # Default apps

    def default_apps(self):
        items = []
        for name, types in defaults.KINDS:
            app = defaults.chosen(types)
            items.append(Item(name, value=app.get_display_name() if app else "Nothing yet",
                              act=lambda n=name, t=types: self.panel.open(lambda: self._choose_app(n, t))))
        self.panel.show_list("Default apps", items, "", "xdg-mime default")

    def _choose_app(self, name, types):
        now = defaults.chosen(types)

        def pick(app):
            try:
                defaults.choose(app, types)
            except GLib.Error as error:
                self.notices.show("That did not work", error.message, urgent=True)
            self.panel.back()

        apps = defaults.choices(types)
        items = [Item(app.get_display_name(), value="In use" if now and app.get_id() == now.get_id() else "", act=lambda a=app: pick(a),
                      style="ember" if now and app.get_id() == now.get_id() else "") for app in apps]
        self.panel.show_list(f"{name} open with", items, "" if items else "No installed app opens these.")

    # Updates

    def update(self):
        """Checks when it is opened, and again when asked."""
        if self._updates is None and not self._checking:
            self.check_updates()
            return
        found = self._updates or updates.Found()
        vapor = {"new": "New version", "same": "Up to date", "unknown": "Update once to find out"}.get(found.vapor, "")
        problem = found.vapor if found.vapor not in ("", "new", "same", "unknown") else ""
        count = None if found.programs is None else len(found.programs)
        items = [Item("Update everything", style="ember", act=lambda: self._install("all")),
                 Item("Vapor", value="Checking" if self._checking else vapor or "Not known", act=lambda: self._install("vapor"))]
        if found.news:
            items.append(Item("What is new in Vapor", value=str(len(found.news)), act=lambda: self.panel.open(self._news)))
        items.append(Item(f"{updates.SYSTEM}'s programs", f"list from {updates.age_text(found.list_age)}" if found.list_age is not None else "",
                          "Checking" if self._checking else "Not known" if count is None else f"{count} new" if count else "Up to date",
                          act=lambda: self._install("system")))
        if count:
            items.append(Item("Which programs", act=lambda: self.panel.open(self._programs)))
        items.append(Item("Check again", act=self.check_updates))
        if found.restart:
            items.append(Item("Restart to finish", f"{updates.SYSTEM} asks for it", style="hot", act=lambda: self.panel.open(self.power)))
        self.panel.show_list("Updates", items, problem, "vapor-update")

    def check_updates(self):
        if self._checking:
            return
        self._checking = True

        def work(task, *_):
            found = updates.check()
            GLib.idle_add(finished, found)
            task.return_boolean(True)

        def finished(found):
            self._updates, self._checking = found, False
            self.panel.refresh(self.update)
            return False

        Gio.Task.new(None, None, None).run_in_thread(work)
        self.update()

    def _install(self, what):
        self._updates = None
        self.panel.close()
        self.run_line(f"vapor-update {what}")

    def _news(self):
        self.panel.show_list("What is new in Vapor", [Item(line) for line in self._updates.news])

    def _programs(self):
        self.panel.show_list(f"New for {updates.SYSTEM}", [Item(name, value=version) for name, version in self._updates.programs])

    # Power, notices and keys

    def power(self):
        def ask(text, command):
            def page():
                self.panel.show_list(f"{text} now?", [Item("Yes", act=lambda: self._leave_and(command)), Item("No", act=self.panel.back)],
                                     "Anything not saved will be lost.", command)
            return lambda: self.panel.open(page)

        items = [
            Item("Lock", act=lambda: self._leave_and("loginctl lock-session")),
            Item("Sleep", act=lambda: self._leave_and("systemctl suspend")),
            Item("Log out", act=ask("Log out", "loginctl terminate-session self")),
            Item("Restart", act=ask("Restart", "systemctl reboot")),
            Item("Shut down", act=ask("Shut down", "systemctl poweroff")),
        ]
        mode = (output_of("powerprofilesctl", "get") or "").strip()
        if mode:
            names = {"power-saver": "Save battery", "balanced": "Balanced", "performance": "Full speed"}
            order = [n for n in names if n in (output_of("powerprofilesctl", "list") or "")]

            def change(step):
                output_of("powerprofilesctl", "set", order[(order.index(mode) + step) % len(order)])
                self.panel.refresh()

            items.append(Item("Speed", value=names.get(mode, mode), change=change, act=lambda: change(1)))
        self.panel.show_list("Power", items)

    def notice_list(self):
        items = [Item(n.summary, n.body.replace("\n", " "), n.app, act=lambda n=n: self.notices.choose(n)) for n in self.notices.past]
        if items:
            items.append(Item("Clear them all", act=lambda: (self.notices.forget(), self.panel.refresh())))
        items.append(Item("Show new notices", value="No" if self.notices.quiet else "Yes",
                          act=self._toggle_quiet, change=lambda _s: self._toggle_quiet()))
        self.panel.show_list("Notices", items, "" if self.notices.past else "Nothing new.")

    def _toggle_quiet(self):
        self.notices.quiet = not self.notices.quiet
        self.panel.refresh()

    def keys(self):
        shortcuts = [
            ("Windows key", "type a command, or go back to the mouse"), ("Alt+Tab", "the window you used last"),
            ("Windows+Tab", "see every window"), ("Windows+1 to 9", "a window by its place"),
            ("Windows+Down", "smaller, then a folder on the background"), ("Windows+Up", "fill the screen again"),
            ("Windows+M", "keep the mouse on while typing, or not"), ("Windows+Left / Right", "go to the screen on that side"),
            ("Windows+Shift+Left / Right", "move the window to that screen"), ("Windows+F", "hide the bar too"), ("Windows+Q", "close the window"), ("Windows+Enter", "a new terminal"),
            ("Ctrl+Shift+P", "everything the terminal can do"), ("m", "every key in Files"),
            ("Windows+L", "lock"), ("Windows+Shift+T", "touch on or off"), ("Windows+Shift+O", "solid or see-through apps"), ("Print", "picture of the screen"),
            ("Windows+Shift+E", "log out"),
        ]
        self.panel.show_list("Keys", [Item(name, value=what) for name, what in shortcuts])

