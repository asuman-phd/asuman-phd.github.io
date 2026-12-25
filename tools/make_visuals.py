"""Project thumbnails and the social-preview card.

    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_visuals.py thumbs   (needs Earth Engine)
    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_visuals.py og

thumbs, written to static/img/thumbs/ (16:10, 800 x 500):
    urban-expansion-india.webp  GISA-new year of first detection around Bengaluru, read from the
                                opening-map tile static/maps/hero/bengaluru.png (no Earth Engine call)
    greenspace-india.webp       ESA WorldCover 2021 (v200) land cover in the same 60 km window, on
                                the same national 30 m grid (crsTransform-style affine, nearest
                                neighbour by default: class codes are never interpolated)
Both are PUBLIC products, not thesis results.

og: static/img/og.jpg, 1200 x 630, from the published portrait (static/img/portrait-400.jpg; the
original photo is no longer kept) and the Delhi still of the opening map.

Credits: GISA-new, Ren, Huang, Yang & Zhou (2025), CC BY 4.0. ESA WorldCover 2021, Zanaga et al.
(2022), CC BY 4.0: "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
(2021) processed by ESA WorldCover consortium".
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
HERO = ROOT / "static" / "maps" / "hero"
THUMBS = ROOT / "static" / "img" / "thumbs"
IMG = ROOT / "static" / "img"
FONTS = Path(r"C:\Windows\Fonts")

PROJECT = "ashish-phd"
WORLDCOVER = "ESA/WorldCover/v200"
CRS_WKT = (
    'PROJCS["India_Albers_Equal_Area_Conic",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433]],PROJECTION["Albers"],PARAMETER["False_Easting",0.0],'
    'PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",80.0],'
    'PARAMETER["Standard_Parallel_1",12.5],PARAMETER["Standard_Parallel_2",32.5],'
    'PARAMETER["Latitude_Of_Origin",22.0],UNIT["Meter",1.0]]'
)
PX = 30
CITY = "bengaluru"
W_OUT, H_OUT = 800, 500

NIGHT = (14, 17, 22)
GREY = (104, 110, 118)          # "mapped by 2001" in the opening map, built-up here
BASE = 19


def ramp(n: int) -> list[tuple[int, int, int]]:
    """The opening map's inferno-like ramp (tools/make_hero.py, static/js/hero.js)."""
    stops = [(0.00, (66, 10, 104)), (0.25, (147, 38, 103)), (0.50, (221, 81, 58)),
             (0.75, (252, 165, 10)), (1.00, (252, 255, 164))]
    out = []
    for i in range(n):
        t = i / (n - 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                f = (t - t0) / (t1 - t0)
                out.append(tuple(round(a + (b - a) * f) for a, b in zip(c0, c1)))
                break
    return out


def crop_16_10(arr: np.ndarray) -> np.ndarray:
    """The central 16:10 band of a square tile (full width, 60 km x 37.5 km)."""
    n = arr.shape[0]
    h = round(n * 10 / 16)
    top = (n - h) // 2
    return arr[top:top + h, :]


def save_webp(rgb: np.ndarray, path: Path) -> None:
    im = Image.fromarray(rgb, "RGB").resize((W_OUT, H_OUT), Image.Resampling.LANCZOS)
    im.save(path, "WEBP", quality=72, method=6)
    print(f"{path.relative_to(ROOT)}: {path.stat().st_size / 1024:.0f} KB")


def thumb_urban() -> None:
    codes = np.asarray(Image.open(HERO / f"{CITY}.png"), dtype=np.uint8)
    assert codes.max() <= 39, codes.max()
    lut = np.zeros((256, 3), np.uint8)
    lut[0] = NIGHT
    lut[BASE] = GREY
    for code, rgb in zip(range(20, 40), ramp(20)):
        lut[code] = rgb
    save_webp(lut[crop_16_10(codes)], THUMBS / "urban-expansion-india.webp")


# ESA WorldCover classes. Vegetation in greens, the built city in the opening map's grey,
# farmland muted so that the city's own green stands out, water blue.
WORLDCOVER_RGB = {
    0: NIGHT,               # no data
    10: (52, 150, 88),      # tree cover
    20: (104, 152, 84),     # shrubland
    30: (156, 202, 116),    # grassland
    40: (40, 45, 38),       # cropland
    50: GREY,               # built-up
    60: (112, 104, 92),     # bare / sparse vegetation
    70: (220, 224, 228),    # snow and ice
    80: (58, 124, 196),     # permanent water bodies
    90: (72, 156, 150),     # herbaceous wetland
    95: (34, 118, 94),      # mangroves
    100: (150, 150, 130),   # moss and lichen
}


def thumb_green() -> None:
    import ee

    meta = json.loads((HERO / "hero.json").read_text(encoding="utf-8"))["cities"][CITY]
    x0, y0 = meta["upper_left_m"]
    size = meta["size_px"]
    ee.Initialize(project=PROJECT)
    wc = ee.ImageCollection(WORLDCOVER).first().select("Map").unmask(0).toUint8()
    arr = ee.data.computePixels({
        "expression": wc,
        "fileFormat": "NUMPY_NDARRAY",
        "grid": {
            "dimensions": {"width": size, "height": size},
            "affineTransform": {"scaleX": PX, "shearX": 0, "translateX": x0,
                                "shearY": 0, "scaleY": -PX, "translateY": y0},
            "crsWkt": CRS_WKT,
        },
    })
    cls = np.asarray(arr["Map"], dtype=np.uint8)
    assert cls.shape == (size, size), cls.shape
    unknown = set(np.unique(cls).tolist()) - set(WORLDCOVER_RGB)
    assert not unknown, f"unexpected WorldCover classes {unknown}"
    lut = np.zeros((256, 3), np.uint8)
    for k, rgb in WORLDCOVER_RGB.items():
        lut[k] = rgb
    shares = {k: round(float((cls == k).mean()), 3) for k in sorted(set(np.unique(cls).tolist()))}
    print("WorldCover class shares in the window:", shares)
    save_webp(lut[crop_16_10(cls)], THUMBS / "greenspace-india.webp")


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def tracked(d: ImageDraw.ImageDraw, xy, text: str, f, fill, tracking: float) -> None:
    """Text with letter spacing (Pillow has none built in)."""
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + tracking


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if d.textlength(trial, font=f) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line]


def og() -> None:
    W, H = 1200, 630
    paper, ink, ink2, accent = (244, 243, 239), (23, 28, 33), (74, 84, 94), (10, 107, 89)
    im = Image.new("RGB", (W, H), paper)
    still = Image.open(HERO / "delhi_2021.webp").convert("RGB").resize((560, 560), Image.Resampling.LANCZOS)
    panel = Image.new("RGB", (560, H), NIGHT)
    panel.paste(still, (0, 0))
    im.paste(panel, (W - 560, 0))
    d = ImageDraw.Draw(im)
    d.text((W - 540, H - 50), "Delhi: impervious surface by year first detected, GISA-new",
           font=font("segoeui.ttf", 17), fill=(210, 214, 218))

    # portrait, circular, from the published 400 px image
    p = Image.open(IMG / "portrait-400.jpg").convert("RGB").resize((112, 112), Image.Resampling.LANCZOS)
    mask = Image.new("L", (448, 448), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, 447, 447], fill=255)
    im.paste(p, (64, 64), mask.resize((112, 112), Image.Resampling.LANCZOS))

    d.text((196, 72), "Ashish Suman", font=font("georgia.ttf", 46), fill=ink)
    d.text((198, 132), "Geospatial data scientist · PhD scholar, JNU", font=font("segoeui.ttf", 22), fill=ink2)
    tracked(d, (64, 236), "URBAN EXPANSION · GREENSPACE · GEOSPATIAL DATA SCIENCE",
            font("segoeuib.ttf", 15), accent, 1.6)
    head = font("georgia.ttf", 50)
    y = 276
    for line in wrap(d, "I study how India’s towns and cities grow.", head, 520):
        d.text((62, y), line, font=head, fill=ink)
        y += 64
    d.line([(64, 520), (580, 520)], fill=(220, 218, 210), width=1)
    d.text((64, 544), "ashishsuman.org", font=font("consola.ttf", 24), fill=ink2)
    im.save(IMG / "og.jpg", quality=88, optimize=True, progressive=True)
    print(f"static/img/og.jpg: {(IMG / 'og.jpg').stat().st_size / 1024:.0f} KB")


def main() -> int:
    what = sys.argv[1:] or ["thumbs", "og"]
    THUMBS.mkdir(parents=True, exist_ok=True)
    if "thumbs" in what:
        thumb_urban()
        thumb_green()
    if "og" in what:
        og()
    return 0


if __name__ == "__main__":
    sys.exit(main())
