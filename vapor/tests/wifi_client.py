"""Joins the test access points through the desktop's own network code. Runs in the test machine."""

import sys
import time
from pathlib import Path

from gi.repository import GLib
from vaporshell.network import Network, Networks

loop = GLib.MainLoop()
nets = Networks()
USER = {"identity": "sakura", "password": "blossom9", "domain": "radius.example.org",
        "check": "file", "ca": "/run/wifi/ca.pem"}
TLS = {"method": "tls", "identity": "sakura", "check": "file", "ca": "/run/wifi/ca.pem",
       "domain": "radius.example.org", "certificate": "/run/wifi/client.pem",
       "key": "/run/wifi/client.key"}
CASES = [
    ("open", {}, True),
    ("home", {"password": "wrong-password"}, False),
    ("home", {"password": "correct-horse"}, True),
    ("home3", {"password": "correct-horse"}, True),
    ("owe", {}, True),
    ("office", {**USER, "method": "peap", "password": "nope"}, False),
    ("office", {**USER, "method": "peap", "domain": "evil.example.com"}, False),
    ("office", {**USER, "method": "peap"}, True),
    ("office", {**USER, "method": "ttls", "inner": "mschapv2"}, True),
    ("office", {**USER, "method": "ttls", "inner": "pap"}, True),
    ("office", {**USER, "method": "pwd"}, True),
    ("office", TLS, True),
]
# The tests are slow without hardware help, so "part=home" and "part=work" can run side by side.
cmdline = Path("/proc/cmdline").read_text().split()
if "part=home" in cmdline:
    CASES = [case for case in CASES if case[0] != "office"]
elif "part=work" in cmdline:
    CASES = [case for case in CASES if case[0] == "office"]
failed = 0


def spin(ms):
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def find(ssid):
    for _ in range(40):
        for network in nets.list():
            if network.ssid == ssid:
                return network
        nets.scan()
        spin(1000)
    return None


def attempt(network, answers):
    result = []

    nets.join(network, answers, result.append)
    # Counts seconds itself, as a leftover timer would cut the next attempt short.
    for _ in range(90):
        if result:
            break
        spin(1000)
    return result[0] if result else "timed out"


for ssid, answers, expected in CASES:
    network = find(ssid)
    if not network:
        print(f"FAIL {ssid}: not in range", flush=True)
        failed += 1
        continue
    began = time.monotonic()
    message = attempt(network, answers)
    good = (message is None) == expected
    failed += not good
    label = f"{ssid} [{network.security}] {answers.get('method', '')} {answers.get('inner', '')}".strip()
    print("ok  " if good else "FAIL", label, "->", message or "connected", f"after {time.monotonic() - began:.0f} s | bar:", nets.summary(),
          flush=True)

if "part=work" not in cmdline:
    hidden = attempt(Network("hidden", "psk", 0, False, None, None), {"password": "correct-horse"})
    print("ok  " if hidden is None else "FAIL", "hidden ->", hidden or "connected", flush=True)
    failed += hidden is not None
    saved = attempt(find("home"), None)
    print("ok  " if saved is None else "FAIL", "home from its saved profile ->", saved or "connected", flush=True)
    failed += saved is not None
print("DONE", "failures:", failed, flush=True)
sys.exit(bool(failed))
