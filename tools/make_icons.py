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
    og.jpg                                  1200 x 630 social-preview card

Run with the phd2 environment (Pillow) after tools/make_hero.py:
    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_icons.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "static" / "img"
PHOTO = ROOT.parent / "docs" / "Ashish-Face.jpg"
NIGHT = (14, 17, 22)
AMBER = (252, 165, 10)
FONTS = Path(r"C:\Windows\Fonts")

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


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def og(src: Image.Image) -> Image.Image:
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), NIGHT)
    still = Image.open(ROOT / "static" / "maps" / "hero" / "delhi_2021.webp").convert("RGB")
    im.paste(still.resize((630, 630), Image.Resampling.LANCZOS), (W - 630, 0))
    fade = Image.new("L", (160, H))
    d_f = ImageDraw.Draw(fade)
    for x in range(160):
        d_f.line([(x, 0), (x, H)], fill=int(255 * (1 - x / 160)))
    im.paste(Image.new("RGB", (160, H), NIGHT), (W - 630, 0), fade)
    portrait = circle(square(src, CROP_PORTRAIT, 128))
    ring = Image.new("RGBA", (136, 136), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse([0, 0, 135, 135], fill=AMBER + (255,))
    im.paste(ring, (60, 52), ring)
    im.paste(portrait, (64, 56), portrait)
    d = ImageDraw.Draw(im)
    d.text((222, 84), "ASHISH SUMAN", font=font("segoeuib.ttf", 34), fill=AMBER)
    d.text((222, 132), "Geospatial data scientist · PhD scholar, JNU", font=font("segoeui.ttf", 24), fill=(200, 205, 212))
    d.multiline_text((64, 236), "I map how India\nurbanises: every\ntown, not only\nthe metros.",
                     font=font("georgiab.ttf", 54), fill=(240, 236, 226), spacing=10)
    d.text((64, 548), "ashishsuman.org", font=font("consola.ttf", 26), fill=(160, 168, 176))
    d.rectangle([W - 630, H - 50, W, H], fill=NIGHT)
    d.text((W - 610, H - 40), "Delhi: impervious surface by year first detected, GISA-new, 2001-2021",
           font=font("segoeui.ttf", 17), fill=(220, 224, 228))
    return im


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

    og(src).save(IMG / "og.jpg", quality=86, optimize=True, progressive=True)
    for old in ("favicon.svg",):
        (IMG / old).unlink(missing_ok=True)
    for p in sorted(IMG.iterdir()):
        print(f"{p.name}: {p.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
