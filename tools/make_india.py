"""Build the India outline and state shapes used by the website's maps.

Reads the Survey of India-derived boundary layers of the PhD project (read only),
projects them to the India Albers Equal Area Conic used throughout the thesis,
simplifies them for screen use and writes static/maps/india.json:

    {"proj": {...}, "viewbox": [minx, miny, w, h],   # SVG units are kilometres
     "outline": "<path d>", "outline_lo": "<path d>", "states": {name: "<path d>"}}

Credit line required wherever these shapes are shown:
"Boundaries derived from Survey of India 2011 village-level boundaries."

Run with the phd2 environment (it has geopandas):
    %USERPROFILE%\\miniforge3\\envs\\phd2\\python.exe tools/make_india.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
from shapely.geometry import MultiPolygon, Polygon

SRC = Path(r"D:\phd-obj1\data\raw\boundaries")
OUT = Path(__file__).resolve().parents[1] / "static" / "maps" / "india.json"

# Same CRS as the thesis (src/config.py CRS_PROJ4).
PROJ4 = "+proj=aea +lat_1=12.5 +lat_2=32.5 +lat_0=22 +lon_0=80 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"

TOL_STATES_M = 2500      # journey map, drawn ~600 px wide (about 5 km per px)
TOL_OUTLINE_M = 2500     # outline at the same detail as the states
TOL_LOCATOR_M = 15000    # thumbnail locator, drawn ~90 px wide
MIN_PART_KM2 = 4         # drop specks smaller than this after simplification


def path_d(geom, origin, min_area_m2) -> str:
    """SVG path data in kilometres, y flipped, 1 decimal."""
    ox, oy = origin
    polys = [geom] if isinstance(geom, Polygon) else list(getattr(geom, "geoms", []))
    out = []
    for p in polys:
        if p.is_empty or p.area < min_area_m2:
            continue
        for ring in [p.exterior, *p.interiors]:
            pts = [(round((x - ox) / 1000, 1), round((oy - y) / 1000, 1)) for x, y in ring.coords]
            # drop consecutive duplicates created by rounding
            ded = [pts[0]]
            for q in pts[1:]:
                if q != ded[-1]:
                    ded.append(q)
            if len(ded) < 4:
                continue
            out.append("M" + "L".join(f"{x:g},{y:g}" for x, y in ded[:-1]) + "Z")
    return "".join(out)


def main() -> int:
    india = gpd.read_file(SRC / "india_boundary.gpkg").to_crs(PROJ4)
    states = gpd.read_file(SRC / "boundary_states_india.gpkg").to_crs(PROJ4)
    minx, miny, maxx, maxy = india.total_bounds
    pad = 20_000
    origin = (minx - pad, maxy + pad)
    w = (maxx - minx + 2 * pad) / 1000
    h = (maxy - miny + 2 * pad) / 1000

    outline_geom = india.geometry.union_all()
    data = {
        "credit": "Boundaries derived from Survey of India 2011 village-level boundaries.",
        "proj": {"proj4": PROJ4, "origin_m": [origin[0], origin[1]], "units": "km"},
        "viewbox": [0, 0, round(w, 1), round(h, 1)],
        "outline": path_d(outline_geom.simplify(TOL_OUTLINE_M), origin, MIN_PART_KM2 * 1e6),
        "outline_lo": path_d(outline_geom.simplify(TOL_LOCATOR_M), origin, 200e6),
        "states": {},
    }
    data["states_lo"] = {}
    for name, geom in zip(states["name"], states.geometry):
        data["states"][str(name)] = path_d(geom.simplify(TOL_STATES_M, preserve_topology=True),
                                           origin, MIN_PART_KM2 * 1e6)
        data["states_lo"][str(name)] = path_d(geom.simplify(TOL_LOCATOR_M / 2, preserve_topology=True),
                                              origin, 50e6)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT)
    print(f"wrote {OUT} ({OUT.stat().st_size/1024:.0f} KB); viewbox {data['viewbox']}")
    print("states:", sorted(data["states"]))
    print("outline chars:", len(data["outline"]), "locator chars:", len(data["outline_lo"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
