"""Common paths and single-instance mutex."""
import ctypes
import ctypes.wintypes
import os
import sys
from pathlib import Path

APP_NAME = "HexVox"
APP_ID = "hexvox-local-dictation"


def _desktop_dir() -> Path:
    """Real Desktop folder (respects OneDrive redirection); fallback ~/Desktop."""
    try:
        CSIDL_DESKTOPDIRECTORY = 0x10  # current user's filesystem Desktop (not the Public one)
        buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_DESKTOPDIRECTORY, None, 0, buf) == 0:
            if buf.value:
                return Path(buf.value)
    except Exception:  # noqa: BLE001
        pass
    return Path.home() / "Desktop"


DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "hexvox"
MODELS_DIR = DATA_DIR / "models"
ASSETS_DIR = DATA_DIR / "assets"
CONFIG_FILE = DATA_DIR / "config.json"
LOG_FILE = DATA_DIR / "hexvox.log"
DESKTOP_LOG = _desktop_dir() / "hexvox.log"

for d in (DATA_DIR, MODELS_DIR, ASSETS_DIR):
    d.mkdir(parents=True, exist_ok=True)


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def app_dir() -> Path:
    """Directory of the executable (frozen) or project root (dev)."""
    if is_frozen():
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


_mutex_handle = None


def ensure_single_instance() -> bool:
    """Windows named-mutex guard. Returns False if another instance runs."""
    global _mutex_handle
    kernel32 = ctypes.windll.kernel32
    _mutex_handle = kernel32.CreateMutexW(None, False, f"{APP_NAME}_mutex")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return False
    return True
