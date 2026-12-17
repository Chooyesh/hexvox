"""HexVox — local push-to-talk dictation (GigaAM / sherpa-onnx).

Tray app, no persistent window. Hold the hotkey -> speak -> release ->
text is pasted into the focused field, or kept in the clipboard + toast.
"""
import logging
import queue
import sys
import threading
import time
import tkinter as tk
import winsound
from pathlib import Path

import paths
from paths import LOG_FILE, ensure_single_instance


def _trace(msg: str):
    """Startup breadcrumbs (logging may not be initialized yet)."""
    try:
        with open(paths.DATA_DIR / "startup.log", "a", encoding="utf-8") as f:
            import datetime
            f.write(f"{datetime.datetime.now():%H:%M:%S} {msg}\n")
    except OSError:
        pass


_trace("module import begin")
from config import Config, set_autostart, get_autostart
from audio import Recorder
from overlay import Overlay
import asr
import inject
import notify
from hotkey import PTT

if not ensure_single_instance():
    _trace("another instance already running -> exit"
           + (" (--settings signaled)" if "--settings" in sys.argv else ""))
    if "--settings" in sys.argv:
        import ctypes as _ct

        _k = _ct.windll.kernel32
        _h = _k.OpenEventW(0x0002, False, "HexVoxOpenSettingsEvt")
        if _h:
            _k.SetEvent(_h)
            _k.CloseHandle(_h)
    sys.exit(0)

logging.basicConfig(
    level=logging.INFO,
    filename=str(LOG_FILE),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    encoding="utf-8",
)
log = logging.getLogger("hexvox")

MAX_CHUNK = 20.0  # seconds per decode pass for long holds


class HexVox:
    def __init__(self):
        self.cfg = Config.load()
        self.root = tk.Tk()
        self.root.withdraw()
        self.events: queue.Queue = queue.Queue()
        self.jobs: queue.Queue = queue.Queue()
        self.result: queue.Queue = queue.Queue()

        self.icons = None  # built in setup_assets
        self.overlay = None
        self.recorder = None
        self.engine = asr.Engine(self.cfg.model, self.cfg.num_threads)
        self.ptt = None
        self.settings_win = None
        self.tray = None

    # ---------------- bootstrap ----------------
    def start(self):
        _trace("start(): assets")
        from assets import build_icons
        self.icons = build_icons(self.cfg.theme)
        notify.set_toast_icon(self.icons["toast"])

        self.overlay = Overlay(self.root, self.cfg.theme)
        self.recorder = Recorder(self.cfg.audio_device)
        self.ptt = PTT(
            self.cfg.hotkey,
            on_press=lambda: self.events.put("down"),
            on_release=lambda: self.events.put("up"),
            hold_ms=self.cfg.hold_ms,
        )
        self.ptt.start()

        threading.Thread(target=self._worker, daemon=True, name="asr-worker").start()
        self._start_tray()

        # second launch with --settings asks THIS instance to open settings
        import ctypes as _ct

        self._settings_evt = _ct.windll.kernel32.CreateEventW(
            None, False, False, "HexVoxOpenSettingsEvt")
        threading.Thread(target=self._settings_waiter, daemon=True,
                         name="settings-evt").start()

        # preload the recognizer if the model is already on disk
        if asr.is_downloaded(self.cfg.model):
            threading.Thread(target=self._load_model, args=(self.cfg.model,),
                             daemon=True).start()
        else:
            notify.notify("Нужна модель",
                          f"Модель «{self.cfg.model}» не скачана. "
                          "Открой настройки → СКАЧАТЬ МОДЕЛЬ.")

        self.root.after(50, self._pump)
        self.root.after(120, self._refresh_levels)
        log.info("HexVox started, hotkey=%r", self.cfg.hotkey)
        _trace("entering mainloop")
        self.root.mainloop()

    # ---------------- tray ----------------
    def _start_tray(self):
        import pystray
        from PIL import Image

        def _menu():
            return pystray.Menu(
                pystray.MenuItem("Настройки", lambda: self.root.after(0, self.open_settings),
                                 default=True),
                pystray.MenuItem(
                    "Автозапуск",
                    lambda item: self._toggle_autostart(item),
                    checked=lambda item: get_autostart()),
                pystray.MenuItem(
                    "Звук при записи",
                    lambda item: self._toggle_beep(item),
                    checked=lambda item: bool(self.cfg.beep)),
                pystray.MenuItem(
                    f"Хоткей: {self.cfg.hotkey}", lambda: self.root.after(0, self.open_settings)),
                pystray.MenuItem("Выход", self.quit),
            )

        img = Image.open(self.icons["png64"])
        self.tray = pystray.Icon("hexvox", img, "HexVox — локальная диктовка", _menu())
        threading.Thread(target=self.tray.run, daemon=True, name="tray").start()

    def _toggle_autostart(self, item):
        enable = not get_autostart()
        set_autostart(enable)
        self.cfg.autostart = enable
        self.cfg.save()
        if item.icon:
            item.icon.update_menu()

    def _toggle_beep(self, item):
        self.cfg.beep = not self.cfg.beep
        self.cfg.save()
        if item.icon:
            item.icon.update_menu()

    def _settings_waiter(self):
        import ctypes as _ct

        while True:
            if _ct.windll.kernel32.WaitForSingleObject(self._settings_evt, 0xFFFFFFFF) == 0:
                self.root.after(0, self.open_settings)

    def quit(self, *_):
        try:
            self.tray.stop()
        except Exception:  # noqa: BLE001
            pass
        self.root.after(0, self.root.destroy)

    # ---------------- PTT flow (runs on tk thread) ----------------
    def _pump(self):
        try:
            while True:
                ev = self.events.get_nowait()
                if ev == "down":
                    self._on_press()
                elif ev == "up":
                    self._retry_until = 0.0
                    self._on_release()
                elif isinstance(ev, tuple) and ev[0] == "model_ready":
                    threading.Thread(target=self._load_model, args=(ev[1],),
                                     daemon=True).start()
        except queue.Empty:
            pass
        # user kept holding the key while the model finished loading
        if (getattr(self, "_retry_until", 0.0) > time.time()
                and not self.recorder.recording and self.engine.loaded):
            import keyboard
            if keyboard.is_pressed(self.cfg.hotkey):
                self._on_press()
        self._drain_results()
        self.root.after(30, self._pump)

    def _refresh_levels(self):
        if self.recorder and self.recorder.recording:
            self.overlay.set_levels(self.recorder.levels)
        self.root.after(45, self._refresh_levels)

    def _on_press(self):
        log.info("PTT: hold threshold passed -> start recording")
        if not self.engine.loaded:
            if asr.is_downloaded(self.cfg.model):
                self.overlay.show_proc("LOADING MODEL")
                threading.Thread(target=self._load_model, args=(self.cfg.model,),
                                 daemon=True).start()
                self._retry_until = time.time() + 12.0
            else:
                self.overlay.show_result(False, "МОДЕЛЬ НЕ СКАЧАНА — ОТКРОЙ НАСТРОЙКИ")
                notify.notify("Нет модели",
                              "Скачай модель в настройках (по одному разу).")
            return
        if self.recorder.start():
            self.overlay.show_rec()
            self._beep(1150, 70)
        else:
            self.overlay.show_result(False, "НЕТ ДОСТУПА К МИКРОФОНУ")
            notify.notify("Микрофон", "Не удалось открыть микрофон. Проверь устройство "
                                      "в настройках и права Windows.")

    def _on_release(self):
        if not self.recorder.recording:
            log.info("PTT: release ignored (recorder was not running)")
            return
        samples = self.recorder.stop()
        self._beep(760, 90)
        if samples is None or len(samples) < int(0.15 * 16000):
            n = 0 if samples is None else len(samples)
            log.info("PTT: recording too short / silent (%d samples)", n)
            self.overlay.show_result(False, "СЛИШКОМ КОРОТКО / ТИШИНА")
            return
        log.info("PTT: recording done, %.2fs -> decode", len(samples) / 16000.0)
        self.overlay.show_proc("DECODING")
        self.jobs.put(samples)

    # ---------------- decode worker ----------------
    def _worker(self):
        while True:
            samples = self.jobs.get()
            t0 = time.time()
            try:
                n = max(1, int(len(samples) / (MAX_CHUNK * 16000)))
                parts = []
                for i in range(n):
                    seg = samples[int(i * len(samples) / n):int((i + 1) * len(samples) / n)]
                    parts.append(self.engine.decode(seg))
                text = " ".join(p for p in parts if p).strip()
                log.info("decode %.2fs: %r", time.time() - t0, text[:120])
                self.result.put(("ok", text))
            except Exception as e:  # noqa: BLE001
                log.exception("decode failed")
                self.result.put(("error", str(e)))

    # results are consumed by a dedicated pump on the tk thread
    def _drain_results(self):
        try:
            status, payload = self.result.get_nowait()
        except queue.Empty:
            return
        if status == "error":
            self.overlay.show_result(False, "ОШИБКА РАСПОЗНАВАНИЯ")
            notify.notify("Ошибка", f"Распознавание не удалось: {payload}")
            return
        text = payload
        if not text:
            self.overlay.show_result(False, "НЕ РАСПОЗНАНО")
            notify.notify("Пусто", "Распознать не удалось — попробуй ещё раз.")
            return
        ok = inject.paste_text(text, restore_clipboard=self.cfg.restore_clipboard)
        log.info("paste result ok=%s", ok)
        if ok:
            self.overlay.show_result(True, "ВСТАВЛЕНО")
        else:
            inject.set_text(text)
            self.overlay.show_result(False, "ВСТАВКА НЕ УДАЛАСЬ → БУФЕР")
            notify.notify("Скопировано в буфер",
                          f"Вставка не удалась, текст в буфере обмена:\n{text}")

    # ---------------- misc ----------------
    def _load_model(self, mid):
        try:
            self.engine.load(mid)
            self.root.after(0, lambda: self.overlay.show_result(True, f"МОДЕЛЬ {mid} ГОТОВА"))
        except Exception as e:  # noqa: BLE001
            log.exception("model load failed")
            self.root.after(0, lambda: self.overlay.show_result(False, "ЗАГРУЗКА МОДЕЛИ: ОШИБКА"))
            notify.notify("Ошибка модели", str(e))

    def _beep(self, freq, ms):
        if self.cfg.beep:
            threading.Thread(target=winsound.Beep, args=(freq, ms), daemon=True).start()

    def open_settings(self):
        from settings_ui import SettingsWindow
        if self.settings_win is not None and self.settings_win.win.winfo_exists():
            self.settings_win.win.deiconify()
            self.settings_win.place()
            self.settings_win.win.lift()
            return
        self.settings_win = SettingsWindow(self)
        # PTT loop must stop feeding events while settings steal focus
        self.settings_win.win.bind("<Destroy>", lambda e: None)

    def apply_config(self):
        self.ptt.set_combo(self.cfg.hotkey)
        self.ptt.set_hold_ms(self.cfg.hold_ms)
        self.recorder.device = self.cfg.audio_device
        self.overlay.set_theme(self.cfg.theme)
        if self.cfg.autostart != get_autostart():
            set_autostart(self.cfg.autostart)
        if self.tray:
            self.tray.update_menu()
        if self.engine.model_id != self.cfg.model or not self.engine.loaded:
            if asr.is_downloaded(self.cfg.model):
                threading.Thread(target=self._load_model, args=(self.cfg.model,),
                                 daemon=True).start()


def main():
    import traceback as _tb

    def _hook(t, v, b):
        _trace("UNCAUGHT: " + str(t.__name__) + ": " + str(v) + "\n" + "".join(_tb.format_tb(b)))

    sys.excepthook = _hook
    _trace("main() begin")
    app = HexVox()
    if "--settings" in sys.argv:
        app.root.after(600, app.open_settings)
    app.start()


if __name__ == "__main__":
    main()
