"""The Missouri and the Yellowstone around Williston, as a line drawing.

Run on the mini with QGIS's Python and its data paths:

    A=/Applications/QGIS-final-<version>.app/Contents
    PROJ_DATA=$A/Resources/qgis/proj GDAL_DATA=$A/Resources/qgis/gdal \
        $A/MacOS/python _writing/maps/missouri-yellowstone/data.py <scratch folder>

Fetches USGS 3DEP elevation at 10 m and USGS NHD hydrography for the area
from the Yellowstone confluence to east of Williston, and writes into the
scratch folder:

  Elevation 10m.tif           the ground, meters
  Williston Confluence.gpkg   contours every 50 ft (index every 250 ft), named
                              streams, shorelines, three waterlines stepping in
                              from the shore, and Williston's streets (NG911)

The drawing is a 98 by 62 km rectangle, north up. Every line carries `fade`, 1 inside it and falling to 0 over its outer
3 km, so the drawing dissolves into the paper instead of ending at a box.
Outputs are moved into the Williston Confluence project in Drive once checked (the Drive rule).
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from osgeo import gdal, ogr, osr
from scipy.ndimage import gaussian_filter
from shapely.ops import substring

gdal.UseExceptions()
ogr.UseExceptions()

S = sys.argv[1]
os.makedirs(S, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drive import gis  # noqa: E402

X0, Y0, X1, Y1 = 532000, 5276000, 652000, 5366000   # UTM 13N, the data's extent
# The drawing itself, seen from straight above with north up: a 98 by 62 km
# rectangle centered on Williston, reaching west past the Yellowstone's confluence.
FRAME_C = (602600.0, 5333900.0)
FRAME_U = (1.0, 0.0)   # the drawing's across direction (east, north)
FRAME_HW, FRAME_HH = 49000.0, 31000.0
RES = 10
TILE = 1000
FADE = 3000
FT = 0.3048
utm = osr.SpatialReference()
utm.ImportFromEPSG(32613)


def fetch(url, path, binary_check=None):
    if os.path.exists(path):
        return path
    # Public servers: a pause before each request, and a longer wait after each failure.
    for attempt in range(4):
        time.sleep(2 if attempt == 0 else 60 * 2 ** (attempt - 1))
        try:
            with urllib.request.urlopen(url, timeout=240) as r:
                data = r.read()
            if binary_check and data[:2] not in binary_check:
                raise IOError(data[:200])
            open(path, "wb").write(data)
            return path
        except Exception as e:  # the 3DEP server times out now and then
            print("retry", os.path.basename(path), e, flush=True)
    raise SystemExit("could not fetch " + path)


# 1. Elevation, in 10 km pieces, two at a time
jobs = []
for ty in range(Y0, Y1, TILE * RES):
    for tx in range(X0, X1, TILE * RES):
        bx1, by1 = min(tx + TILE * RES, X1), min(ty + TILE * RES, Y1)
        q = urllib.parse.urlencode({"bbox": f"{tx},{ty},{bx1},{by1}", "bboxSR": 32613, "imageSR": 32613,
                                    "size": f"{(bx1 - tx) // RES},{(by1 - ty) // RES}", "format": "tiff",
                                    "pixelType": "F32", "interpolation": "RSP_BilinearInterpolation", "f": "image"})
        jobs.append(("https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?" + q,
                     os.path.join(S, f"dem10_{tx}_{ty}.tif")))
with ThreadPoolExecutor(2) as pool:
    parts = list(pool.map(lambda j: fetch(j[0], j[1], (b"II", b"MM")), jobs))
dem_path = os.path.join(S, "Elevation 10m.tif")
if not os.path.exists(dem_path):
    gdal.Translate(dem_path, gdal.BuildVRT("", parts), outputSRS="EPSG:32613", projWin=[X0, Y1, X1, Y0],
                   xRes=RES, yRes=RES, creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=3", "TILED=YES"])
print("elevation ready", flush=True)


# 2. Hydrography
def nhd(layer, where, name):
    path = os.path.join(S, name + ".geojson")
    if os.path.exists(path):
        return path
    feats, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"where": where, "geometry": f"{X0},{Y0},{X1},{Y1}",
                                    "geometryType": "esriGeometryEnvelope", "inSR": 32613, "outSR": 32613,
                                    "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "f": "geojson",
                                    "resultOffset": offset, "resultRecordCount": 1000})
        time.sleep(2)
        page = json.loads(urllib.request.urlopen(
            f"https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/{layer}/query?" + q, timeout=240).read())
        feats += page["features"]
        if len(page["features"]) < 1000:
            break
        offset += 1000
    json.dump({"type": "FeatureCollection", "features": feats}, open(path, "w"))
    return path


streams_src = nhd(6, "ftype = 460 AND gnis_name IS NOT NULL", "streams")
rivers_src = nhd(9, "1=1", "rivers")
lakes_src = nhd(12, "ftype IN (390, 436) AND areasqkm > 0.05", "lakes")
print("hydrography ready", flush=True)

# 3. Build the GeoPackage: the geometry with geopandas and shapely, the contours traced by GDAL
gpkg = os.path.join(S, "Williston Confluence.gpkg")
if os.path.exists(gpkg):
    os.remove(gpkg)
CRS = "EPSG:32613"


def fade_of(x, y):
    dx, dy = x - FRAME_C[0], y - FRAME_C[1]
    u = dx * FRAME_U[0] + dy * FRAME_U[1]
    v = -dx * FRAME_U[1] + dy * FRAME_U[0]
    d = min(FRAME_HW - abs(u), FRAME_HH - abs(v))
    t = max(0.0, min(1.0, d / FADE))
    return round(t * t * (3 - 2 * t), 2)


def pieces(geom, attrs, piece=400.0):
    """A line cut into pieces about `piece` m long, each a row with its own fade, read at its middle vertex."""
    rows = []
    for line in shapely.get_parts(shapely.force_2d(geom)):
        if line.geom_type not in ("LineString", "LinearRing") or len(line.coords) < 2:
            continue
        for a in np.arange(0, line.length, piece):
            part = substring(line, a, min(a + piece, line.length))
            if part.geom_type != "LineString":
                continue
            xy = np.asarray(part.coords)
            f = fade_of(*xy[len(xy) // 2])
            if f > 0:
                rows.append({**attrs, "fade": f, "geometry": part})
    return rows


def write(name, rows, ints=()):
    g = gpd.GeoDataFrame(rows, columns=[*ints, *(k for k in (rows[0] if rows else {}) if k not in (*ints, "fade", "geometry")), "fade", "geometry"],
                         geometry="geometry", crs=CRS)
    for c in ints:
        g[c] = g[c].astype("int32")
    g.to_file(gpkg, layer=name, driver="GPKG", engine="pyogrio", geometry_name="geom")
    print(name, len(g), flush=True)


# 3a. Contours from the ground smoothed over about 30 m, every 50 ft, simplified
dem_ds = gdal.Open(dem_path)
z = dem_ds.GetRasterBand(1).ReadAsArray().astype(np.float32)
zs = gaussian_filter(z, 3) / FT   # feet
mem = gdal.GetDriverByName("MEM").Create("", z.shape[1], z.shape[0], 1, gdal.GDT_Float32)
mem.SetGeoTransform(dem_ds.GetGeoTransform())
mem.SetProjection(dem_ds.GetProjection())
mem.GetRasterBand(1).WriteArray(zs)
tmp = ogr.GetDriverByName("MEM").CreateDataSource("c")
cl = tmp.CreateLayer("c", utm, ogr.wkbLineString)
cl.CreateField(ogr.FieldDefn("elev_ft", ogr.OFTInteger))
gdal.ContourGenerate(mem.GetRasterBand(1), 50, 0, [], 0, 0, cl, -1, 0)
traced = [(bytes(f.GetGeometryRef().ExportToWkb()), int(round(f.GetField("elev_ft")))) for f in cl]
contours = gpd.GeoDataFrame({"elev_ft": [e for _, e in traced]}, geometry=shapely.from_wkb([w for w, _ in traced]), crs=CRS)
contours["geometry"] = contours.geometry.simplify(6, preserve_topology=True)
contours = contours[contours.length >= 300]
write("contours", [r for g, e in zip(contours.geometry, contours["elev_ft"])
                   for r in pieces(g, {"elev_ft": e, "index": int(e % 250 == 0)})], ints=("elev_ft", "index"))


# 3b. Water: shorelines and waterlines stepping in from the shore
def polygons(*paths):
    """The rivers and lakes as one shape."""
    g = pd.concat([gpd.read_file(p, engine="pyogrio") for p in paths], ignore_index=True)
    union = shapely.union_all(shapely.make_valid(shapely.force_2d(g.geometry.dropna().values)))
    # close the hairline gaps where river and lake polygons meet, so no seam is drawn across the water
    return union.buffer(3, quad_segs=4).buffer(-3, quad_segs=4).simplify(4, preserve_topology=True)


water = polygons(rivers_src, lakes_src)
write("shoreline", pieces(water.boundary, {}))
rows = []
for step, dist in enumerate((120, 300, 550), start=1):
    inner = water.buffer(-dist, quad_segs=6)
    if not inner.is_empty:
        rows += pieces(inner.simplify(6, preserve_topology=True).boundary, {"step": step})
write("waterlines", rows, ints=("step",))

# 3c. Named streams, outside the water
streams = gpd.read_file(streams_src, engine="pyogrio").rename(columns=str.lower)
streams = streams[streams.geometry.notna()]
rows = []
for g, name in zip(streams.geometry.difference(water), streams["gnis_name"]):
    if g.is_empty or g.length < 400:
        continue
    rows += pieces(g.simplify(5, preserve_topology=True), {"name": name})
write("streams", rows)

# 3d. Williston's streets: NG911 centerlines inside the city limits (the Drive GeoPackages opened read-only and
# immutable, so no -wal or -shm file appears beside them)
drive = dict(engine="pyogrio", IMMUTABLE="YES", NOLOCK="YES")
city = gpd.read_file(gis("_Archive", "Williston Area", "Williston Area.gpkg"), layer="city_limits", **drive).to_crs(CRS).geometry.iloc[0]
roads = gpd.read_file(gis("Western North Dakota Open Data", "NG911 Roads.gpkg"), bbox=(-103.75, 48.10, -103.52, 48.25), **drive).to_crs(CRS)
write("streets", [r for g in roads.geometry.intersection(city) if not g.is_empty for r in pieces(g, {}, piece=2000)])

print("done", gpkg)
