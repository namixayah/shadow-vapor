"""Tests for finding updates, with made-up answers from GitHub and apt."""

import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shell"))

from vaporshell import updates  # noqa: E402

OLD, NEW = "a" * 40, "b" * 40


def commit(message, parents=1):
    return {"commit": {"message": message}, "parents": [{}] * parents}


class Updates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name, "shadow-vapor")
        self.home.mkdir()
        old = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = folder.name
        self.addCleanup(lambda: os.environ.pop("XDG_DATA_HOME") if old is None else os.environ.update(XDG_DATA_HOME=old))

    def check(self, ask):
        found = updates.Found()
        updates.check_vapor(found, ask)
        return found

    def test_new_version_with_news(self):
        (self.home / "version").write_text(OLD + "\n")
        answers = {"commits/main": {"sha": NEW}, f"compare/{OLD}...{NEW}": {"ahead_by": 3, "commits": [
            commit("First\n\nwhy"), commit("Second"), commit("Merge", 2)]}}
        found = self.check(answers.__getitem__)
        self.assertEqual((found.vapor, found.news), ("new", ["Second", "First"]))

    def test_up_to_date(self):
        (self.home / "version").write_text(NEW)
        self.assertEqual(self.check({"commits/main": {"sha": NEW}}.__getitem__).vapor, "same")

    def test_no_version_written_down(self):
        self.assertEqual(self.check({"commits/main": {"sha": NEW}}.__getitem__).vapor, "unknown")

    def test_installed_version_is_gone(self):
        (self.home / "version").write_text(OLD)

        def ask(path):
            if path == "commits/main":
                return {"sha": NEW}
            raise urllib.error.HTTPError(path, 404, "Not Found", None, None)
        self.assertEqual(self.check(ask).vapor, "new")

    def test_no_network(self):
        def ask(_path):
            raise urllib.error.URLError("no network")
        self.assertEqual(self.check(ask).vapor, "Could not reach GitHub.")

    def test_apt(self):
        text = ("Listing...\nbash/resolute-updates 5.3-2ubuntu1 arm64 [upgradable from: 5.3-1ubuntu1]\n"
                "libc6/resolute-updates,resolute-security 2.43-1 arm64 [upgradable from: 2.42]\n")
        self.assertEqual(updates.read_apt(text), [("bash", "5.3-2ubuntu1"), ("libc6", "2.43-1")])

    def test_pacman(self):
        text = "gtk4 1:4.24.1-1 -> 1:4.24.2-1\nlinux-omarchy 7.3.1-1 -> 7.3.2-1\n"
        self.assertEqual(updates.read_pacman(text), [("gtk4", "1:4.24.2-1"), ("linux-omarchy", "7.3.2-1")])


if __name__ == "__main__":
    unittest.main()
