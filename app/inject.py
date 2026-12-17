"""Clipboard (ctypes) + 'paste into focused field' via Ctrl+V simulation."""
import ctypes
import logging
import time

log = logging.getLogger(__name__)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

BOOL = ctypes.c_int
HANDLE = ctypes.c_void_p

OpenClipboard = user32.OpenClipboard
CloseClipboard = user32.CloseClipboard
EmptyClipboard = user32.EmptyClipboard
GetClipboardData = user32.GetClipboardData
SetClipboardData = user32.SetClipboardData
IsClipboardFormatAvailable = user32.IsClipboardFormatAvailable
GlobalAlloc = kernel32.GlobalAlloc
GlobalLock = kernel32.GlobalLock
GlobalUnlock = kernel32.GlobalUnlock
GlobalFree = kernel32.GlobalFree

user32.OpenClipboard.argtypes = [HANDLE]
user32.OpenClipboard.restype = BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = BOOL
user32.GetClipboardData.argtypes = [ctypes.c_uint]
user32.GetClipboardData.restype = HANDLE
user32.SetClipboardData.argtypes = [ctypes.c_uint, HANDLE]
user32.SetClipboardData.restype = HANDLE
user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
user32.IsClipboardFormatAvailable.restype = BOOL
kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = HANDLE
kernel32.GlobalLock.argtypes = [HANDLE]
kernel32.GlobalLock.restype = HANDLE
kernel32.GlobalUnlock.argtypes = [HANDLE]
kernel32.GlobalUnlock.restype = BOOL
kernel32.GlobalFree.argtypes = [HANDLE]
kernel32.GlobalFree.restype = HANDLE


def get_text() -> str | None:
    if not IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    for _ in range(5):
        if OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return None
    try:
        h = GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        CloseClipboard()


def set_text(text: str) -> bool:
    data = text.encode("utf-16-le") + b"\x00\x00"
    h = GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        return False
    p = GlobalLock(h)
    if not p:
        GlobalFree(h)
        return False
    try:
        ctypes.memmove(p, data, len(data))
    finally:
        GlobalUnlock(h)
    for _ in range(10):
        if OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        GlobalFree(h)
        return False
    try:
        EmptyClipboard()
        if not SetClipboardData(CF_UNICODETEXT, h):
            GlobalFree(h)
            return False
        return True  # ownership of h transferred to the clipboard
    finally:
        CloseClipboard()


def paste_text(text: str, restore_clipboard: bool = True) -> bool:
    """Copy `text`, simulate Ctrl+V into the focused control.

    Returns True if the sequence completed without an OS-level error.
    (There is no reliable way to confirm the target field accepted it,
    so the text is left in the clipboard as a fallback on error.)
    """
    import keyboard  # local import: hook lib should load after UI started

    old = get_text() if restore_clipboard else None
    if not set_text(text):
        return False
    time.sleep(0.03)
    try:
        keyboard.send("ctrl+v")
    except Exception:  # noqa: BLE001
        return False
    if restore_clipboard and old is not None:
        time.sleep(0.25)  # let the target app consume the clipboard
        set_text(old)
    return True
