"""Talks to the Vapor compositor over its control socket."""

import json
import os
import socket

from gi.repository import GLib


def ask(command):
    """Sends one command. Returns the answer, or None when the compositor is not there."""
    path = os.environ.get("VAPOR_SOCKET")
    if not path:
        return None
    try:
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(1)
            peer.connect(path)
            peer.sendall(f"{command}\n".encode())
            data = b""
            while not data.endswith(b"\n"):
                part = peer.recv(65536)
                if not part:
                    return None
                data += part
            return json.loads(data)
    except (OSError, ValueError):
        return None


class Watcher:
    """Calls on_state(state) at every change and on_event(name) for events."""

    def __init__(self, on_state, on_event):
        self.state = {"mode": "mouse", "console": False, "overview": False, "touch": True,
                      "locked": False, "windows": []}
        self._on_state, self._on_event = on_state, on_event
        self._data = b""
        self._peer = socket.socket(socket.AF_UNIX)
        self._peer.connect(os.environ["VAPOR_SOCKET"])
        self._peer.sendall(b"subscribe\n")
        self._peer.setblocking(False)
        GLib.io_add_watch(self._peer.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP,
                          self._read)

    def _read(self, _source, _condition):
        try:
            part = self._peer.recv(65536)
        except BlockingIOError:
            return True
        if not part:
            return False
        self._data += part
        *lines, self._data = self._data.split(b"\n")
        for line in lines:
            message = json.loads(line)
            if "event" in message:
                self._on_event(message["event"])
            else:
                self.state = message
                self._on_state(message)
        return True
