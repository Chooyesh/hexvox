"""Bottom-center hex overlay: monochrome 16-bit VU meter with pulsing frame.

Shown above all windows while the PTT combo is held.
"""
import math
import time
import tkinter as tk

from audio import N_BINS, SAMPLE_RATE, BLOCK

THEMES = {
    "green": {
        "bg": "#070a07",
        "dim": "#0e2a18",
        "accent": "#00ff88",
        "text": "#9fe8b8",
        "off": "#123020",
    },
    "amber": {
        "bg": "#0a0704",
        "dim": "#2a1d0e",
        "accent": "#ffb000",
        "text": "#e8c89f",
        "off": "#302012",
    },
}

FONTS = ("Cascadia Mono", "Consolas", "Courier New")
W, H = 420, 86
COLS, ROWS = N_BINS, 5


def _mix(c1, c2, t):
    a = int(c1, 16); b = int(c2, 16)
    out = []
    for i in range(3):
        v = round(((a >> (i * 8)) & 0xFF) + (((b >> (i * 8)) & 0xFF) - ((a >> (i * 8)) & 0xFF)) * t)
        out.append(f"{v:02x}")
    return "#" + "".join(reversed(out))


class Overlay:
    def __init__(self, root: tk.Tk, theme: str = "green"):
        self.root = root
        self.set_theme(theme)
        self.state = "idle"      # idle | rec | proc | ok | err
        self.levels = [0.0] * COLS
        self.status_text = ""
        self.t_start = 0.0
        self._hide_at = 0.0
        self._tick = 0
        self._spin_i = 0
        self.SPINNER = "⣾⣽⣻⢿⡿⣟⣯⣷"

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-transparentcolor", "#010201")
        self.canvas = tk.Canvas(self.win, width=W, height=H, bg="#010201",
                                highlightthickness=0)
        self.canvas.pack()
        self._animate()

    # ---------- theme ----------
    def set_theme(self, name: str):
        self.theme = THEMES.get(name, THEMES["green"])

    # ---------- control ----------
    def show_rec(self):
        self.state = "rec"
        self.t_start = time.time()
        self.levels = [0.0] * COLS
        self._show()

    def show_proc(self, note="DECODING"):
        self.state = "proc"
        self.status_text = note
        self.levels = [0.0] * COLS
        self._show()

    def show_result(self, ok: bool, text: str):
        self.state = "ok" if ok else "err"
        self.status_text = text
        self._show()
        self._hide_at = time.time() + 1.4

    def hide(self):
        self.state = "idle"
        if self.win.winfo_viewable():
            self.win.withdraw()

    def set_levels(self, levels):
        self.levels = list(levels)

    def _show(self):
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"{W}x{H}+{(sw - W) // 2}+{sh - H - 120}")
        self.win.deiconify()
        self.win.attributes("-topmost", True)  # stay above all windows

    # ---------- draw loop ----------
    def _animate(self):
        self._tick += 1
        c = self.canvas
        c.delete("all")
        th = self.theme
        pulse = 0.5 + 0.5 * math.sin(time.time() * 4.0)
        border = _mix(th["dim"].replace("#", ""), th["accent"].replace("#", ""), pulse)

        # pixel body + double border (16-bit panel)
        c.create_rectangle(2, 2, W - 3, H - 3, fill=th["bg"], outline=border, width=2)
        c.create_rectangle(6, 6, W - 7, H - 7, outline=th["dim"])

        font_big = (FONTS[0], 13, "bold")
        font_sm = (FONTS[1], 10)

        if self.state == "rec":
            el = int(time.time() - self.t_start)
            blink = "◉" if (self._tick % 24) < 16 else "○"
            c.create_text(18, 20, anchor="w", fill=th["accent"], font=font_big,
                          text=f"{blink} REC {el // 60:02d}:{el % 60:02d}")
            self._draw_meter(c, live=True)
        elif self.state == "proc":
            self._spin_i = (self._spin_i + 1) % 8
            dim = int(pulse * 255)
            c.create_text(18, 20, anchor="w", fill=th["accent"], font=font_big,
                          text=f"{self.SPINNER[self._spin_i]} {self.status_text}")
            self._draw_meter(c, live=False)
        elif self.state in ("ok", "err"):
            col = th["accent"] if self.state == "ok" else "#ff5555"
            glyph = "✓" if self.state == "ok" else "✗"
            txt = self.status_text if len(self.status_text) <= 46 else self.status_text[:44] + ".."
            c.create_text(18, 20, anchor="w", fill=col, font=font_big,
                          text=f"{glyph} {txt}")
        else:
            if self.win.winfo_viewable():
                self.hide()

        if self._hide_at and time.time() > self._hide_at:
            self._hide_at = 0.0
            self.hide()

        self.root.after(40, self._animate)

    def _draw_meter(self, c, live: bool):
        th = self.theme
        x0, y0 = 18, 40
        cell_w, cell_h, gap = 14, 7, 1
        for i in range(COLS):
            v = self.levels[i] if live else (0.35 + 0.35 * math.sin(time.time() * 6 - i * 0.5))
            filled = round(v * ROWS)
            for r in range(ROWS):
                y = y0 + (ROWS - 1 - r) * (cell_h + gap)
                x = x0 + i * (cell_w + gap)
                col = th["accent"] if r < filled else th["off"]
                c.create_rectangle(x, y, x + cell_w, y + cell_h, fill=col, outline="")
        # scale caption, linux-y
        c.create_text(W - 16, H - 12, anchor="e", fill=th["dim"], font=(FONTS[1], 8),
                      text=f"~{SAMPLE_RATE // 1000}kHz/mono")
