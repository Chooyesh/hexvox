"""Configurable push-to-talk detection.

Polling keyboard.is_pressed(combo) is more robust than press/release hooks:
missed key-up events cannot leave the recorder stuck open.

hold_ms: the combo must be held this long before recording actually starts
(guards against accidental taps of e.g. left Alt).
"""
import logging
import threading
import time

import keyboard

log = logging.getLogger(__name__)


class PTT:
    def __init__(self, combo: str, on_press, on_release, hold_ms: int = 0):
        self.combo = combo
        self.on_press = on_press
        self.on_release = on_release
        self.hold_ms = max(0, int(hold_ms))
        self.paused = False          # True while settings captures a new combo
        self._active = False
        self._pending_since = None
        self._stop = threading.Event()
        self._thread = None

    def set_combo(self, combo: str):
        self.combo = combo

    def set_hold_ms(self, hold_ms: int):
        self.hold_ms = max(0, int(hold_ms))

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True, name="ptt")
        self._thread.start()

    def stop(self):
        self._stop.set()

    # ---- pure state machine, testable without real keys ----
    def _poll_once(self, down: bool, now: float):
        if down:
            if self._active:
                return
            if self._pending_since is None:
                self._pending_since = now
            elif now - self._pending_since >= self.hold_ms / 1000.0:
                self._active = True
                self._pending_since = None
                self.on_press()
        else:
            self._pending_since = None
            if self._active:
                self._active = False
                self.on_release()

    def _loop(self):
        while not self._stop.is_set():
            try:
                down = (not self.paused) and keyboard.is_pressed(self.combo)
            except ValueError:
                log.warning("invalid hotkey combo: %r", self.combo)
                down = False
            self._poll_once(down, time.monotonic())
            time.sleep(0.03)
