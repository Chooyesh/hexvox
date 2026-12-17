"""Place windows next to the tray / notification area, whatever the taskbar edge."""
import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32

ABM_GETTASKBARPOS = 5
ABE_LEFT, ABE_TOP, ABE_RIGHT, ABE_BOTTOM = 0, 1, 2, 3
MONITOR_DEFAULTTONEAREST = 2


class APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def taskbar():
    """(rect, edge) of the taskbar, or (None, None)."""
    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(abd)
    if shell32.SHAppBarMessage(ABM_GETTASKBARPOS, ctypes.byref(abd)):
        return abd.rc, abd.uEdge
    return None, None


def near_tray_position(w: int, h: int, margin: int = 10):
    """Top-left (x, y) for a w×h window hugging the notification area."""
    rc, edge = taskbar()
    if rc is None:
        wa = wintypes.RECT()
        user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)  # SPI_GETWORKAREA
        work = wa
    else:
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        mon = user32.MonitorFromRect(ctypes.byref(rc), MONITOR_DEFAULTTONEAREST)
        user32.GetMonitorInfoW(mon, ctypes.byref(mi))
        work = mi.rcWork

    if edge == ABE_TOP:
        return work.right - w - margin - 8, work.top + margin + 40
    if edge == ABE_LEFT:
        return work.left + margin + 8, work.bottom - h - margin - 40
    if edge == ABE_RIGHT:
        return work.right - w - margin - 8, work.bottom - h - margin - 40
    # bottom (default): tray sits at the right end of the bar
    return work.right - w - margin - 8, work.bottom - h - margin - 40
