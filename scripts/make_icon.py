"""Render resources/icon.ico (installer + exe icon, same pixel art as tray)."""
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
RES = Path(__file__).resolve().parent.parent / "resources"
RES.mkdir(exist_ok=True)

sys.path.insert(0, str(APP))
from PIL import Image, ImageDraw  # noqa: E402
import assets  # noqa: E402

accent = assets._base_palette("green")
scale = 8
img = Image.new("RGBA", (16 * scale, 16 * scale), assets._BG)
d = ImageDraw.Draw(img)
for y, row in enumerate(assets._MICRO):
    for x, ch in enumerate(row):
        if ch == "X":
            d.rectangle([x * scale, y * scale, (x + 1) * scale - 1, (y + 1) * scale - 1],
                        fill=accent)
frame = tuple(min(c + 60, 255) for c in accent[:3]) + (255,)
d.rectangle([0, 0, 16 * scale - 1, 16 * scale - 1], outline=frame, width=scale // 2)
img.save(RES / "icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128)])
img.resize((256, 256), Image.NEAREST).save(RES / "icon.png")
print("wrote", RES / "icon.ico")
