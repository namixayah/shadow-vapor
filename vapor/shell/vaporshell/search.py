"""What the command line could become: apps, windows, files, commands and settings."""

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

from .words import COMMANDS, split

LIMIT = 6


@dataclass
class Match:
    text: str
    kind: str
    command: str        # shown on the right, so that searching teaches it
    fill: str = ""      # what Tab puts on the line
    action: object = None  # opens it straight away


def path_text(path, home=None):
    """A path as you would type it, with ~ and quotes where needed."""
    home = str(home or Path.home())
    path = str(path)
    if path == home:
        return "~"
    if path.startswith(home + "/"):
        return "~/" + shlex.quote(path[len(home) + 1:])
    return shlex.quote(path)


def programs(path=None):
    """Every command that can be typed."""
    found = set()
    for folder in (path or os.environ.get("PATH", "")).split(":"):
        try:
            found.update(entry.name for entry in os.scandir(folder) if os.access(entry.path, os.X_OK))
        except OSError:
            continue
    return found


def complete_path(word, cwd, folders_only=False):
    """Files and folders that start with what has been typed."""
    try:
        typed = shlex.split(word)[0] if word else ""
    except ValueError:
        typed = word.strip("\"'")
    head, _, start = typed.rpartition("/")
    base = "/" if typed.startswith("/") and not head else head
    folder = Path(cwd, os.path.expanduser(base)) if base else Path(cwd)
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
    except OSError:
        return []
    out = []
    for entry in entries:
        if not entry.name.lower().startswith(start.lower()) or (entry.name[0] == "." and not start.startswith(".")):
            continue
        is_folder = entry.is_dir()
        if folders_only and not is_folder:
            continue
        lead = typed[: len(typed) - len(start)]
        quoted = lead + shlex.quote(entry.name) if lead.startswith("~") else shlex.quote(lead + entry.name)
        out.append((quoted + ("/" if is_folder else ""), entry.name, is_folder))
    return out


def is_command_line(line, known):
    """Whether Enter should run the line as it is."""
    words = split(line)
    if not words:
        return False
    first = words[0]
    return first in known or "/" in first or "=" in first or first in COMMANDS


def finds(page, text):
    """Whether a settings page is meant by "wifi", "Wi-Fi" or a word such as "volume"."""
    wanted = _letters(text)
    return _letters(page.text).startswith(wanted) or any(_letters(w).startswith(wanted) for w in page.kind.split(": ", 1)[-1].split(","))


def _letters(text):
    return "".join(c for c in text.lower() if c.isalnum())


def suggest(line, cwd, known, things):
    """The best matches for a line. `things` are apps, windows, files and settings to search."""
    text = line.strip()
    if not text:
        return []
    words = split(line)
    ends_open = line[-1].isspace()
    if len(words) > 1 or (ends_open and (words[0] in known or words[0] == "settings")):
        word = "" if ends_open else words[-1]
        if word.startswith("-"):
            flags = COMMANDS.get(words[0], ("", "", {}, []))[2]
            return [Match(f"-{f}", meaning, "", line + f) for f, meaning in flags.items() if word == "-"][:LIMIT]
        before = line[: len(line) - len(word)]
        if words[0] == "settings":
            pages = [t for t in things if t.command.startswith("settings ")]
            return [Match(t.text, t.kind, t.command, t.command, t.action) for t in pages if finds(t, line.strip()[8:])][:LIMIT]
        paths = complete_path(word, cwd, folders_only=words[0] == "cd")
        return [Match(name, "folder" if folder else "file", "", before + quoted)
                for quoted, name, folder in paths[:LIMIT]]

    query = text.lower()
    scored = []
    for thing in things:
        name = thing.text.lower()
        if query in name:
            rank = 0 if name == query else 1 if name.startswith(query) else 2 if f" {query}" in name else 4
            scored.append((rank, len(name), thing))
    for name in known:
        if name.startswith(text):
            meaning = COMMANDS[name][0] if name in COMMANDS else "command"
            rank = 0 if name == text else 1.5 if name in COMMANDS else 3
            scored.append((rank, len(name), Match(name, meaning, name, name + " ")))
    scored.sort(key=lambda item: item[:2])
    return [thing for _, _, thing in scored[:LIMIT]]
