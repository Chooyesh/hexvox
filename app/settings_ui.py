"""Settings window — monospace, dark, hex/pixel styling."""
import logging
import threading
import tkinter as tk
from tkinter import ttk

import keyboard

from asr import MODELS, is_downloaded, download_model
from audio import list_input_devices
from config import DEFAULTS
import punct

PUNCT_BY_LABEL = {v: k for k, v in punct.LEVEL_LABELS.items()}

BG, BG2 = "#0a0d0a", "#101510"
FG, DIM = "#c8e6c9", "#4a6b50"
ACC = "#00ff88"
ERR = "#ff5555"

MODS = {"ctrl", "shift", "alt", "windows", "left ctrl", "right ctrl",
        "left shift", "right shift", "left alt", "right alt", "cmd"}


def _norm(name: str) -> str:
    return {"enter": "return", "print screen": "prntscr"}.get(name, name)


class SettingsWindow:
    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("HexVox — настройки")
        self.win.configure(bg=BG)
        self.win.geometry("560x580")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        self.capture_active = False
        self._captured: list[str] = []
        self._build()
        self.place()
        self.win.protocol("WM_DELETE_WINDOW", self.win.withdraw)

    def place(self):
        """Dock the window next to the tray, whatever the taskbar edge is."""
        try:
            from winpos import near_tray_position

            self.win.update_idletasks()
            w = max(self.win.winfo_reqwidth(), 560)
            h = max(self.win.winfo_reqheight(), 580)
            x, y = near_tray_position(w, h)
            logging.getLogger(__name__).info("place(): %dx%d -> +%d+%d", w, h, x, y)
            self.win.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:  # noqa: BLE001
            import traceback

            logging.getLogger(__name__).exception("place() failed:\n%s",
                                                   traceback.format_exc())

    # ------------------------------------------------------------------
    def _label(self, parent, text, fg=DIM, font=(("Consolas"), 10)):
        tk.Label(parent, text=text, bg=parent["bg"], fg=fg, font=font,
                 anchor="w", justify="left").pack(fill="x", padx=14, pady=(8, 2))

    def _build(self):
        w = self.win
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("Hex.TProgressbar", background=ACC, troughcolor=BG2,
                        bordercolor=DIM, light=ACC, dark=ACC)
        style.configure("Hex.TCheckbutton", background=BG, foreground=FG,
                        font=("Consolas", 10))
        style.map("Hex.TCheckbutton", background=[("active", BG)])
        # custom styles need an explicit layout clone, else widget creation raises
        for custom, base in (("Hex.TProgressbar", "Horizontal.TProgressbar"),
                             ("Hex.TCheckbutton", "TCheckbutton")):
            try:
                style.layout(custom, style.layout(base))
            except tk.TclError:
                pass

        head = tk.Label(w, text="╔═ HEXVOX // CONFIG ═══════════════════════╗",
                        bg=BG, fg=ACC, font=("Consolas", 11, "bold"))
        head.pack(pady=(12, 0))

        # ---- hotkey ----
        f1 = tk.Frame(w, bg=BG); f1.pack(fill="x")
        self._label(f1, "ХОТКЕЙ (push-to-talk) — зажми для записи", ACC)
        row = tk.Frame(f1, bg=BG); row.pack(fill="x", padx=14)
        self.hotkey_var = tk.StringVar(value=self.app.cfg.hotkey)
        self.hotkey_lbl = tk.Label(row, textvariable=self.hotkey_var, bg=BG2, fg=FG,
                                   font=("Consolas", 12, "bold"), padx=10, pady=4,
                                   relief="flat", highlightthickness=1,
                                   highlightbackground=DIM)
        self.hotkey_lbl.pack(side="left")
        self.cap_btn = tk.Button(row, text=" [ ЗАХВАТИТЬ ]", command=self.toggle_capture,
                                 bg=BG2, fg=ACC, font=("Consolas", 10), relief="flat",
                                 activebackground=DIM, activeforeground=FG)
        self.cap_btn.pack(side="left", padx=8)
        tk.Label(row, text="старт через, мс:", bg=BG, fg=DIM,
                 font=("Consolas", 10)).pack(side="left", padx=(14, 4))
        self.hold_var = tk.StringVar(value=str(self.app.cfg.hold_ms))
        hold_entry = tk.Entry(row, textvariable=self.hold_var, width=6, bg=BG2, fg=FG,
                              insertbackground=ACC, relief="flat", font=("Consolas", 12),
                              justify="center")
        hold_entry.pack(side="left")
        hold_entry.bind("<FocusOut>", lambda e: self._autosave())
        hold_entry.bind("<Return>", lambda e: self._autosave())
        tk.Label(row, text="(0 = сразу)", bg=BG, fg=DIM,
                 font=("Consolas", 9)).pack(side="left", padx=4)
        tk.Label(f1, text="примеры: left alt · ctrl+shift+space · f9 — удерживай комбо "
                          "дольше «старта через», иначе запись не начнётся",
                 bg=BG, fg=DIM, font=("Consolas", 9)).pack(fill="x", padx=14)

        # ---- model ----
        f2 = tk.Frame(w, bg=BG); f2.pack(fill="x")
        self._label(f2, "МОДЕЛЬ РАСПОЗНАВАНИЯ (локально, CPU)", ACC)
        row2 = tk.Frame(f2, bg=BG); row2.pack(fill="x", padx=14)
        ids = list(MODELS.keys())
        self.model_var = tk.StringVar(value=self.app.cfg.model)
        combo = ttk.Combobox(row2, textvariable=self.model_var, state="readonly",
                             values=ids, width=24, font=("Consolas", 10))
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>",
                   lambda e: (self._model_status(), self._autosave()))
        tk.Button(row2, text=" СКАЧАТЬ МОДЕЛЬ ", command=self.download,
                  bg=BG2, fg=ACC, font=("Consolas", 10), relief="flat",
                  activebackground=DIM, activeforeground=FG).pack(side="left", padx=8)
        self.model_info = tk.Label(f2, text="", bg=BG, fg=DIM, font=("Consolas", 9),
                                   wraplength=520, justify="left")
        self.model_info.pack(fill="x", padx=14)
        self.pbar = ttk.Progressbar(f2, style="Hex.TProgressbar", length=200, mode="determinate")
        self.pbar.pack(padx=14, pady=4, anchor="w")
        self._model_status()

        # ---- audio device ----
        f3 = tk.Frame(w, bg=BG); f3.pack(fill="x")
        self._label(f3, "МИКРОФОН", ACC)
        row3 = tk.Frame(f3, bg=BG); row3.pack(fill="x", padx=14)
        self.dev_var = tk.StringVar()
        devices = ["(по умолчанию)"] + [d[1] for d in list_input_devices()]
        cur = self.app.cfg.audio_device
        self.dev_combo = ttk.Combobox(row3, textvariable=self.dev_var,
                                      state="readonly", values=devices,
                                      width=48, font=("Consolas", 9))
        if cur is not None and 0 < cur + 1 < len(devices):
            self.dev_combo.current(cur + 1)
        else:
            self.dev_combo.current(0)
        self.dev_combo.pack(fill="x")
        self.dev_combo.bind("<<ComboboxSelected>>", lambda e: self._autosave())

        # ---- punctuation ----
        fp = tk.Frame(w, bg=BG); fp.pack(fill="x")
        self._label(fp, "ПУНКТУАЦИЯ (уровень)", ACC)
        rowp = tk.Frame(fp, bg=BG); rowp.pack(fill="x", padx=14)
        self.punct_var = tk.StringVar(
            value=punct.LEVEL_LABELS.get(self.app.cfg.punct_level, "Баланс"))
        self.punct_combo = ttk.Combobox(rowp, textvariable=self.punct_var, state="readonly",
                                        values=list(punct.LEVEL_LABELS.values()), width=12,
                                        font=("Consolas", 10))
        self.punct_combo.pack(side="left")
        self.punct_combo.bind("<<ComboboxSelected>>",
                              lambda e: (self._punct_status(), self._autosave()))
        tk.Button(rowp, text=" СКАЧАТЬ МОДЕЛЬ ", command=self.download_punct, bg=BG2, fg=ACC,
                  font=("Consolas", 10), relief="flat",
                  activebackground=DIM, activeforeground=FG).pack(side="left", padx=8)
        self.punct_info = tk.Label(fp, text="", bg=BG, fg=DIM, font=("Consolas", 9),
                                   wraplength=520, justify="left")
        self.punct_info.pack(fill="x", padx=14)
        self._punct_status()

        # ---- options ----
        f4 = tk.Frame(w, bg=BG); f4.pack(fill="x")
        self._label(f4, "ОБЩЕЕ", ACC)
        self.auto_var = tk.BooleanVar(value=self.app.cfg.autostart)
        self.beep_var = tk.BooleanVar(value=self.app.cfg.beep)
        self.clip_var = tk.BooleanVar(value=self.app.cfg.restore_clipboard)
        for var, text in (
            (self.auto_var, "автозапуск при старте Windows"),
            (self.beep_var, "звук-бип при старте/stop записи"),
            (self.clip_var, "восстанавливать буфер после вставки"),
        ):
            ttk.Checkbutton(f4, text=text, variable=var, style="Hex.TCheckbutton").pack(
                anchor="w", padx=14)
        for var in (self.auto_var, self.beep_var, self.clip_var):
            var.trace_add("write", self._autosave)

        # ---- save ----
        bar = tk.Frame(w, bg=BG); bar.pack(fill="x", pady=12)
        tk.Button(bar, text=" ══ СОХРАНИТЬ ══ ", command=self.save, bg=ACC, fg="#04160b",
                  font=("Consolas", 11, "bold"), relief="flat",
                  activebackground=FG).pack(side="right", padx=14)
        self.msg = tk.Label(bar, text="", bg=BG, fg=ACC, font=("Consolas", 10))
        self.msg.pack(side="left", padx=14)

    # ------------------------------------------------------------------
    def _model_status(self, *_):
        mid = self.model_var.get()
        info = MODELS[mid]
        ok = is_downloaded(mid)
        self.model_info.config(
            text=f"{info['label']}\nфайлы: {info['size']}  ·  RAM: {info['ram']}"
                 f"  ·  {'✓ скачана' if ok else '✗ не скачана — нажми СКАЧАТЬ'}",
            fg=ACC if ok else ERR,
        )

    def download(self):
        mid = self.model_var.get()
        if is_downloaded(mid):
            self.msg.config(text="модель уже на диске", fg=ACC)
            return
        self.msg.config(text="скачиваю...", fg=FG)
        self.pbar.config(maximum=100, value=0)

        def work():
            done = {"n": 0}
            total_files = len(MODELS[mid]["files"])

            def prog(s):
                if s.endswith(".onnx") or s.startswith("downloading"):
                    self.pbar.after(0, lambda: self.pbar.config(mode="indeterminate"))
                    self.pbar.after(0, lambda: self.pbar.start(12))
                elif s in MODELS[mid]["files"]:
                    pass  # per-chunk callback: keep it simple

            try:
                download_model(mid, progress=prog)
                self.pbar.after(0, lambda: (self.pbar.stop(),
                                           self.pbar.config(mode="determinate", value=100)))
                self.pbar.after(0, lambda: self.msg.config(text="✓ готово — жми СОХРАНИТЬ", fg=ACC))
                self.pbar.after(0, self._model_status)
                self.app.events.put(("model_ready", mid))
            except Exception as e:  # noqa: BLE001
                self.pbar.after(0, lambda: (self.pbar.stop(),
                                           self.msg.config(text=f"✗ {e}", fg=ERR)))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------
    def _punct_status(self, *_):
        key = PUNCT_BY_LABEL.get(self.punct_var.get(), "balanced")
        if key in ("off", "eco"):
            self.punct_info.config(text="модель не требуется · 0 MB · мгновенно", fg=DIM)
            return
        which = punct.LEVELS[key][0]
        info = punct.PUNCT_MODELS[which]
        ok = punct.Punctuator.is_downloaded(which)
        self.punct_info.config(
            text=f"{info['dir']}  ·  {info['size']}  ·  "
                 f"{'✓ скачана' if ok else '✗ не скачана — СКАЧАТЬ или из установщика'}",
            fg=ACC if ok else ERR)

    def download_punct(self):
        key = PUNCT_BY_LABEL.get(self.punct_var.get(), "balanced")
        if key in ("off", "eco"):
            self.msg.config(text="модель не нужна", fg=ACC)
            return
        which = punct.LEVELS[key][0]
        if punct.Punctuator.is_downloaded(which):
            self.msg.config(text="модель уже на диске", fg=ACC)
            return
        self.msg.config(text=f"скачиваю {which}…", fg=FG)

        def work():
            try:
                punct.Punctuator.download(
                    which, progress=lambda f: self.msg.after(
                        0, lambda: self.msg.config(text=f"…{f.split('/')[-1]}", fg=FG)))
                self.msg.after(0, lambda: self.msg.config(text="✓ готово", fg=ACC))
                self.msg.after(0, self._punct_status)
                self.app.root.after(0, lambda: self.app.warm_punct(which))
            except Exception as e:  # noqa: BLE001
                self.msg.after(0, lambda: self.msg.config(text=f"✗ {e}", fg=ERR))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------
    def toggle_capture(self):
        if self.capture_active:
            return
        self.capture_active = True
        self._captured = []
        self.app.ptt.paused = True
        self.hotkey_lbl.config(text="... нажми комбинацию ...", fg=DIM)
        self._hook_id = keyboard.hook(self._on_key)

    def _on_key(self, ev):
        if not self.capture_active or ev.event_type != "down":
            if self.capture_active and ev.event_type == "up" and self._captured:
                combo = "+".join(dict.fromkeys(self._captured))
                self.capture_active = False
                keyboard.unhook(self._hook_id)
                self.app.ptt.paused = False

                def _apply():
                    self.hotkey_lbl.config(text=combo, fg=ACC)
                    self.hotkey_var.set(combo)
                    self._autosave()

                self.hotkey_lbl.after(0, _apply)
            return
        name = _norm(ev.name)
        if name == "esc":
            self.capture_active = False
            keyboard.unhook(self._hook_id)
            self.app.ptt.paused = False
            self.hotkey_lbl.after(0, lambda: self.hotkey_lbl.config(
                text=self.hotkey_var.get(), fg=FG))
            return
        if name not in self._captured:
            self._captured.append(name)

    # ------------------------------------------------------------------
    def _collect(self):
        cfg = self.app.cfg
        hk = self.hotkey_var.get().strip().lower()
        if hk:
            cfg.hotkey = hk
        try:
            cfg.hold_ms = max(0, min(5000, int(self.hold_var.get() or 0)))
        except ValueError:
            pass
        dev = self.dev_combo.current()
        if dev >= 0:
            devs = list_input_devices()
            cfg.audio_device = None if dev == 0 else (
                devs[dev - 1][0] if dev - 1 < len(devs) else None)
        cfg.autostart = self.auto_var.get()
        cfg.beep = self.beep_var.get()
        cfg.restore_clipboard = self.clip_var.get()
        cfg.model = self.model_var.get()
        cfg.punct_level = PUNCT_BY_LABEL.get(self.punct_var.get(), "balanced")

    def _autosave(self, *_):
        """Any control change is persisted and applied immediately."""
        try:
            self._collect()
            self.app.cfg.save()
            self.app.apply_config()
            self.msg.config(text="✓ сохранено", fg=ACC)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("autosave failed")

    def save(self):
        self._autosave()
        self.msg.config(text="✓ сохранено", fg=ACC)
