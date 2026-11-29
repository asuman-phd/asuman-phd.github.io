"""Favicons and the social-preview image (og.png, 1200 x 630).

Run with the phd2 environment (Pillow) after tools/make_hero.py:
    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_icons.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "static" / "img"
BRICK = (179, 65, 46)
PAPER = (246, 243, 234)
NIGHT = (14, 17, 22)
FONTS = Path(r"C:\Windows\Fonts")

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
<rect width="32" height="32" rx="5" fill="#f6f3ea"/>
<path d="M16 5 28 26.5H4Z" fill="none" stroke="#b3412e" stroke-width="2.6" stroke-linejoin="round"/>
<circle cx="16" cy="18.5" r="3" fill="#b3412e"/>
</svg>
"""


def mark(size: int) -> Image.Image:
    s = 4  # supersample
    im = Image.new("RGBA", (size * s, size * s), PAPER + (255,))
    d = ImageDraw.Draw(im)
    k = size * s / 32
    d.line([(16 * k, 5 * k), (28 * k, 26.5 * k), (4 * k, 26.5 * k), (16 * k, 5 * k)], fill=BRICK,
           width=max(2, int(2.6 * k)), joint="curve")
    r = 3 * k
    d.ellipse([16 * k - r, 18.5 * k - r, 16 * k + r, 18.5 * k + r], fill=BRICK)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def og() -> Image.Image:
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), NIGHT)
    still = Image.open(ROOT / "static" / "maps" / "hero" / "delhi_2021.webp").convert("RGB")
    still = still.resize((630, 630), Image.Resampling.LANCZOS)
    im.paste(still, (W - 630, 0))
    # fade the map's left edge into the night background
    fade = Image.new("L", (160, H))
    for x in range(160):
        ImageDraw.Draw(fade).line([(x, 0), (x, H)], fill=int(255 * (1 - x / 160)))
    im.paste(Image.new("RGB", (160, H), NIGHT), (W - 630, 0), fade)
    d = ImageDraw.Draw(im)
    d.text((64, 70), "ASHISH SUMAN", font=font("segoeuib.ttf", 30), fill=(252, 165, 10), spacing=4)
    d.multiline_text((64, 130), "I map how India\nurbanises: every\ntown, not only\nthe metros.",
                     font=font("georgiab.ttf", 56), fill=(240, 236, 226), spacing=10)
    d.text((64, 470), "Geospatial data scientist · PhD scholar, JNU", font=font("segoeui.ttf", 26), fill=(200, 205, 212))
    d.text((64, 512), "ashishsuman.org", font=font("consola.ttf", 24), fill=(160, 168, 176))
    d.rectangle([W - 630, H - 50, W, H], fill=NIGHT)
    d.text((W - 610, H - 40), "Delhi: impervious surface by year first detected, GISA-new, 2001-2021",
           font=font("segoeui.ttf", 17), fill=(220, 224, 228))
    return im


def main() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    (IMG / "favicon.svg").write_text(SVG, encoding="utf-8")
    mark(32).save(IMG / "favicon-32.png")
    mark(180).convert("RGB").save(IMG / "apple-touch-icon.png")
    og().save(IMG / "og.jpg", quality=86, optimize=True, progressive=True)
    for p in sorted(IMG.iterdir()):
        print(f"{p.name}: {p.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
