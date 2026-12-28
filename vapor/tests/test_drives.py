"""Tests for reading the list of drives."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shell"))

from vaporshell.drives import read_drives  # noqa: E402

LIST = {"blockdevices": [
    {"path": "/dev/nvme0n1", "label": None, "size": "1T", "fstype": None, "hotplug": False, "rm": False, "mountpoints": [None], "children": [
        {"path": "/dev/nvme0n1p2", "label": None, "size": "1T", "fstype": "ext4", "hotplug": False, "rm": False, "mountpoints": ["/"]}]},
    {"path": "/dev/sda", "label": None, "size": "32G", "fstype": None, "hotplug": True, "rm": True, "mountpoints": [None], "children": [
        {"path": "/dev/sda1", "label": "PHOTOS", "size": "31G", "fstype": "exfat", "hotplug": True, "rm": True, "mountpoints": ["/media/me/PHOTOS"]},
        {"path": "/dev/sda2", "label": None, "size": "1G", "fstype": "vfat", "hotplug": True, "rm": True, "mountpoints": [None]}]}]}


class Drives(unittest.TestCase):
    def test_only_drives_that_can_leave(self):
        self.assertEqual(read_drives(json.dumps(LIST)), [("PHOTOS", "/dev/sda1", "/media/me/PHOTOS"), ("1G drive", "/dev/sda2", None)])


if __name__ == "__main__":
    unittest.main()
