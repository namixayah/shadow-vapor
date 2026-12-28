"""Facts about the computer: battery, memory and running programs."""

import json
import os
import re
from pathlib import Path

from gi.repository import Gio, GLib

_TICKS = os.sysconf("SC_CLK_TCK")
_PAGE = os.sysconf("SC_PAGE_SIZE")
GB = 1024**3


def memory():
    """Bytes in use and in total."""
    facts = dict(re.findall(r"(\w+):\s+(\d+)", Path("/proc/meminfo").read_text()))
    total = int(facts["MemTotal"]) * 1024
    return total - int(facts["MemAvailable"]) * 1024, total


def duration(seconds):
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def battery_text(percent, state, left, until_full):
    """States are UPower's: 1 charging, 2 in use, 4 full, anything else is just plugged in."""
    text = f"{percent:.0f}%"
    if state == 1:
        return f"{text}  Full in {duration(until_full)}" if until_full else f"{text}  Charging"
    if state == 2:
        return f"{text}  {duration(left)} left" if left else text
    if state == 4:
        return f"{text}  Full"
    return f"{text}  Plugged in"


class Battery:
    """UPower's combined battery. on_change(text, is_low), with None when there is no battery."""

    def __init__(self, on_change):
        self._on_change = on_change
        self._proxy = None
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None, "org.freedesktop.UPower",
            "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device", None, self._ready)

    def _ready(self, _source, result):
        try:
            self._proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            return
        self._proxy.connect("g-properties-changed", lambda *_: self._tell())
        self._tell()

    def _get(self, name, default):
        value = self._proxy.get_cached_property(name)
        return value.unpack() if value else default

    def _tell(self):
        if not self._get("IsPresent", False):
            self._on_change(None, False)
            return
        percent, state = self._get("Percentage", 0), self._get("State", 0)
        text = battery_text(percent, state, self._get("TimeToEmpty", 0), self._get("TimeToFull", 0))
        self._on_change(text, state == 2 and percent <= 15)


class Programs:
    """Running programs, with how busy each one was since the last look."""

    def __init__(self):
        self._before = {}
        self._cores = []
        self._uptime = 0.0

    def cores(self):
        """How busy each core was since the last look, from 0 to 1."""
        now = []
        for line in Path("/proc/stat").read_text().splitlines():
            if re.match(r"cpu\d", line):
                numbers = [int(n) for n in line.split()[1:9]]
                now.append((sum(numbers), numbers[3] + numbers[4]))
        before = self._cores if len(self._cores) == len(now) else [(0, 0)] * len(now)
        self._cores = now
        return [1 - (idle - old_idle) / max(1, total - old_total)
                for (total, idle), (old_total, old_idle) in zip(now, before, strict=True)]

    def list(self):
        """(number, name, percent busy, bytes, is it yours), the busiest first."""
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        passed = max(0.1, uptime - self._uptime)
        self._uptime = uptime
        out, seen = [], {}
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            try:
                stat = Path(entry.path, "stat").read_text()
                mine = entry.stat().st_uid == os.getuid()
            except OSError:
                continue
            name = stat[stat.index("(") + 1 : stat.rindex(")")]
            fields = stat[stat.rindex(")") + 2 :].split()
            size = int(fields[21]) * _PAGE
            if not size:
                continue
            pid, used = int(entry.name), int(fields[11]) + int(fields[12])
            seen[pid] = used
            busy = (used - self._before.get(pid, used)) / _TICKS / passed * 100
            out.append((pid, name, busy, size, mine))
        self._before = seen
        return sorted(out, key=lambda p: (-round(p[2]), -p[3]))


_SIZES = Path(GLib.get_user_state_dir()) / "vapor" / "sizes.json"
_SCREENS = _SIZES.with_name("screens.json")


STILL = Path(GLib.get_user_config_dir()) / "vapor/still-background"
OPACITY = "window opacity"


def saved_sizes():
    """The size of things chosen for each screen, by the screen's name."""
    try:
        return json.loads(_SIZES.read_text())
    except (OSError, ValueError):
        return {}


def saved_screens():
    """{"main": name, "sides": {name: "left"}} for more than one screen."""
    try:
        return json.loads(_SCREENS.read_text())
    except (OSError, ValueError):
        return {}


def save_screens(main=None, side=None):
    """`side` is (screen, side of the main one)."""
    screens = saved_screens()
    if main:
        screens["main"] = main
    if side:
        screens.setdefault("sides", {})[side[0]] = side[1]
    _SCREENS.parent.mkdir(parents=True, exist_ok=True)
    _SCREENS.write_text(json.dumps(screens))


def save_size(screen, size):
    _SIZES.parent.mkdir(parents=True, exist_ok=True)
    _SIZES.write_text(json.dumps({**saved_sizes(), screen: size}))
