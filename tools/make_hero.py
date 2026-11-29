"""Export the opening-map tiles: GISA-new year of first detection around six cities.

For each city a 60 km x 60 km window is cut from the PUBLIC GISA-new product on the
thesis's national 30 m grid (India Albers Equal Area Conic, crsTransform only, never
`scale`; nearest-neighbour by default, never .resample(), so no year code is invented).

Each tile is written as an 8-bit greyscale PNG whose value IS the year code:
    0          no impervious surface detected by 2021
    19         mapped by 2001 (all codes 1-19 collapsed: before 2001 dates are not
               comparable across India, so they are never shown as observations)
    20 ... 39  first detected 2002 ... 2021   (code n >= 3 means year n + 1982)
The browser reads the codes and draws the years one by one (static/js/hero.js).

A colour still of the 2021 state is also written (no-JavaScript fallback and the
social-preview image).

Data credit: GISA-new, Ren, Huang, Yang & Zhou (2025), ISPRS J. Photogramm. Remote
Sens. 220:354-376, doi:10.1016/j.isprsjprs.2024.12.023; CC BY 4.0; via the GEE
community catalog (projects/sat-io/open-datasets/GISA_1972_2021).

Run with the phd2 environment (Earth Engine, numpy, Pillow, pyproj):
    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_hero.py
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import ee
import numpy as np
from PIL import Image
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "static" / "maps" / "hero"

PROJECT = "ashish-phd"
ASSET = "projects/sat-io/open-datasets/GISA_1972_2021"
PROJ4 = "+proj=aea +lat_1=12.5 +lat_2=32.5 +lat_0=22 +lon_0=80 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
CRS_WKT = (
    'PROJCS["India_Albers_Equal_Area_Conic",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433]],PROJECTION["Albers"],PARAMETER["False_Easting",0.0],'
    'PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",80.0],'
    'PARAMETER["Standard_Parallel_1",12.5],PARAMETER["Standard_Parallel_2",32.5],'
    'PARAMETER["Latitude_Of_Origin",22.0],UNIT["Meter",1.0]]'
)
PX = 30
ORIGIN_X, ORIGIN_Y = -1_594_950.0, 1_939_860.0   # thesis national grid (src/config.py)
SIZE = 2000                                      # pixels per side = 60 km

# Window centres (lat, lon). Same 60 km window for every city, so sizes compare.
CITIES = {
    "delhi":     ("Delhi",     28.600, 77.200),
    "mumbai":    ("Mumbai",    19.090, 72.940),
    "kolkata":   ("Kolkata",   22.600, 88.400),
    "bengaluru": ("Bengaluru", 12.970, 77.600),
    "hyderabad": ("Hyderabad", 17.400, 78.480),
    "patna":     ("Patna",     25.600, 85.130),
}

BASE = 19  # "mapped by 2001"


def ramp(n: int) -> list[tuple[int, int, int]]:
    """Inferno-like ramp, dark purple -> orange -> pale yellow (same as hero.js)."""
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


def colour_still(codes: np.ndarray, width: int) -> Image.Image:
    lut = np.zeros((256, 3), np.uint8)
    lut[0] = (14, 17, 22)
    lut[BASE] = (104, 110, 118)
    for code, rgb in zip(range(20, 40), ramp(20)):
        lut[code] = rgb
    img = Image.fromarray(lut[codes], "RGB")
    return img.resize((width, width), Image.Resampling.LANCZOS)


def main() -> int:
    ee.Initialize(project=PROJECT)
    gisa = ee.Image(ASSET).select("b1").unmask(0).toUint8()
    fwd = Transformer.from_crs("EPSG:4326", PROJ4, always_xy=True)
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {}
    for key, (label, lat, lon) in CITIES.items():
        cx, cy = fwd.transform(lon, lat)
        half = SIZE * PX / 2
        # snap the window's upper-left corner to the national grid
        x0 = ORIGIN_X + round((cx - half - ORIGIN_X) / PX) * PX
        y0 = ORIGIN_Y - round((ORIGIN_Y - (cy + half)) / PX) * PX
        req = {
            "expression": gisa,
            "fileFormat": "NUMPY_NDARRAY",
            "grid": {
                "dimensions": {"width": SIZE, "height": SIZE},
                "affineTransform": {"scaleX": PX, "shearX": 0, "translateX": x0,
                                    "shearY": 0, "scaleY": -PX, "translateY": y0},
                "crsWkt": CRS_WKT,
            },
        }
        arr = ee.data.computePixels(req)
        codes = np.asarray(arr["b1"], dtype=np.uint8)
        assert codes.shape == (SIZE, SIZE), codes.shape
        assert codes.max() <= 39, f"unexpected code {codes.max()} in {key}"
        codes = np.where((codes >= 1) & (codes <= BASE), BASE, codes).astype(np.uint8)

        buf = io.BytesIO()
        Image.fromarray(codes, "L").save(buf, "PNG", optimize=True)
        (OUT / f"{key}.png").write_bytes(buf.getvalue())
        colour_still(codes, 800).save(OUT / f"{key}_2021.webp", "WEBP", quality=74, method=6)
        meta[key] = {
            "label": label, "lat": lat, "lon": lon, "size_px": SIZE, "pixel_m": PX,
            "upper_left_m": [x0, y0],
            "png_kb": round(len(buf.getvalue()) / 1024),
            "share_by_2001": round(float((codes == BASE).mean()), 4),
            "share_2002_2021": round(float(((codes >= 20) & (codes <= 39)).mean()), 4),
        }
        print(key, meta[key])
    (OUT / "hero.json").write_text(json.dumps({
        "source": "GISA-new (Ren et al. 2025), CC BY 4.0, via GEE community catalog",
        "crs": PROJ4, "grid_origin": [ORIGIN_X, ORIGIN_Y], "cities": meta}, indent=1),
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
