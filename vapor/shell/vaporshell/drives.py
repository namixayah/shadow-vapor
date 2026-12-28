"""Drives that can be plugged in and out, by way of the system's own commands. Call these from a thread."""

import json
import subprocess


def _run(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OSError(0, str(error)) from error
    if done.returncode:
        raise OSError(0, done.stderr.strip().rsplit(": ", 1)[-1] or f"{command[0]} failed")
    return done.stdout


def read_drives(text):
    """(name, device, folder or None) from lsblk's list."""
    out = []

    def look(device, can_leave):
        can_leave = can_leave or device.get("hotplug") or device.get("rm")
        if can_leave and device.get("fstype") and device["fstype"] != "swap":
            where = next((m for m in device.get("mountpoints") or [] if m), None)
            if not (where or "").startswith(("/boot", "/snap", "[")) and where != "/":
                out.append((device.get("label") or f"{device['size']} drive", device["path"], where))
        for part in device.get("children", []):
            look(part, can_leave)

    for device in json.loads(text)["blockdevices"]:
        look(device, False)
    return out


def drives():
    return read_drives(_run("lsblk", "-J", "-o", "PATH,LABEL,SIZE,FSTYPE,HOTPLUG,RM,MOUNTPOINTS"))


def mount(device):
    """Returns the folder it can be found in."""
    _run("udisksctl", "mount", "-b", device)
    return next(where for _, path, where in drives() if path == device)


def unmount(device):
    _run("udisksctl", "unmount", "-b", device)
