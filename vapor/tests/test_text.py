"""Tests for the parts that need no screen."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shell"))

from vaporshell.search import (  # noqa: E402
    Match,
    complete_path,
    is_command_line,
    path_text,
    suggest,
)
from vaporshell.words import explain  # noqa: E402

KNOWN = {"ls", "cat", "cd", "firefox", "rm"}


def meanings(line):
    return [meaning for _, meaning, _ in explain(line, KNOWN.__contains__, lambda name: None)]


class Words(unittest.TestCase):
    def test_flags_and_places(self):
        self.assertEqual(meanings("ls -la Music"), ["list what is in a folder", "with details, hidden files too", "the folder to look in"])

    def test_pipe_starts_a_new_command(self):
        self.assertEqual(meanings("ls | cat > out"), ["list what is in a folder", "send the result on to", "show what is in a file", "save the result in, replacing it", "this file"])

    def test_sudo_explains_what_follows(self):
        words = explain("sudo rm -rf old", KNOWN.__contains__, lambda name: None)
        self.assertEqual(words[1][1:], ("delete for good, there is no trash", True))
        self.assertEqual(words[2][1], "a folder and everything in it, without asking")

    def test_unknown_and_unfinished(self):
        self.assertEqual(meanings("lss"), ["not a command here"])
        self.assertEqual(len(explain("cat 'my fi", KNOWN.__contains__, lambda name: None)), 2)


class Search(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        base = Path(self.folder.name)
        (base / "Music").mkdir()
        (base / "my song.txt").touch()
        (base / ".hidden").touch()
        self.cwd = str(base)

    def test_settings_pages(self):
        pages = [Match("Wi-Fi", "setting: network, internet", "settings wi-fi"), Match("Sound", "setting: volume, speakers", "settings sound"),
                 Match("Sound of music", "file in ~", "xdg-open x")]
        found = [[m.text for m in suggest(line, self.cwd, KNOWN, pages)] for line in ("settings ", "settings wifi", "settings vol", "settings x")]
        self.assertEqual(found, [["Wi-Fi", "Sound"], ["Wi-Fi"], ["Sound"], []])

    def test_paths_are_quoted(self):
        self.assertEqual([p[0] for p in complete_path("m", self.cwd)], ["Music/", "'my song.txt'"])
        self.assertEqual(complete_path("m", self.cwd, folders_only=True)[0][1], "Music")
        self.assertEqual([p[1] for p in complete_path(".h", self.cwd)], [".hidden"])
        self.assertEqual(complete_path("/et", "/tmp")[0][0], "/etc/")

    def test_completes_inside_a_command(self):
        found = suggest("cat my", self.cwd, KNOWN, [])
        self.assertEqual(found[0].fill, "cat 'my song.txt'")
        self.assertEqual([m.text for m in suggest("cd ", self.cwd, KNOWN, [])], ["Music"])

    def test_names_that_start_the_same_come_first(self):
        things = [Match("My Firefox notes", "file", "nano"), Match("Firefox", "app", "firefox")]
        self.assertEqual(suggest("fire", self.cwd, KNOWN, things)[0].text, "Firefox")

    def test_only_real_commands_run(self):
        self.assertTrue(is_command_line("ls -l", KNOWN))
        self.assertTrue(is_command_line("./run.sh", KNOWN))
        self.assertFalse(is_command_line("holiday pictures", KNOWN))

    def test_home_is_short(self):
        self.assertEqual(path_text("/home/you/a b", "/home/you"), "~/'a b'")
        self.assertEqual(path_text("/home/youth", "/home/you"), "/home/youth")


if __name__ == "__main__":
    os.environ.setdefault("LC_ALL", "C.UTF-8")
    unittest.main()
