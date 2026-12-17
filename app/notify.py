"""Toast notifications via winotify, silent fallback if unavailable."""
import logging

from paths import APP_ID, APP_NAME

log = logging.getLogger(__name__)

_toast_icon = None


def set_toast_icon(path):
    global _toast_icon
    _toast_icon = str(path) if path else None


def notify(title: str, message: str, duration: str = "short", sound: bool = False):
    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id=APP_ID,
            title=f"{APP_NAME}: {title}",
            msg=message,
            duration=duration,
        )
        if _toast_icon:
            toast.icon = str(_toast_icon)
        if sound:
            toast.audio = audio.Default
        toast.show()
    except Exception as e:  # noqa: BLE001 - notifications must never crash the app
        log.warning("toast failed: %s", e)
