"""Copying, moving, trashing and packing files. Nothing here ever replaces a file that exists."""

import os
import pwd
import shutil
import stat
import tarfile
import zipfile
from configparser import ConfigParser, Error
from pathlib import Path
from urllib.parse import unquote

CHUNK = 1 << 20
ARCHIVES = tuple(ending for _, endings, _ in shutil.get_unpack_formats() for ending in endings)


class Stopped(Exception):
    """The person stopped the work."""


def split_name(name, is_folder=False):
    """The name and its ending, so that a number can go between them."""
    if is_folder:
        return name, ""
    for ending in sorted(ARCHIVES, key=len, reverse=True):
        if name.lower().endswith(ending) and len(name) > len(ending):
            return name[: -len(ending)], name[-len(ending):]
    return os.path.splitext(name)


def free_path(folder, name, is_folder=False):
    """A path in the folder that is not taken: "notes.txt", then "notes 2.txt"."""
    path = Path(folder, name)
    stem, ending = split_name(name, is_folder)
    number = 2
    while os.path.lexists(path):
        path = Path(folder, f"{stem} {number}{ending}")
        number += 1
    return path


def check_name(name):
    """Says what is wrong with a new name, or returns None."""
    if not name.strip() or name in (".", ".."):
        return "Type a name first."
    if "/" in name:
        return "A name cannot have / in it."
    if len(os.fsencode(name)) > 255:
        return "That name is too long."
    return None


def rename(path, name):
    """Gives a file another name in the same folder. Returns the new path."""
    problem = check_name(name)
    if problem:
        raise OSError(0, problem)
    new = Path(path).with_name(name)
    if os.path.lexists(new) and not (new.name.lower() == Path(path).name.lower() and os.path.samefile(new, path)):
        raise FileExistsError(17, f"{name} is already there.")
    os.rename(path, new)
    return new


def size_of(path):
    """Bytes in a file, or in everything inside a folder."""
    try:
        info = os.lstat(path)
    except OSError:
        return 0
    if not stat.S_ISDIR(info.st_mode):
        return info.st_size
    total = 0
    for folder, _, names in os.walk(path):
        for name in names:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass
    return total


def is_inside(path, folder):
    """Whether the path is the folder, or somewhere in it."""
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip("/") + "/")


class Work:
    """One long job. `progress(done, total)` is called often, and `stop()` ends it from another thread."""

    def __init__(self, progress=lambda done, total: None):
        self._progress = progress
        self.stopped = False
        self._done = self._total = 0

    def stop(self):
        self.stopped = True

    def _step(self, size=0):
        if self.stopped:
            raise Stopped
        self._done += size
        self._progress(self._done, self._total)

    # Copying and moving

    def copy(self, paths, folder):
        """Copies everything into the folder. Returns pairs of old and new paths."""
        self._check(paths, folder)
        self._total = sum(size_of(p) for p in paths)
        return [(Path(p), self._copy_to(Path(p), folder)) for p in paths]

    def move(self, paths, folder):
        self._check(paths, folder)
        paths = [Path(p) for p in paths if not os.path.samefile(Path(p).parent, folder)]
        pairs, slow = [], []
        for path in paths:
            self._step()
            if os.lstat(path).st_dev != os.stat(folder).st_dev or os.path.ismount(path):
                slow.append(path)
                continue
            new = free_path(folder, path.name, _is_folder(path))
            os.rename(path, new)
            pairs.append((path, new))
        self._total = sum(size_of(p) for p in slow)
        for path in slow:
            new = self._copy_to(path, folder)
            # Only once the whole copy is there.
            delete(path)
            pairs.append((path, new))
        return pairs

    @staticmethod
    def _check(paths, folder):
        for path in paths:
            if _is_folder(path) and is_inside(folder, path):
                raise OSError(0, f"{Path(path).name} cannot go inside itself.")

    def _copy_to(self, path, folder):
        new = free_path(folder, path.name, _is_folder(path))
        try:
            self._copy_one(path, new)
        except BaseException:
            # A half copy looks finished, which is worse than none.
            if os.path.lexists(new):
                delete(new)
            raise
        return new

    def _copy_one(self, path, new):
        self._step()
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode):
            os.symlink(os.readlink(path), new)
        elif stat.S_ISDIR(info.st_mode):
            os.mkdir(new, 0o700)
            for name in os.listdir(path):
                self._copy_one(path / name, new / name)
            shutil.copystat(path, new)
        elif stat.S_ISREG(info.st_mode):
            with open(path, "rb") as source, open(new, "xb") as target:
                while part := source.read(CHUNK):
                    target.write(part)
                    self._step(len(part))
            shutil.copystat(path, new)
        else:
            raise OSError(0, f"{path.name} is not a file that can be copied.")

    # Archives

    def pack(self, paths, folder):
        """Puts everything in one zip file next to it. Returns its path."""
        paths = [Path(p) for p in paths]
        self._total = sum(size_of(p) for p in paths)
        stem = split_name(paths[0].name, _is_folder(paths[0]))[0] if len(paths) == 1 else "Archive"
        new = free_path(folder, f"{stem}.zip")
        try:
            with open(new, "xb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
                for path in paths:
                    self._pack_one(archive, path, path.name)
        except BaseException:
            new.unlink(missing_ok=True)
            raise
        return new

    def _pack_one(self, archive, path, name):
        self._step()
        info = os.stat(path)
        if stat.S_ISDIR(info.st_mode):
            if path.is_symlink():
                return
            archive.write(path, name)
            for child in sorted(os.listdir(path)):
                self._pack_one(archive, path / child, f"{name}/{child}")
        elif stat.S_ISREG(info.st_mode):
            entry = zipfile.ZipInfo.from_file(path, name, strict_timestamps=False)
            entry.compress_type = zipfile.ZIP_DEFLATED
            with open(path, "rb") as source, archive.open(entry, "w", force_zip64=info.st_size > 1 << 30) as part_of:
                while part := source.read(CHUNK):
                    part_of.write(part)
                    self._step(len(part))

    def unpack(self, path, folder):
        """Unpacks into a new folder named after the archive. Returns that folder."""
        path = Path(path)
        new = free_path(folder, split_name(path.name)[0], True)
        os.mkdir(new)
        try:
            if zipfile.is_zipfile(path):
                with zipfile.ZipFile(path) as archive:
                    entries = archive.infolist()
                    self._total = sum(e.file_size for e in entries)
                    for entry in entries:
                        archive.extract(entry, new)
                        self._step(entry.file_size)
            else:
                with tarfile.open(path) as archive:
                    for entry in archive:
                        # "data" refuses anything that would land outside the new folder.
                        archive.extract(entry, new, filter="data")
                        self._step()
        except RuntimeError as error:
            delete(new)
            raise OSError(0, "This archive has a password. Unpack it in the shell with: unzip") from error
        except (zipfile.BadZipFile, tarfile.TarError, EOFError, NotImplementedError) as error:
            delete(new)
            raise OSError(0, f"{path.name} cannot be unpacked: {error}") from error
        except BaseException:
            delete(new)
            raise
        return new


def _is_folder(path):
    return os.path.isdir(path) and not os.path.islink(path)


def delete(path):
    """Removes something for good."""
    if _is_folder(path):
        shutil.rmtree(path)
    else:
        os.unlink(path)


# Trash


def trash_folders():
    """The trash in your home and on every drive that has one."""
    data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    found = [(Path(data, "Trash"), Path("/"))]
    try:
        mounts = Path("/proc/self/mounts").read_text().splitlines()
    except OSError:
        mounts = []
    for line in mounts:
        top = Path(line.split()[1].encode().decode("unicode_escape"))
        if str(top).startswith(("/media/", "/mnt/", "/run/media/", "/home")):
            found += [(top / f".Trash-{os.getuid()}", top), (top / f".Trash/{os.getuid()}", top)]
    return [(trash, top) for trash, top in found if os.access(trash / "files", os.R_OK)]


def trashed():
    """What is in the trash: (path in the trash, where it was, when it was put there)."""
    out = []
    for trash, top in trash_folders():
        for entry in os.scandir(trash / "files"):
            info = ConfigParser(interpolation=None)
            try:
                info.read_string((trash / "info" / f"{entry.name}.trashinfo").read_text())
                came_from = top / unquote(info["Trash Info"]["Path"])
                when = info["Trash Info"].get("DeletionDate", "")
            except (OSError, Error, KeyError, UnicodeDecodeError):
                came_from, when = None, ""
            out.append((Path(entry.path), came_from, when))
    return out


def find_trashed(paths):
    """The newest thing in the trash for each of these old places."""
    wanted, found = {str(p) for p in paths}, {}
    for path, came_from, when in trashed():
        old = str(came_from)
        if old in wanted and when >= found.get(old, ("", ""))[1]:
            found[old] = (path, when)
    return [path for path, _ in found.values()]


def restore(path):
    """Puts something from the trash back where it was. Returns the pair of paths."""
    came_from = next((old for p, old, _ in trashed() if p == Path(path)), None)
    if not came_from:
        raise OSError(0, f"Nobody knows where {Path(path).name} was. Move it out by hand.")
    came_from.parent.mkdir(parents=True, exist_ok=True)
    new = free_path(came_from.parent, came_from.name, _is_folder(path))
    os.rename(path, new)
    _forget(path)
    return Path(path), new


def _forget(path):
    path = Path(path)
    (path.parent.parent / "info" / f"{path.name}.trashinfo").unlink(missing_ok=True)


def delete_trashed(path):
    delete(path)
    _forget(path)


# Looking


def find(folder, text, hidden, wanted, limit=500):
    """Everything under the folder with this text in its name. Stops when wanted() is false."""
    text, count = text.lower(), 0
    for place, folders, names in os.walk(folder):
        if not wanted():
            return
        if not hidden:
            folders[:] = [f for f in folders if not f.startswith(".")]
        for name in sorted(folders) + sorted(names):
            if text in name.lower() and (hidden or not name.startswith(".")):
                yield os.path.join(place, name)
                count += 1
                if count == limit:
                    return


def size_text(size):
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit == "bytes" or size >= 100 else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} TB"


def free_space(folder):
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None


def owner(path):
    try:
        number = os.lstat(path).st_uid
    except OSError:
        return ""
    try:
        return pwd.getpwuid(number).pw_name
    except KeyError:
        return str(number)
