"""Checks the password for the lock screen, through PAM."""

import ctypes
import ctypes.util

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
