"""Tests for copying, moving and trashing, where a mistake would lose somebody's files."""

import os
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shell"))

from vaporshell import fileops  # noqa: E402
from vaporshell.fileops import Stopped, Work  # noqa: E402


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.a, self.b = self.top / "a", self.top / "b"
        self.a.mkdir()
        self.b.mkdir()
        (self.a / "notes.txt").write_text("mine")
        (self.a / "sub").mkdir()
        (self.a / "sub" / "deep.txt").write_text("deep")
        (self.a / "link").symlink_to("notes.txt")

    def test_copy_never_replaces(self):
        (self.b / "notes.txt").write_text("other")
        [(_, new)] = Work().copy([self.a / "notes.txt"], self.b)
        self.assertEqual(new.name, "notes 2.txt")
        self.assertEqual((self.b / "notes.txt").read_text(), "other")
        self.assertEqual(new.read_text(), "mine")

    def test_copy_folder_keeps_links_and_modes(self):
        os.chmod(self.a / "notes.txt", 0o600)
        Work().copy([self.a], self.b)
        self.assertEqual(os.readlink(self.b / "a/link"), "notes.txt")
        self.assertEqual((self.b / "a/sub/deep.txt").read_text(), "deep")
        self.assertEqual((self.b / "a/notes.txt").stat().st_mode & 0o777, 0o600)

    def test_move_never_replaces(self):
        (self.b / "notes.txt").write_text("other")
        [(_, new)] = Work().move([self.a / "notes.txt"], self.b)
        self.assertEqual((new.name, (self.b / "notes.txt").read_text()), ("notes 2.txt", "other"))
        self.assertFalse((self.a / "notes.txt").exists())

    def test_move_to_the_same_folder_does_nothing(self):
        self.assertEqual(Work().move([self.a / "notes.txt"], self.a), [])
        self.assertTrue((self.a / "notes.txt").exists())

    @unittest.skipUnless(os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK), "needs a second drive")
    def test_move_to_another_drive(self):
        with tempfile.TemporaryDirectory(dir="/dev/shm") as other:
            Work().move([self.a], other)
            self.assertEqual(Path(other, "a/sub/deep.txt").read_text(), "deep")
            self.assertFalse(self.a.exists())

    @unittest.skipUnless(os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK), "needs a second drive")
    def test_a_failed_move_keeps_the_original(self):
        os.mkfifo(self.a / "pipe")
        with tempfile.TemporaryDirectory(dir="/dev/shm") as other:
            with self.assertRaises(OSError):
                Work().move([self.a], other)
            self.assertEqual(os.listdir(other), [])
        self.assertEqual((self.a / "sub/deep.txt").read_text(), "deep")

    def test_a_folder_cannot_go_inside_itself(self):
        for work in (Work().copy, Work().move):
            with self.assertRaises(OSError):
                work([self.a], self.a / "sub")
        self.assertTrue((self.a / "sub/deep.txt").exists())

    def test_stopping_leaves_no_half_copy(self):
        (self.a / "big").write_bytes(b"x" * (fileops.CHUNK * 3))
        work = Work(lambda done, _total: done and work.stop())
        with self.assertRaises(Stopped):
            work.copy([self.a / "big"], self.b)
        self.assertEqual(os.listdir(self.b), [])

    def test_rename_never_replaces(self):
        (self.a / "taken").write_text("other")
        with self.assertRaises(FileExistsError):
            fileops.rename(self.a / "notes.txt", "taken")
        for bad in ("", " ", "..", "x/y"):
            with self.assertRaises(OSError):
                fileops.rename(self.a / "notes.txt", bad)
        self.assertEqual((self.a / "taken").read_text(), "other")
        self.assertEqual(fileops.rename(self.a / "notes.txt", "new.txt").read_text(), "mine")

    def test_delete_does_not_follow_links(self):
        (self.b / "to-a").symlink_to(self.a)
        fileops.delete(self.b / "to-a")
        self.assertTrue((self.a / "notes.txt").exists())

    def test_archives(self):
        archive = Work().pack([self.a / "notes.txt", self.a / "sub"], self.top)
        self.assertEqual(archive.name, "Archive.zip")
        out = Work().unpack(archive, self.top)
        self.assertEqual((out / "sub/deep.txt").read_text(), "deep")
        self.assertEqual(Work().unpack(archive, self.top).name, "Archive 2")

    def test_archives_cannot_escape(self):
        with zipfile.ZipFile(self.top / "bad.zip", "w") as archive:
            archive.writestr("../escaped.txt", "x")
        Work().unpack(self.top / "bad.zip", self.b)
        self.assertFalse((self.top / "escaped.txt").exists())
        self.assertFalse((self.b / "escaped.txt").exists())

    def test_broken_archive_leaves_nothing(self):
        (self.top / "bad.tar.gz").write_bytes(b"not an archive")
        with self.assertRaises(OSError):
            Work().unpack(self.top / "bad.tar.gz", self.b)
        self.assertEqual(os.listdir(self.b), [])

    def test_trash_and_restore(self):
        trash = self.top / "data/Trash"
        (trash / "files").mkdir(parents=True)
        (trash / "info").mkdir()
        os.rename(self.a / "notes.txt", trash / "files/notes.txt")
        (trash / "info/notes.txt.trashinfo").write_text(
            f"[Trash Info]\nPath={self.a}/notes.txt\nDeletionDate=2026-12-28T10:00:00\n")
        old = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = str(self.top / "data")
        self.addCleanup(lambda: os.environ.pop("XDG_DATA_HOME") if old is None else os.environ.update(XDG_DATA_HOME=old))
        (self.a / "notes.txt").write_text("newer")
        [(path, place)] = fileops.find_trashed([self.a / "notes.txt"])
        _, new = fileops.restore(path, place)
        self.assertEqual((new.name, new.read_text(), (self.a / "notes.txt").read_text()), ("notes 2.txt", "mine", "newer"))
        self.assertEqual(os.listdir(trash / "info"), [])

    def test_find(self):
        (self.a / ".hidden-deep").write_text("")
        names = lambda hidden: sorted(os.path.basename(p) for p in fileops.find(self.top, "DEEP", hidden, lambda: True))  # noqa: E731
        self.assertEqual(names(False), ["deep.txt"])
        self.assertEqual(names(True), [".hidden-deep", "deep.txt"])

    def test_stop_from_another_thread(self):
        work = Work()
        threading.Thread(target=work.stop).start()
        while not work.stopped:
            pass
        with self.assertRaises(Stopped):
            work.copy([self.a], self.b)


if __name__ == "__main__":
    unittest.main()
