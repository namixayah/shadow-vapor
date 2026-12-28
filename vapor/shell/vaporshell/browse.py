"""The file manager itself. It draws with text, so it works in any terminal, and every action has a key."""

import contextlib
import curses
import json
import os
import shlex
import stat
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
from pathlib import Path

from gi.repository import Gio, GLib

from . import drives, fileops
from .bus import tell_desktop
from .fileops import Stopped, Work, free_space, size_text
from .search import path_text

SORTS = ["name", "newest", "size", "kind"]
CLIPBOARD = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), f"vapor-files-{os.getuid()}.json")
SIDE, PREVIEW = 22, 110  # width of the places, and how wide the window must be for the preview
DOUBLE_CLICK, TICK = 0.45, 200
PATIENCE, STUCK = 0.3, 5  # seconds until a slow disk is mentioned, and until a freeze is written down
LOG = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state", "vapor-files.log")
# A quick click arrives as one event, a slow one as a press and a release.
LEFT = curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED
RIGHT = curses.BUTTON3_PRESSED | curses.BUTTON3_CLICKED
PLAIN, DIM, TIDE, EMBER, HOT = range(5)


def clean(text):
    """Names can hold anything, and must not be able to steer the terminal."""
    return "".join(c if c.isprintable() else "\ufffd" for c in str(text).encode("utf-8", "replace").decode())


def width_of(char):
    return 0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in "WF" else 1


def fit(text, width, right=False):
    """The text in exactly this many columns, cut short with an ellipsis."""
    text = clean(text)
    total = sum(map(width_of, text))
    if total > width:
        out, total = "", 0
        for char in text:
            if total + width_of(char) > width - 1:
                break
            out += char
            total += width_of(char)
        text, total = out + ("\u2026" if width > 0 else ""), total + (width > 0)
    space = " " * (width - total)
    return space + text if right else text + space


class GaveUp(OSError):
    """Esc was pressed while a disk did not answer."""


class Entry:
    def __init__(self, path, came_from=None, where=""):
        self.path, self.came_from, self.where = Path(path), came_from, where
        self.name = came_from.name if came_from else self.path.name
        info = os.lstat(path)
        self.is_link = stat.S_ISLNK(info.st_mode)
        self.is_folder = os.path.isdir(path)
        self.size, self.changed, self.mode = info.st_size, info.st_mtime, info.st_mode

    def kind(self):
        if self.is_folder:
            return "folder"
        return Path(self.name).suffix.lower()

    def key(self, sort):
        name = GLib.utf8_collate_key_for_filename(clean(self.name).lower(), -1)
        first = {"newest": -self.changed, "size": -self.size, "kind": self.kind()}.get(sort, 0)
        return (not self.is_folder, first, name)


class Pane:
    """One folder on the screen. `special` is "trash" or "found" when it is not a real folder."""

    def __init__(self, folder):
        self.folder, self.special, self.entries = Path(folder), None, []
        self.at = self.top = 0
        self.marked, self.back, self.stamp, self.looked = set(), [], None, 0

    @property
    def current(self):
        return self.entries[self.at] if self.at < len(self.entries) else None

    def chosen(self):
        """What an action works on: everything marked, or the line you are on."""
        marked = [e for e in self.entries if e.path in self.marked]
        return marked or ([self.current] if self.current else [])

    def fill(self, entries, sort, keep=None):
        keep = keep or (self.current.path if self.current else None)
        self.entries = sorted(entries, key=lambda e: e.key(sort))
        paths = [e.path for e in self.entries]
        self.marked &= set(paths)
        self.at = paths.index(keep) if keep in paths else min(self.at, max(0, len(paths) - 1))


class Job:
    """Work in the background, so the screen never stands still."""

    def __init__(self, text, work, finished):
        self.text, self.finished = text, finished
        self.done, self.total, self.result, self.error = 0, 0, None, None
        self.work = Work(self._progress)
        self.thread = threading.Thread(target=self._run, args=(work,), daemon=True)
        self.thread.start()

    def _progress(self, done, total):
        self.done, self.total = done, total

    def _run(self, work):
        try:
            self.result = work(self.work)
        except Stopped:
            self.error = "Stopped."
        except OSError as error:
            self.error = error.strerror or str(error)
            if error.filename:
                self.error += f": {Path(os.fsdecode(error.filename)).name}"
        except Exception as error:  # noqa: BLE001 - shown to the person rather than lost with the thread
            self.error = str(error) or type(error).__name__


class Watch:
    """Writes down where the program is when it does not answer for a while, for vapor-report."""

    def __init__(self, thread):
        self.alive = time.monotonic()
        self._thread = thread
        with contextlib.suppress(OSError):
            LOG.unlink(missing_ok=True)
        threading.Thread(target=self._look, daemon=True).start()

    def _look(self):
        told = None
        while True:
            time.sleep(1)
            alive = self.alive
            if alive is None or alive == told or time.monotonic() - alive < STUCK:
                continue
            told = alive
            frame = sys._current_frames().get(self._thread)
            with contextlib.suppress(OSError):
                LOG.parent.mkdir(parents=True, exist_ok=True)
                with open(LOG, "a") as log:
                    log.write(time.strftime("%H:%M:%S no answer\n") + "".join(traceback.format_stack(frame)))


class Browser:
    def __init__(self, screen, folder, go_file=None):
        self.screen, self.go_file, self.go_stamp = screen, go_file, None
        self.sort, self.hidden, self.two = "name", False, False
        self.panes, self.active = [Pane(folder), Pane(folder)], 0
        self.on_places, self.place_at = False, 0
        self.places, self.buttons, self.job, self.undo = [], [], None, []
        self.own_places, self.drives, self.drive_thread = [], [], None
        self.note, self.note_bad, self.click = "", False, (0, None)
        self.preview, self.previewer, self.quit = (None, []), None, False
        self.free, self.watch, self.drives_read = None, None, 0
        curses.raw()  # or Ctrl+S would stop the screen, and Ctrl+Z the program
        curses.set_escdelay(30)
        curses.curs_set(0)
        curses.start_color()
        curses.use_default_colors()
        for pair, colour in ((TIDE, curses.COLOR_BLUE), (EMBER, curses.COLOR_GREEN), (HOT, curses.COLOR_RED), (DIM, 8 if curses.COLORS > 8 else curses.COLOR_WHITE)):
            curses.init_pair(pair, colour, -1)
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
        curses.mouseinterval(0)
        screen.keypad(True)
        screen.timeout(TICK)
        self.actions = [
            ("Open", "Enter", self.open), ("Open with", "o", self.open_with), ("Edit as text", "e", self.edit),
            ("Up one folder", "Left", self.up), ("Back", "b", self.go_back), None,
            ("Mark", "Space", self.mark), ("Mark everything", "a", self.mark_all), ("Copy", "c", lambda: self.take("copy")),
            ("Cut", "x", lambda: self.take("move")), ("Paste here", "v", self.paste), ("Undo", "u", self.undo_last), None,
            ("Rename", "r", self.rename), ("New folder", "n", self.new_folder), ("New file", "f", self.new_file),
            ("Move to trash", "d", self.trash), ("Delete for good", "D", self.delete),
            ("Zip, or unpack", "z", self.pack), ("Details", "i", self.details), None,
            ("Search in here", "/", self.search), ("Go to a folder", "g", self.go_to), ("Sort", "s", self.next_sort),
            ("Hidden files", "h", self.show_hidden), ("Two folders side by side", "t", self.two_sides), ("Shell here", ".", self.shell),
            ("Keep in places", "k", self.keep_place), ("Close", "q", self.leave),
        ]
        self.keys = {{"Enter": "\n", "Space": " ", "Left": curses.KEY_LEFT}.get(k, k): act for _, k, act in filter(None, self.actions)}
        self.keys |= {curses.KEY_ENTER: self.open, "\r": self.open, curses.KEY_RIGHT: self.enter_folder, curses.KEY_BACKSPACE: self.up, "\x7f": self.up,
                      "\b": self.up, curses.KEY_DC: self.trash, curses.KEY_F2: self.rename, "m": self.menu, "?": self.menu, curses.KEY_F10: self.menu,
                      "\t": self.next_part, "\x1b": self.escape, "\x01": self.mark_all, "\x03": lambda: self.take("copy"), "\x18": lambda: self.take("move"),
                      "\x16": self.paste, "\x1a": self.undo_last, "\x06": self.search}

    @property
    def pane(self):
        return self.panes[self.active]

    def say(self, text, bad=False):
        self.note, self.note_bad = text, bad

    def patiently(self, text, work, *arguments):
        """Runs what touches the disk in a thread. A drive or server that does not answer can be left with Esc."""
        box = {}

        def run():
            try:
                box["result"] = work(*arguments)
            except BaseException as error:  # noqa: BLE001 - raised again below, where it belongs
                box["error"] = error

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(PATIENCE)
        while thread.is_alive():
            height, width = self.screen.getmaxyx()
            self.put(height - 2, 0, fit(f"{text}   Esc gives up", width - 1), EMBER)
            self.screen.refresh()
            self.still_here()
            with contextlib.suppress(curses.error):
                if self.screen.get_wch() == "\x1b":
                    raise GaveUp(0, "Given up. The disk did not answer.")
            thread.join(0)
        if "error" in box:
            raise box["error"]
        return box["result"]

    def still_here(self):
        """Without this call for a while, where the program hangs is written to the log."""
        if self.watch:
            self.watch.alive = time.monotonic()

    # Folders

    def show(self, folder, keep=None, remember=True):
        """Shows a folder, or the folder of a file. Stays where it is when it cannot be read."""
        pane = self.pane
        folder = Path(os.path.abspath(os.path.expanduser(folder)))
        try:
            if self.patiently(f"Looking for {folder.name}", folder.is_file):
                folder, keep = folder.parent, folder
            entries, stamp = self.patiently(f"Reading {folder.name or '/'}", self._read, folder)
        except OSError as error:
            self.say(f"{folder.name or '/'}: {error.strerror}", True)
            return False
        if remember and not pane.special and pane.folder != folder:
            pane.back.append(pane.folder)
        if pane.special or pane.folder != folder:
            pane.at = pane.top = 0
            pane.marked.clear()
        pane.folder, pane.special, pane.stamp = folder, None, stamp
        pane.fill(entries, self.sort, keep)
        tell_desktop("folder", str(folder))
        return True

    def _read(self, folder):
        """What is in a folder, and when that last changed."""
        stamp = self._stamp(folder)
        self.free = free_space(folder)
        out = []
        for entry in os.scandir(folder):
            if self.hidden or not entry.name.startswith("."):
                with contextlib.suppress(OSError):  # it went away in between
                    out.append(Entry(entry.path))
        return out, stamp

    @staticmethod
    def _stamp(folder):
        try:
            return os.stat(folder).st_mtime_ns
        except OSError:
            return None

    def show_trash(self):
        pane = self.pane

        def read():
            entries = []
            for path, came_from, _when in fileops.trashed():
                with contextlib.suppress(OSError):
                    entries.append(Entry(path, came_from, path_text(came_from.parent) if came_from else ""))
            return entries

        try:
            entries = self.patiently("Reading the trash", read)
        except OSError as error:
            self.say(f"Trash: {error.strerror}", True)
            return
        if not pane.special:
            pane.back.append(pane.folder)
        pane.special, pane.at, pane.top = "trash", 0, 0
        pane.marked.clear()
        pane.fill(entries, self.sort)

    def refresh(self, keep=None):
        """Reads what is on the screen again."""
        for number, pane in enumerate(self.panes):
            if pane.special == "trash" and number == self.active:
                at = pane.at
                self.show_trash()
                pane.at = min(at, max(0, len(pane.entries) - 1))
            elif pane.special == "found":
                pane.fill([e for e in pane.entries if os.path.lexists(e.path)], self.sort)
            elif not pane.special and (number == self.active or self.two):
                try:
                    entries, pane.stamp = self.patiently(f"Reading {pane.folder.name or '/'}", self._read, pane.folder)
                    pane.fill(entries, self.sort, keep)
                except GaveUp as error:
                    self.say(error.strerror, True)
                    pane.folder, pane.stamp = Path.home(), None
                except OSError:
                    # The folder is gone. Its nearest parent is still there.
                    folder = pane.folder
                    while not os.access(folder, os.R_OK) and folder != folder.parent:
                        folder = folder.parent
                    pane.folder, pane.stamp = folder, None
        self.preview = (None, [])

    def read_places(self):
        """Your folders at once, drives as soon as the system lists them."""
        home = Path.home()
        out = [("Home", home)]
        for kind in ("DESKTOP", "DOCUMENTS", "DOWNLOAD", "MUSIC", "PICTURES", "VIDEOS"):
            folder = GLib.get_user_special_dir(getattr(GLib.UserDirectory, f"DIRECTORY_{kind}"))
            if folder and Path(folder) != home and os.path.isdir(folder):
                out.append((Path(folder).name, Path(folder)))
        out += [("Trash", "trash"), ("Whole computer", Path("/"))]
        for uri, name in self._kept():
            if folder := Gio.File.new_for_uri(uri).get_path():
                out.append((name or Path(folder).name, Path(folder)))
        self.own_places = out
        self.places = out + self.drives
        self.read_drives()

    def read_drives(self):
        def read():
            with contextlib.suppress(OSError, ValueError, KeyError):
                self.drives = [(name, (device, where)) for name, device, where in drives.drives()]
                self.places = self.own_places + self.drives

        if not (self.drive_thread and self.drive_thread.is_alive()):
            self.drives_read = time.monotonic()
            self.drive_thread = threading.Thread(target=read, daemon=True)
            self.drive_thread.start()

    @staticmethod
    def _kept_file():
        return Path(GLib.get_user_config_dir()) / "gtk-3.0/bookmarks"

    def _kept(self):
        """The same list that other file managers keep."""
        try:
            lines = self._kept_file().read_text().splitlines()
        except OSError:
            return []
        return [(line.partition(" ")[0], line.partition(" ")[2]) for line in lines if line.strip()]

    # Moving around

    def move(self, by):
        if self.on_places:
            self.place_at = min(len(self.places) - 1, max(0, self.place_at + by))
        else:
            self.pane.at = min(max(0, len(self.pane.entries) - 1), max(0, self.pane.at + by))

    def open(self):
        if self.on_places:
            self.open_place()
        elif self.pane.special == "trash":
            self.restore()
        elif entry := self.pane.current:
            if entry.is_folder:
                self.enter_folder()
            else:
                self.launch(entry.path)

    def launch(self, path):
        tell_desktop("clicked", f"xdg-open {path_text(path)}")
        self._begin(["gio", "open", str(path)], path)

    def _begin(self, command, path):
        """Starts an app on its own, and says so later when that did not work."""
        self.say(f"Opening {clean(path.name)}")

        def run():
            try:
                done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, start_new_session=True, check=False)
                failed = done.returncode != 0
            except OSError:
                failed = True
            if failed:
                self.say("No app opens this kind of file. Press o to choose one, or e to edit it as text.", True)

        threading.Thread(target=run, daemon=True).start()

    def enter_folder(self):
        if self.on_places:
            self.on_places = False
        elif (entry := self.pane.current) and entry.is_folder and self.pane.special != "trash" and self.show(entry.path):
            tell_desktop("clicked", f"cd {path_text(entry.path)}")

    def up(self):
        if self.on_places:
            return
        if self.pane.special:
            self.go_back()
        elif self.pane.folder != self.pane.folder.parent:
            old = self.pane.folder
            if self.show(old.parent, keep=old):
                tell_desktop("clicked", "cd ..")

    def go_back(self):
        if self.pane.back:
            self.show(self.pane.back.pop(), keep=self.pane.folder, remember=False)

    def next_part(self):
        """Tab: the places, then the folder, then the second folder."""
        if self.on_places:
            self.on_places, self.active = False, 0
        elif self.two and self.active == 0:
            self.active = 1
        else:
            self.on_places, self.active = True, self.active if not self.two else 0

    def escape(self):
        if self.job:
            self.job.work.stop()
        elif self.pane.marked:
            self.pane.marked.clear()
        elif self.pane.special:
            self.go_back()
        self.say("")

    def open_place(self):
        name, place = self.places[self.place_at]
        self.on_places = False
        if place == "trash":
            self.show_trash()
        elif isinstance(place, Path):
            if self.show(place):
                tell_desktop("clicked", f"cd {path_text(place)}")
        elif place[1]:
            self.show(place[1])
        else:
            self.start(f"Opening {name}", lambda _work: drives.mount(place[0]), lambda folder: (self.read_drives(), self.show(folder)))

    def eject(self):
        name, place = self.places[self.place_at]
        if not isinstance(place, tuple):
            self.say(f"{name} is not a drive that can be taken out.")
            return
        device, where = place
        for pane in self.panes:
            if where and not pane.special and fileops.is_inside(pane.folder, where):
                pane.folder, pane.stamp = Path.home(), None

        def finished(_result):
            self.read_drives()
            self.say(f"You can take {name} out now.")

        if where:
            self.start(f"Finishing with {name}", lambda _work: drives.unmount(device), finished)
        else:
            finished(None)

    def keep_place(self):
        if self.on_places:
            self.place_at = min(self.place_at, len(self.places) - 1)
            place = self.places[self.place_at][1]
            uri = Gio.File.new_for_path(str(place)).get_uri() if isinstance(place, Path) else ""
            left = [line for line in self._kept() if line[0] != uri]
        else:
            uri = Gio.File.new_for_path(str(self.pane.folder)).get_uri()
            left = [*self._kept(), (uri, "")]
            if self.pane.special or uri in [u for u, _ in self._kept()]:
                self.say("This is already in the places. Press Tab, choose it and press k to take it out.")
                return
        self._kept_file().parent.mkdir(parents=True, exist_ok=True)
        self._kept_file().write_text("".join(f"{u} {name}".strip() + "\n" for u, name in left))
        self.read_places()
        self.place_at = min(self.place_at, len(self.places) - 1)

    def go_to(self):
        def finish(text):
            head, tail = os.path.split(os.path.expanduser(text))
            with contextlib.suppress(OSError):
                names = sorted(e.name for e in os.scandir(head or "/") if e.is_dir() and e.name.startswith(tail) and (tail or not e.name.startswith(".")))
                if names:
                    start = os.path.commonprefix(names)
                    return os.path.join(head, start) + ("/" if len(names) == 1 else "")
            return text

        folder = self.ask("Go to", f"{self.pane.folder}/", complete=finish)
        if folder:
            self.on_places = False
            self.show(folder)

    def search(self):
        text = self.ask("Search for a name in this folder", "")
        if not text:
            return
        pane, folder = self.pane, self.pane.folder
        tell_desktop("clicked", f"find {path_text(folder)} -iname {shlex.quote(f'*{text}*')}")

        def finished(found):
            if not pane.special:
                pane.back.append(pane.folder)
            entries = []
            for path in found:
                with contextlib.suppress(OSError):
                    entries.append(Entry(path, where=path_text(os.path.dirname(path))))
            pane.special, pane.at, pane.top = "found", 0, 0
            pane.marked.clear()
            pane.fill(entries, self.sort)
            self.say(f"{len(found)} found. Esc goes back." if len(found) < 500 else "The first 500. Esc goes back.")

        self.start(f"Searching for {text}", lambda work: list(fileops.find(folder, text, self.hidden, lambda: not work.stopped)), finished)

    def next_sort(self):
        self.sort = SORTS[(SORTS.index(self.sort) + 1) % len(SORTS)]
        for pane in self.panes:
            pane.fill(pane.entries, self.sort)
        self.say(f"Sorted by {self.sort}")

    def show_hidden(self):
        self.hidden = not self.hidden
        self.refresh()
        self.say("Hidden files are shown" if self.hidden else "Hidden files are not shown")

    def two_sides(self):
        self.two = not self.two
        self.active = 0
        if self.two:
            self.panes[1].folder, self.panes[1].special = self.pane.folder, None
            self.refresh()
            self.active = 1

    def shell(self):
        line = f"cd {path_text(self.pane.folder)}"
        if os.environ.get("VAPOR_SOCKET"):
            subprocess.Popen(["vapor-term", "--run", line], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            self.outside([os.environ.get("SHELL", "/bin/bash")])

    def leave(self):
        self.quit = not self.job or self.confirm(f"{self.job.text} is not finished.", "Stop it and close")

    # Changing files

    def mark(self):
        if entry := self.pane.current:
            self.pane.marked ^= {entry.path}
            self.move(1)

    def mark_all(self):
        paths = {e.path for e in self.pane.entries}
        self.pane.marked = set() if self.pane.marked == paths else paths

    def start(self, text, work, finished=lambda result: None):
        if self.job:
            self.say(f"{self.job.text} is not finished yet.", True)
            return
        self.say("")
        self.job = Job(text, work, finished)

    def real_folder(self):
        """Whether things can be put in what is on the screen."""
        if self.pane.special:
            self.say("Go to a folder first. This is only a list.", True)
        return not self.pane.special

    def take(self, how):
        paths = [str(e.path) for e in self.pane.chosen()]
        if not paths or self.pane.special == "trash":
            return
        CLIPBOARD.write_text(json.dumps([how, paths]))
        self.pane.marked.clear()
        self.say(f"{self.count(paths)} {'copied' if how == 'copy' else 'cut'}. Go to a folder and press v.")

    @staticmethod
    def count(paths):
        return clean(Path(paths[0]).name) if len(paths) == 1 else f"{len(paths)} things"

    def paste(self):
        if not self.real_folder():
            return
        try:
            if os.stat(CLIPBOARD).st_uid != os.getuid():
                raise OSError
            how, paths = json.loads(CLIPBOARD.read_text())
        except (OSError, ValueError):
            self.say("Nothing to paste. Press c on a file first.")
            return
        paths = [p for p in paths if os.path.lexists(p)]
        if not paths:
            self.say("What you copied is no longer there.", True)
            return
        folder = self.pane.folder
        names = " ".join(path_text(p) for p in paths[:3]) + (" ..." if len(paths) > 3 else "")
        if how == "copy":
            tell_desktop("clicked", f"cp -r {names} {path_text(folder)}")
            self.start(f"Copying {self.count(paths)}", lambda work: work.copy(paths, folder), lambda pairs: self.did("made", pairs))
        else:
            tell_desktop("clicked", f"mv {names} {path_text(folder)}")
            CLIPBOARD.unlink(missing_ok=True)
            self.start(f"Moving {self.count(paths)}", lambda work: work.move(paths, folder), lambda pairs: self.did("moved", pairs))

    def did(self, what, pairs):
        """Remembers it for undo, and shows the first new thing."""
        if pairs:
            self.undo.append((what, pairs))
            self.refresh(keep=Path(pairs[0][1]))
            self.say("Done. Press u to undo.")

    def undo_last(self):
        if self.job or not self.undo:
            self.say("There is nothing to undo." if not self.job else "Wait until this is finished.")
            return
        what, pairs = self.undo.pop()

        def back(work):
            """Returns what could not be undone."""
            problems = []
            steps = pairs[::-1]
            if what == "trashed":
                steps = fileops.find_trashed([old for old, _ in pairs])
            for done, (old, new) in enumerate(steps):
                work.report(done, len(steps))
                try:
                    if what == "trashed":
                        fileops.restore(old, new)
                    elif what == "made":
                        Gio.File.new_for_path(str(new)).trash(None)
                    elif os.path.lexists(old):
                        problems.append(f"{old.name} is there again")
                    else:
                        now = work.move([new], old.parent)[0][1] if new.parent != old.parent else new
                        fileops.rename(now, old.name)
                except (OSError, GLib.Error) as error:
                    problems.append(getattr(error, "strerror", None) or str(error))
            return problems

        def finished(problems):
            self.refresh(keep=pairs[0][0])
            self.say(problems[0] if problems else "Undone.", bool(problems))

        self.start("Undoing", back, finished)

    def rename(self):
        entry = self.pane.current
        if self.on_places or not entry or self.pane.special == "trash":
            return
        name = self.ask("New name", entry.name, len(fileops.split_name(entry.name, entry.is_folder)[0]))
        if not name or name == entry.name:
            return
        try:
            new = fileops.rename(entry.path, name)
        except OSError as error:
            self.say(error.strerror, True)
            return
        tell_desktop("clicked", f"mv {path_text(entry.path)} {path_text(new)}")
        if self.pane.special == "found":
            self.pane.entries[self.pane.at] = Entry(new, where=entry.where)
        self.did("moved", [(entry.path, new)])

    def new_folder(self):
        self._make("New folder", "mkdir", os.mkdir)

    def new_file(self):
        self._make("New file", "touch", lambda path: open(path, "x").close())

    def _make(self, text, command, make):
        if not self.real_folder():
            return
        name = self.ask(text, "")
        if name is None:
            return
        problem = fileops.check_name(name)
        path = self.pane.folder / name
        try:
            if problem:
                raise OSError(0, problem)
            make(path)
        except OSError as error:
            self.say(error.strerror, True)
            return
        tell_desktop("clicked", f"{command} {path_text(path)}")
        self.did("made", [(path, path)])

    def trash(self):
        if self.on_places:
            self.eject()
            return
        entries = self.pane.chosen()
        if self.pane.special == "trash":
            self.delete()
            return
        if not entries:
            return
        names = self.count([e.path for e in entries])

        def work(job):
            """Returns what is in the trash now, and the first thing that went wrong."""
            gone, problem = [], ""
            for done, entry in enumerate(entries):
                if job.stopped:
                    break
                job.report(done, len(entries))
                try:
                    Gio.File.new_for_path(str(entry.path)).trash(None)
                    gone.append((entry.path, entry.path))
                except GLib.Error as error:
                    problem = problem or error.message
            return gone, problem

        def finished(result):
            gone, problem = result
            if gone:
                tell_desktop("clicked", f"gio trash {path_text(gone[0][0])}" + (" ..." if len(gone) > 1 else ""))
                self.undo.append(("trashed", gone))
                self.refresh()
            if problem:
                self.say(problem, True)
            else:
                self.say(f"{self.count([g[0] for g in gone])} is in the trash. Press u to undo." if gone else "Stopped.")

        self.pane.marked.clear()
        self.start(f"Moving {names} to the trash", work, finished)

    def delete(self):
        entries = self.pane.chosen()
        in_trash = self.pane.special == "trash"
        if self.on_places or not entries:
            return
        names = clean(entries[0].name) if len(entries) == 1 else f"these {len(entries)} things"
        if not self.confirm(f"Delete {names} for good? This cannot be undone.", "Delete for good"):
            return
        paths = [e.path for e in entries]

        def work(job):
            for path in paths:
                if job.stopped:
                    raise Stopped
                (fileops.delete_trashed if in_trash else fileops.delete)(path)

        self.pane.marked.clear()
        self.start(f"Deleting {names}", work, lambda _r: self.say("Deleted."))

    def restore(self):
        entries = self.pane.chosen()

        def work(job):
            """Returns where the last one went, and what went wrong."""
            back, problem = None, ""
            for done, entry in enumerate(entries):
                job.report(done, len(entries))
                try:
                    _, back = fileops.restore(entry.path, entry.came_from)
                except OSError as error:
                    problem = error.strerror
            return back, problem

        def finished(result):
            back, problem = result
            self.pane.marked.clear()
            self.refresh()
            self.say(problem or f"{clean(back.name)} is back in {path_text(back.parent)}", bool(problem))

        if entries:
            self.start("Putting back", work, finished)

    def pack(self):
        entries = self.pane.chosen()
        if not entries or not self.real_folder():
            return
        folder, first = self.pane.folder, entries[0]
        if len(entries) == 1 and not first.is_folder and first.name.lower().endswith(fileops.ARCHIVES):
            self.start(f"Unpacking {first.name}", lambda work: work.unpack(first.path, folder), lambda new: self.did("made", [(new, new)]))
        else:
            paths = [e.path for e in entries]
            self.start(f"Zipping {self.count(paths)}", lambda work: work.pack(paths, folder), lambda new: self.did("made", [(new, new)]))

    def open_with(self):
        entry = self.pane.current
        if self.on_places or not entry or self.pane.special == "trash":
            return

        def find():
            kind = Gio.File.new_for_path(str(entry.path)).query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None).get_content_type()
            return Gio.AppInfo.get_all_for_type(kind)

        try:
            apps = self.patiently("Looking for apps", find)
        except (OSError, GLib.Error):
            apps = []
        self.choose(f"Open {entry.name} with", [
            *((a.get_display_name(), "", lambda a=a: self._begin(["gio", "launch", a.get_filename(), str(entry.path)], entry.path))
              for a in apps if isinstance(a, Gio.DesktopAppInfo) and a.get_filename()),
            ("nano, in this window", "e", self.edit)])

    def edit(self):
        entry = self.pane.current
        if not self.on_places and entry and not entry.is_folder and self.pane.special != "trash":
            tell_desktop("clicked", f"nano {path_text(entry.path)}")
            self.outside([*shlex.split(os.environ.get("EDITOR") or "nano"), str(entry.path)])

    def outside(self, command):
        """Runs a program that needs the whole window."""
        self.watch.alive = None
        curses.def_prog_mode()
        curses.endwin()
        try:
            subprocess.run(command, cwd=self.pane.folder, check=False)
        except OSError as error:
            self.say(f"{command[0]}: {error.strerror}", True)
        curses.reset_prog_mode()
        curses.curs_set(0)
        curses.raw()
        self.screen.clear()
        self.refresh()

    def details(self):
        entry = self.pane.current
        if not entry or self.on_places:
            return
        try:
            size = size_text(self.patiently(f"Adding up {entry.name}", fileops.size_of, entry.path))
        except OSError:
            size = "not known"
        lines = [("Size", size), ("Changed", time.strftime("%-d %b %Y  %H:%M", time.localtime(entry.changed))),
                 ("In", path_text(entry.came_from.parent if entry.came_from else entry.path.parent)),
                 ("Owner", fileops.owner(entry.path)), ("Permissions", stat.filemode(entry.mode))]
        if entry.is_link:
            lines.append(("Points to", os.readlink(entry.path)))
        items = [(f"{name:<13}{clean(value)}", "", lambda: None) for name, value in lines]
        if not entry.is_folder and not entry.is_link and self.pane.special != "trash":
            can_run = entry.mode & 0o100

            def switch():
                try:
                    os.chmod(entry.path, stat.S_IMODE(entry.mode) ^ 0o100)
                    tell_desktop("clicked", f"chmod u{'-' if can_run else '+'}x {path_text(entry.path)}")
                    self.refresh()
                except OSError as error:
                    self.say(error.strerror, True)

            items.append((f"{'Runs':<13}{'as a program. Choose to stop that' if can_run else 'not as a program. Choose to allow it'}", "", switch))
        self.choose(entry.name, items)

    def menu(self):
        if self.pane.special == "trash":
            items = [("Put back", "Enter", self.restore), ("Mark", "Space", self.mark), ("Mark everything", "a", self.mark_all),
                     ("Delete for good", "D", self.delete), ("Go back", "b", self.go_back)]
        elif self.on_places:
            items = [("Open", "Enter", self.open), ("Take the drive out", "d", self.eject), ("Take out of the places", "k", self.keep_place)]
        else:
            items = self.actions
        self.choose("What to do", items)

    # Drawing

    def put(self, y, x, text, style=PLAIN, more=0):
        height, width = self.screen.getmaxyx()
        if 0 <= y < height and 0 <= x < width:
            with contextlib.suppress(curses.error):  # the last corner of the screen always complains
                self.screen.addstr(y, x, clean(text), curses.color_pair(style) | more)

    def draw(self):
        height, width = self.screen.getmaxyx()
        self.screen.erase()
        self.rows = max(1, height - 5)
        side = SIDE if width >= 70 else 0
        wide = width >= PREVIEW and not self.two
        room = width - side
        listing = room * 3 // 5 if wide else room // 2 if self.two else room
        self.areas = []
        if side:
            for y, (name, _place) in enumerate(self.places[: self.rows]):
                here = self.on_places and y == self.place_at
                self.put(y + 2, 0, fit(f" {name}", side - 2), EMBER if here else DIM, curses.A_REVERSE if here else 0)
        for number in range(2 if self.two else 1):
            x = side + number * listing
            self.areas.append((x, listing - 2))
            self.draw_pane(self.panes[number], x, listing - 2, number == self.active and not self.on_places)
        if wide:
            self.draw_preview(side + listing, width - side - listing)
        self.draw_bottom(height, width)
        self.screen.refresh()

    def draw_pane(self, pane, x, width, active):
        title = {"trash": "Trash", "found": "Found"}.get(pane.special) or path_text(pane.folder)
        self.put(0, x, fit(title, width), EMBER if active else PLAIN)
        if not pane.entries:
            self.put(2, x, fit("The trash is empty." if pane.special == "trash" else "This folder is empty.", width), DIM)
        pane.top = min(max(pane.top, pane.at - self.rows + 1), pane.at, max(0, len(pane.entries) - self.rows))
        for y, entry in enumerate(pane.entries[pane.top: pane.top + self.rows]):
            here, marked = active and pane.top + y == pane.at, entry.path in pane.marked
            last = width if width < 46 else width - 24
            name = f"{'*' if marked else ' '} {entry.name}{'/' if entry.is_folder else ''}"
            style = HOT if marked else TIDE if entry.is_folder else PLAIN
            text = fit(name, last)
            if width >= 46:
                changed = time.localtime(entry.changed)
                when = time.strftime("%-d %b %H:%M" if changed.tm_year == time.localtime().tm_year else "%-d %b %Y", changed)
                text += fit(entry.where, 24) if entry.where else fit("" if entry.is_folder else size_text(entry.size), 9, True) + fit(when, 14, True) + " "
            self.put(y + 2, x, text, style, curses.A_REVERSE if here else 0)

    def draw_preview(self, x, width):
        entry = self.pane.current
        if not entry:
            return
        if self.preview[0] != entry.path:
            self.preview = (entry.path, ["..."])
            self._read_preview_later(entry)
        self.put(0, x, fit(entry.name, width), DIM)
        for y, line in enumerate(self.preview[1][: self.rows]):
            self.put(y + 2, x, fit(line.expandtabs(4), width), DIM)

    def _read_preview_later(self, entry):
        """The preview fills itself in, so moving through a list never waits for it."""
        def read():
            try:
                lines = self.read_preview(entry)
            except Exception as error:  # noqa: BLE001 - a preview is never worth stopping for
                lines = [str(error)]
            if self.preview[0] == entry.path:
                self.preview = (entry.path, lines)

        if self.previewer and self.previewer.is_alive():
            self.preview = (None, self.preview[1])  # tried again once the last one is done
            return
        self.previewer = threading.Thread(target=read, daemon=True)
        self.previewer.start()
        self.previewer.join(0.04)

    def _is_text(self, path):
        try:
            info = os.stat(path)
            if not stat.S_ISREG(info.st_mode) or not info.st_size:
                return False  # files of the system itself say 0 bytes, and some never end
            with open(path, "rb") as file:
                start = file.read(4096)
        except OSError:
            return False
        return b"\0" not in start

    def read_preview(self, entry):
        try:
            if entry.is_folder:
                names = sorted(e.name + ("/" if e.is_dir() else "") for e in os.scandir(entry.path) if self.hidden or not e.name.startswith("."))
                return names or ["empty"]
            if self._is_text(entry.path):
                with open(entry.path, "rb") as file:
                    return file.read(16384).decode("utf-8", "replace").splitlines() or ["empty"]
        except OSError as error:
            return [error.strerror]
        kind, _ = Gio.content_type_guess(entry.name, None)
        return [Gio.content_type_get_description(kind), size_text(entry.size)]

    def draw_bottom(self, height, width):
        pane = self.pane
        if self.job:
            share = self.job.done / self.job.total if self.job.total else 0
            text = fit(f"{self.job.text}   Esc stops it", width // 2)
            line = width - width // 2 - 2
            self.put(height - 2, 0, text)
            self.put(height - 2, width // 2, "\u2501" * int(line * min(1, share)), EMBER)
        elif self.note:
            self.put(height - 2, 0, fit(self.note, width - 1), HOT if self.note_bad else EMBER)
        else:
            chosen = pane.chosen() if pane.marked else []
            size = sum(e.size for e in chosen if not e.is_folder)
            text = f"{len(chosen)} marked, {size_text(size)}" if chosen else f"{len(pane.entries)} here"
            free = None if pane.special else self.free
            self.put(height - 2, 0, fit(text + (f", {size_text(free)} free" if free is not None else ""), width - 1), DIM)
        if pane.special == "trash":
            keys = [("Enter", "put back", "\n"), ("D", "delete for good", "D"), ("Esc", "back", "\x1b")]
        elif self.on_places:
            keys = [("Enter", "open", "\n"), ("d", "take drive out", "d"), ("Tab", "to the files", "\t")]
        else:
            keys = [("Enter", "open", "\n"), ("Left", "up", curses.KEY_LEFT), ("c", "copy", "c"), ("x", "cut", "x"), ("v", "paste", "v"), ("r", "rename", "r"),
                    ("d", "trash", "d"), ("n", "new folder", "n"), ("/", "search", "/"), ("Tab", "places", "\t")]
        keys.append(("m", "all keys", "m"))
        self.buttons, x = [], 0
        for key, what, press in keys:
            if x + len(key) + len(what) + 1 >= width:
                break
            self.put(height - 1, x, key, TIDE)
            self.put(height - 1, x + len(key) + 1, what, DIM)
            end = x + len(key) + len(what) + 1
            self.buttons.append((x, end, press))
            x = end + 3

    # Questions

    def key(self):
        """Waits for a key. Files on the disk and other apps are looked after in between."""
        self.still_here()
        try:
            key = self.screen.get_wch()
        except curses.error:
            self.tick()
            return None
        return self._rest_of_key() if key == "\x1b" else key

    def _rest_of_key(self):
        """Esc alone, or the start of a key that curses does not know. Its letters must not count as keys."""
        rest = ""
        self.screen.timeout(0)
        with contextlib.suppress(curses.error):
            rest = self.screen.get_wch()
            while rest in ("[", "O") or not ("@" <= str(rest)[-1] <= "~"):
                rest += self.screen.get_wch()
        self.screen.timeout(TICK)
        return {"": "\x1b", "[H": curses.KEY_HOME, "[F": curses.KEY_END}.get(rest)

    def ask(self, text, value, at=None, complete=None):
        """A line to type in. Returns None after Esc."""
        at, fresh = len(value) if at is None else at, at is not None
        while True:
            self.draw()
            height, width = self.screen.getmaxyx()
            start = len(text) + 2
            room = max(4, width - start - 1)
            first = max(0, at - room + 1)
            self.put(height - 2, 0, " " * (width - 1))
            self.put(height - 2, 0, text, TIDE)
            self.put(height - 2, start, value[first: first + room], EMBER if fresh else PLAIN)
            curses.curs_set(1)
            with contextlib.suppress(curses.error):
                self.screen.move(height - 2, start + sum(map(width_of, value[first:at])))
            key = self.key()
            curses.curs_set(0)
            if key == "\x1b":
                return None
            if key in ("\n", "\r", curses.KEY_ENTER):
                return value
            if key == "\t" and complete:
                value = complete(value)
                at = len(value)
            elif key == curses.KEY_LEFT:
                at = max(0, at - 1)
            elif key == curses.KEY_RIGHT:
                at = min(len(value), at + 1)
            elif key in (curses.KEY_HOME, "\x01"):
                at = 0
            elif key in (curses.KEY_END, "\x05"):
                at = len(value)
            elif key in (curses.KEY_BACKSPACE, "\x7f", "\b"):
                # The first press on a suggested name clears it, like marked text elsewhere.
                value, at = (value[at:], 0) if fresh else (value[: max(0, at - 1)] + value[at:], max(0, at - 1))
            elif key == curses.KEY_DC:
                value = value[:at] + value[at + 1:]
            elif key == "\x15":
                value, at = value[at:], 0
            elif isinstance(key, str) and key.isprintable():
                value, at = (key + value[at:], 1) if fresh else (value[:at] + key + value[at:], at + 1)
            elif key is None:
                continue
            fresh = False

    def confirm(self, text, action):
        return self.choose(text, [("Keep it", "", lambda: False), (action, "", lambda: True)]) is True

    def choose(self, title, items):
        """A list to pick from. Its letters work too. Returns what the choice returned."""
        lines = [i for i in items if i]
        at = top = 0
        while True:
            self.draw()
            height, width = self.screen.getmaxyx()
            wide = min(width - 2, max(sum(map(width_of, clean(title))), *(len(clean(t)) + len(k) + 4 for t, k, _ in lines)) + 4)
            rows = min(len(lines), height - 4)
            top = min(max(top, at - rows + 1), at)
            y, x = max(0, (height - rows - 3) // 2), (width - wide) // 2
            for line in range(rows + 3):
                self.put(y + line, x, " " * wide)
            self.put(y, x + 2, fit(title, wide - 4), EMBER)
            for line, (text, letter, _) in enumerate(lines[top: top + rows]):
                here = top + line == at
                self.put(y + 2 + line, x, "  " + fit(text, wide - 4 - len(letter)) + letter + "  ", EMBER if here else PLAIN, curses.A_REVERSE if here else 0)
            self.screen.refresh()
            key = self.key()
            if key in ("\x1b", "q"):
                return None
            if key == curses.KEY_MOUSE:
                with contextlib.suppress(curses.error):
                    _, mx, my, _, state = curses.getmouse()
                    if state & LEFT:
                        if not (y <= my < y + rows + 3 and x <= mx < x + wide):
                            return None
                        if 0 <= my - y - 2 < rows:
                            return self._chosen(lines[top + my - y - 2])
            elif key in (curses.KEY_DOWN, "j", "\t"):
                at = (at + 1) % len(lines)
            elif key in (curses.KEY_UP, "k") and not any(k == key for _, k, _ in lines):
                at = (at - 1) % len(lines)
            elif key == curses.KEY_UP:
                at = (at - 1) % len(lines)
            elif key in ("\n", "\r", curses.KEY_ENTER):
                return self._chosen(lines[at])
            elif isinstance(key, str) and (found := next((i for i in lines if i[1] == key), None)):
                return self._chosen(found)

    def _chosen(self, line):
        self.draw()
        return line[2]()

    # Running

    def mouse(self):
        try:
            _, x, y, _, state = curses.getmouse()
        except curses.error:
            return
        height, _ = self.screen.getmaxyx()
        if state & curses.BUTTON4_PRESSED:
            self.move(-3)
        elif state & getattr(curses, "BUTTON5_PRESSED", 0x200000):
            self.move(3)
        elif state & (LEFT | RIGHT):
            if y == height - 1:
                press = next((p for a, b, p in self.buttons if a <= x < b), None)
                if press:
                    self.keys[press]()
                return
            if x < self.areas[0][0]:
                if 0 <= y - 2 < len(self.places):
                    self.on_places, self.place_at = True, y - 2
                    self.open_place()
                return
            number = next((n for n, (start, wide) in enumerate(self.areas) if start <= x < start + wide), None)
            if number is None:
                return
            self.on_places, self.active = False, number
            line = self.pane.top + y - 2
            if y < 2 or line >= len(self.pane.entries):
                return
            now, spot = time.monotonic(), (number, self.pane.entries[line].path)
            self.pane.at = line
            if state & RIGHT:
                self.menu()
            elif self.click[1] == spot and now - self.click[0] < DOUBLE_CLICK:
                self.click = (0, None)
                self.open()
            else:
                self.click = (now, spot)

    def tick(self):
        """What happens while nobody presses a key."""
        if time.monotonic() - self.drives_read > 5:
            self.read_drives()
        if self.job and not self.job.thread.is_alive():
            job, self.job = self.job, None
            self.refresh()
            if job.error:
                self.say(job.error, job.error != "Stopped.")
            else:
                job.finished(job.result)
        if self.go_file:
            stamp = self._stamp(self.go_file)
            if stamp and stamp != self.go_stamp:
                self.go_stamp = stamp
                self.show(Path(self.go_file).read_text())
        now = time.monotonic()
        if not self.job and now - self.pane.looked > 1:
            self.pane.looked = now
            if self.previewer and self.previewer.is_alive():
                return  # the disk is busy
            if any(not p.special and p.stamp != self._stamp(p.folder) for p in self.panes[: 1 + self.two]):
                self.refresh()

    def run(self):
        self.read_places()
        self.go_stamp = self._stamp(self.go_file) if self.go_file else None
        self.watch = Watch(threading.get_ident())
        if not self.show(self.pane.folder):
            self.show(Path.home())
        steps = {curses.KEY_DOWN: 1, "j": 1, curses.KEY_UP: -1, curses.KEY_HOME: -(10**9), curses.KEY_END: 10**9}
        while not self.quit:
            self.draw()
            key = self.key()
            if key is None or key == curses.KEY_RESIZE:
                continue
            if key == curses.KEY_MOUSE:
                self.mouse()
            elif key in steps or key in (curses.KEY_NPAGE, curses.KEY_PPAGE):
                self.move(steps.get(key) or (self.rows if key == curses.KEY_NPAGE else -self.rows))
            elif key in self.keys:
                if self.note and not self.job:
                    self.say("")
                self.keys[key]()
        if self.job:
            # Lets it take away what is half done.
            self.job.work.stop()
            self.job.thread.join(10)


def main():
    where = sys.argv[1] if len(sys.argv) > 1 else "."
    os.environ.setdefault("TERM", "xterm-256color")
    curses.wrapper(lambda screen: Browser(screen, where, os.environ.get("VAPOR_FILES_GO")).run())
