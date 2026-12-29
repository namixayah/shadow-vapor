"""Finds out what can be updated: Vapor itself on GitHub, and the system's programs."""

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
ARCH = shutil.which("pacman") is not None
SYSTEM = ("Omarchy" if shutil.which("omarchy") else "Arch") if ARCH else "Ubuntu"
STAMPS = ("/var/lib/pacman/sync",) if ARCH else ("/var/lib/apt/periodic/update-success-stamp", "/var/lib/apt/lists")


@dataclass
class Found:
    """What a check found. None means that it could not be found out."""

    vapor: str = ""                 # "new", "same", "unknown" or what went wrong
    news: list = field(default_factory=list)
    programs: list | None = None    # (name, new version)
    list_age: float | None = None   # hours since the system's list was fetched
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


def read_pacman(text):
    """Names and new versions from "checkupdates"."""
    return re.findall(r"^(\S+) \S+ -> (\S+)", text, re.MULTILINE)


def check_programs(found):
    # checkupdates fetches a list of its own. Without it, pacman compares with the list from the last update.
    fresh = shutil.which("checkupdates")
    command = ([fresh] if fresh else ["pacman", "-Qu"]) if ARCH else ["apt", "list", "--upgradable"]
    if not shutil.which(command[0]):
        return
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return
    if ARCH:
        if done.returncode == 0 or (done.returncode == (2 if fresh else 1) and not done.stderr):
            found.programs = read_pacman(done.stdout)
        if fresh:
            return
    elif done.returncode == 0:
        found.programs = read_apt(done.stdout)
    stamps = [os.stat(p).st_mtime for p in STAMPS if os.path.exists(p)]
    if stamps:
        found.list_age = (time.time() - max(stamps)) / 3600


def check():
    """Takes a few seconds, so call it from a thread."""
    found = Found(restart=os.path.exists("/run/reboot-required"))
    check_vapor(found)
    check_programs(found)
    return found


def age_text(hours):
    if hours < 1:
        return "less than an hour ago"
    if hours < 48:
        return f"{hours:.0f} hours ago"
    return f"{hours / 24:.0f} days ago"
