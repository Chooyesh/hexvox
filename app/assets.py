"""Generate monochrome 16-bit style icons with PIL (no binary assets to ship)."""
from pathlib import Path

from PIL import Image, ImageDraw

from paths import ASSETS_DIR

# 16x16 pixel map, X = accent pixels, . = transparent
_MICRO = [
    "................",
    "......XXXX......",
    ".....XXXXXX.....",
    ".....XXXXXX.....",
    ".....XXXXXX.....",
    ".....XXXXXX.....",
    "......XXXX......",
    "................",
    "....X......X....",
    "...XX......XX...",
    "...XX......XX...",
    "..XXX......XXX..",
    "..XXXXXXXXXXXX..",
    ".......XX.......",
    "......XXXX......",
    "................",
]

_BG = (10, 12, 10, 255)


def _base_palette(theme: str):
    accents = {
        "green": (0, 255, 136, 255),
        "amber": (255, 176, 0, 255),
    }
    return accents.get(theme, accents["green"])


def build_icons(theme: str = "green"):
    """Write icon_16.png, icon_64.png, icon.ico, toast.png. Return ico path."""
    accent = _base_palette(theme)
    scale = 8  # 16x16 -> 128x128 pixel-art

    img = Image.new("RGBA", (16 * scale, 16 * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for y, row in enumerate(_MICRO):
        for x, ch in enumerate(row):
            if ch == "X":
                d.rectangle(
                    [x * scale, y * scale, (x + 1) * scale - 1, (y + 1) * scale - 1],
                    fill=accent,
                )
    big = Image.new("RGBA", (16 * scale, 16 * scale), _BG)
    big.paste(img, (0, 0), img)
    # pixel frame
    d = ImageDraw.Draw(big)
    frame = tuple(min(c + 60, 255) for c in accent[:3]) + (255,)
    d.rectangle([0, 0, big.width - 1, big.height - 1], outline=frame, width=scale // 2)

    p64 = ASSETS_DIR / "icon_64.png"
    p16 = ASSETS_DIR / "icon_16.png"
    pico = ASSETS_DIR / "icon.ico"
    ptoast = ASSETS_DIR / "toast.png"
    big.resize((64, 64), Image.NEAREST).save(p64)
    big.resize((16, 16), Image.NEAREST).save(p16)
    big.save(pico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128)])
    big.resize((64, 64), Image.NEAREST).save(ptoast)
    return {"ico": pico, "png16": p16, "png64": p64, "toast": ptoast, "full": big}


if __name__ == "__main__":
    print(build_icons())
