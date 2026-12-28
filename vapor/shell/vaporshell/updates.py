"""Finds out what can be updated: Vapor itself on GitHub, and Ubuntu's programs."""

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPOSITORY = "https://api.github.com/repos/namixayah/shadow-vapor"
APT_STAMPS = ("/var/lib/apt/periodic/update-success-stamp", "/var/lib/apt/lists")


@dataclass
class Found:
    """What a check found. None means that it could not be found out."""

    vapor: str = ""                 # "new", "same", "unknown" or what went wrong
    news: list = field(default_factory=list)
    ubuntu: list | None = None      # (name, new version)
    list_age: float | None = None   # hours since Ubuntu's list was fetched
    restart: bool = False


def installed_version():
    """The commit that is installed, or None from before it was written down."""
    home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    try:
        commit = Path(home, "shadow-vapor/version").read_text().split()[-1]
    except (OSError, IndexError):
        return None
    return commit if re.fullmatch(r"[0-9a-f]{40}", commit) else None


def _ask_github(path):
    request = urllib.request.Request(f"{REPOSITORY}/{path}", headers={"Accept": "application/vnd.github+json", "User-Agent": "vapor"})
    with urllib.request.urlopen(request, timeout=10) as answer:
        return json.load(answer)


def headlines(comparison):
    """The first line of each change, newest first, without the merges."""
    lines = [c["commit"]["message"].splitlines()[0] for c in comparison.get("commits", []) if len(c.get("parents", [])) < 2]
    return lines[::-1]


def check_vapor(found, ask=_ask_github):
    old = installed_version()
    try:
        new = ask("commits/main")["sha"]
        if old is None:
            found.vapor = "unknown"
            return
        try:
            comparison = ask(f"compare/{old}...{new}") if old != new else {}
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            comparison = {"ahead_by": 1}  # GitHub no longer knows the installed one
        found.news = headlines(comparison)
        found.vapor = "new" if comparison.get("ahead_by") else "same"
    except urllib.error.HTTPError as error:
        found.vapor = "GitHub is busy. Try again in an hour." if error.code in (403, 429) else f"GitHub answered with error {error.code}."
    except (OSError, ValueError, KeyError):
        found.vapor = "Could not reach GitHub."


def read_apt(text):
    """Names and new versions from "apt list --upgradable"."""
    return re.findall(r"^([^/\s]+)/\S+ (\S+) \S+ \[", text, re.MULTILINE)


def check_ubuntu(found):
    if not shutil.which("apt"):
        return
    try:
        done = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=60, check=False,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return
    if done.returncode == 0:
        found.ubuntu = read_apt(done.stdout)
    stamps = [os.stat(p).st_mtime for p in APT_STAMPS if os.path.exists(p)]
    if stamps:
        found.list_age = (time.time() - max(stamps)) / 3600


def check():
    """Takes a few seconds, so call it from a thread."""
    found = Found(restart=os.path.exists("/run/reboot-required"))
    check_vapor(found)
    check_ubuntu(found)
    return found


def age_text(hours):
    if hours < 1:
        return "less than an hour ago"
    if hours < 48:
        return f"{hours:.0f} hours ago"
    return f"{hours / 24:.0f} days ago"
