from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ICON_DIR = ROOT / "src-tauri" / "icons"


def main() -> None:
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    icon = Image.new("RGBA", (512, 512), (36, 76, 62, 255))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((24, 24, 488, 488), radius=106, outline=(255, 255, 255, 28), width=4)
    draw.polygon(
        [(132, 368), (132, 144), (190, 144), (326, 291), (326, 144), (380, 144), (380, 368), (324, 368), (186, 218), (186, 368)],
        fill=(250, 249, 242, 255),
    )
    draw.ellipse((355, 88, 389, 122), fill=(226, 178, 123, 255))
    icon.save(ICON_DIR / "icon.png")
    for size, name in ((32, "32x32.png"), (128, "128x128.png"), (256, "256x256.png")):
        icon.resize((size, size), Image.Resampling.LANCZOS).save(ICON_DIR / name)
    icon.save(
        ICON_DIR / "icon.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    icon.save(
        ICON_DIR / "icon.icns",
        sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512)],
    )


if __name__ == "__main__":
    main()
