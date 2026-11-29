---
title: The Albers projection that fits India, and the one that does not
date: 2026-11
status: published
summary: ESRI:102028 is an equal-area projection, so its areas are right everywhere, but it is centred far from India and distorts every shape there. A custom Albers fixes that.
skills: [gis, rs]
---
If you measure area in India, an **equal-area** projection is the obvious choice, and the
Albers Equal Area Conic is the classic one for a country that spreads east–west across
mid-latitudes. Search for "Asia Albers" and you will find **ESRI:102028**,
*Asia South Albers Equal Area Conic*. It is tempting, but it is not built for India.

ESRI:102028 has its standard parallels at 7° N and 32° S and its central meridian at 125° E.
Those parameters fit Indonesia and Australia. India lies between about 68° E and 97° E, so
every Indian town sits about 28 to 57 degrees of longitude away from the projection's centre.

Because the projection is equal-area, **areas are still correct**: a square kilometre in
Gujarat is a square kilometre on the map. But equal-area projections pay for that with
**shape**: away from their standard parallels and central meridian, shapes are sheared and
stretched. Any measure that depends on shape (compactness, perimeter, fragmentation, distances,
buffers) is distorted, and the distortion changes across the country.

## A projection centred on India

The fix is to set the parameters yourself:

```
+proj=aea +lat_1=12.5 +lat_2=32.5 +lat_0=22 +lon_0=80 +datum=WGS84 +units=m
```

- **Standard parallels at 12.5° N and 32.5° N** bracket most of the mainland, so scale
  distortion stays small from Kerala to Punjab.
- **Central meridian at 80° E** runs through the middle of the country.
- **Latitude of origin at 22° N** keeps the coordinates small and centred.

## Using it in Earth Engine

Earth Engine cannot parse an ESRI authority code such as `ESRI:102028`. Give it the projection as WKT, built once with `pyproj` from the PROJ
string above, and keep the two in one file so they cannot drift apart.
