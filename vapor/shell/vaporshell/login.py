"""Checks passwords: PAM for the lock screen, greetd for the login screen."""

import ctypes
import ctypes.util
import json
import os
import socket
import struct

_PROMPT_HIDDEN, _PROMPT_SHOWN = 1, 2


class _Message(ctypes.Structure):
    _fields_ = [("style", ctypes.c_int), ("text", ctypes.c_char_p)]


class _Response(ctypes.Structure):
    _fields_ = [("text", ctypes.c_void_p), ("code", ctypes.c_int)]


_Talk = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(_Message)),
                         ctypes.POINTER(ctypes.POINTER(_Response)), ctypes.c_void_p)


class _Conversation(ctypes.Structure):
    _fields_ = [("talk", _Talk), ("data", ctypes.c_void_p)]


def check_password(user, password, service="vapor-lock"):
    """Whether this is the user's password. Slow, so call it away from the screen's thread."""
    pam = ctypes.CDLL(ctypes.util.find_library("pam") or "libpam.so.0")
    libc = ctypes.CDLL(None)
    libc.calloc.restype = libc.strdup.restype = ctypes.c_void_p
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.strdup.argtypes = [ctypes.c_char_p]
    secret = password.encode()

    def talk(count, messages, responses, _data):
        # PAM frees what it is given, so it has to come from the C library.
        memory = libc.calloc(count, ctypes.sizeof(_Response))
        answers = ctypes.cast(memory, ctypes.POINTER(_Response))
        for index in range(count):
            if messages[index].contents.style in (_PROMPT_HIDDEN, _PROMPT_SHOWN):
                answers[index].text = libc.strdup(secret)
        responses[0] = answers
        return 0

    conversation = _Conversation(_Talk(talk), None)
    handle = ctypes.c_void_p()
    pam.pam_authenticate.argtypes = pam.pam_acct_mgmt.argtypes = pam.pam_setcred.argtypes = [ctypes.c_void_p, ctypes.c_int]
    pam.pam_end.argtypes = [ctypes.c_void_p, ctypes.c_int]
    if pam.pam_start(service.encode(), user.encode(), ctypes.byref(conversation), ctypes.byref(handle)) != 0:
        return False
    result = pam.pam_authenticate(handle, 0)
    if result == 0:
        result = pam.pam_acct_mgmt(handle, 0)
    if result == 0:
        pam.pam_setcred(handle, 0x10)  # refreshes network sign-ins such as Kerberos
    pam.pam_end(handle, result)
    return result == 0


class Greetd:
    """The login service's side of the conversation. Also slow."""

    def __init__(self):
        self._peer = socket.socket(socket.AF_UNIX)
        self._peer.connect(os.environ["GREETD_SOCK"])

    def _ask(self, **message):
        data = json.dumps(message).encode()
        self._peer.sendall(struct.pack("=I", len(data)) + data)
        size = struct.unpack("=I", self._read(4))[0]
        return json.loads(self._read(size))

    def _read(self, size):
        data = b""
        while len(data) < size:
            part = self._peer.recv(size - len(data))
            if not part:
                raise ConnectionError("The login service stopped.")
            data += part
        return data

    def sign_in(self, user, password, command):
        """Starts the desktop, or returns what went wrong."""
        answer = self._ask(type="create_session", username=user)
        while answer["type"] == "auth_message":
            asks = answer["auth_message_type"] in ("secret", "visible")
            answer = self._ask(type="post_auth_message_response", response=password if asks else None)
        if answer["type"] == "success":
            answer = self._ask(type="start_session", cmd=command, env=[])
        if answer["type"] == "success":
            return None
        self._ask(type="cancel_session")
        if answer.get("error_type") == "auth_error":
            return "That password did not work."
        return answer.get("description", "The login service could not start the desktop.")
