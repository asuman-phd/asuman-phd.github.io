"""Portrait images, favicons and the social-preview card, from one source photo.

Source: D:\\ashish-carrer\\docs\\Ashish-Face.jpg (kept OUTSIDE the public repository; only
small derived images are published, re-encoded so no camera or location metadata survives).

Writes to static/img/:
    portrait-104.webp, portrait-208.webp   header (52 px, 1x and 2x)
    portrait-192.webp                       contact card (96 px at 2x)
    portrait-400.jpg                        structured data (schema.org Person image)
    favicon-32.png, icon-192.png            browser and Android icons (tight face crop)
    apple-touch-icon.png                    iOS home screen (180 px)
    favicon.ico                             16, 32 and 48 px, copied to the site root by build.py

The social-preview card (og.jpg) is made by tools/make_visuals.py, not here.

Run with the phd2 environment (Pillow):
    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_icons.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "static" / "img"
PHOTO = ROOT.parent / "docs" / "Ashish-Face.jpg"

# Crops in source pixels (the photo is 569 x 547): a tight face crop reads at favicon sizes,
# a head-and-shoulders crop for the portraits.
CROP_FACE = (135, 75, 385, 325)
CROP_PORTRAIT = (80, 20, 440, 380)


def photo() -> Image.Image:
    # exif_transpose applies the camera rotation; converting and re-saving drops all metadata
    return ImageOps.exif_transpose(Image.open(PHOTO)).convert("RGB")


def square(src: Image.Image, box, size: int) -> Image.Image:
    return src.crop(box).resize((size, size), Image.Resampling.LANCZOS)


def rounded(im: Image.Image, radius_frac: float) -> Image.Image:
    s = 4
    w, h = im.size
    mask = Image.new("L", (w * s, h * s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * s - 1, h * s - 1], radius=int(w * s * radius_frac), fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask.resize((w, h), Image.Resampling.LANCZOS))
    return out


def circle(im: Image.Image) -> Image.Image:
    return rounded(im, 0.5)


def main() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    src = photo()
    for px in (104, 192, 208):
        square(src, CROP_PORTRAIT, px).save(IMG / f"portrait-{px}.webp", "WEBP", quality=84, method=6)
    square(src, CROP_PORTRAIT, 400).save(IMG / "portrait-400.jpg", quality=86, optimize=True, progressive=True)

    face = lambda px: rounded(square(src, CROP_FACE, px), 0.22)
    face(32).save(IMG / "favicon-32.png", optimize=True)
    face(192).save(IMG / "icon-192.png", optimize=True)
    square(src, CROP_FACE, 180).save(IMG / "apple-touch-icon.png", optimize=True)  # iOS rounds corners itself
    face(48).save(IMG / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])

    for old in ("favicon.svg",):
        (IMG / old).unlink(missing_ok=True)
    for p in sorted(IMG.iterdir()):
        print(f"{p.name}: {p.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
