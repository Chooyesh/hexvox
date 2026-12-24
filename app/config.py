"""JSON-backed settings + autostart via HKCU Run key."""
import json
import sys
import winreg
from dataclasses import dataclass, asdict, field

from paths import CONFIG_FILE, APP_NAME, is_frozen

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

DEFAULTS = {
    "hotkey": "left alt",          # any keyboard-lib combo: "left alt", "ctrl+shift+space", "f9"...
    "hold_ms": 350,                # hold the combo this long before recording starts (0 = instant)
    "model": "gigaam-multilingual",
    "num_threads": 2,
    "punct_level": "balanced",      # off | eco | balanced | max
    "audio_device": None,           # sounddevice index; None = default mic
    "autostart": False,
    "beep": True,                   # short blip on record start/stop
    "restore_clipboard": True,      # put the old clipboard back after pasting
    "theme": "green",               # green | amber
}


@dataclass
class Config:
    data: dict = field(default_factory=lambda: dict(DEFAULTS))

    # ---- attribute access ----
    def __getattr__(self, name):
        if name != "data" and name in self.data:
            return self.data[name]
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name != "data" and name in DEFAULTS:
            self.data[name] = value
        else:
            super().__setattr__(name, value)

    def get(self, name, default=None):
        return self.data.get(name, default)

    def set(self, name, value):
        self.data[name] = value

    # ---- persistence ----
    @classmethod
    def load(cls) -> "Config":
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        merged = dict(DEFAULTS)
        merged.update({k: v for k, v in raw.items() if k in DEFAULTS})
        return cls(data=merged)

    def save(self):
        CONFIG_FILE.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )


# ---------------- autostart ----------------

def _launch_command() -> str:
    if is_frozen():
        return f'"{sys.executable}"'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else Path(sys.executable))
    main_py = Path(__file__).resolve().parent / "main.py"
    return f'"{exe}" "{main_py}"'


def set_autostart(enabled: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def get_autostart() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
        return True
    except OSError:
        return False
