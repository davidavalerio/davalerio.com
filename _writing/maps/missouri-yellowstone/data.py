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

import numpy as np
from osgeo import gdal, ogr, osr
from scipy.ndimage import gaussian_filter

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

# 3. Build the GeoPackage
gpkg = os.path.join(S, "Williston Confluence.gpkg")
if os.path.exists(gpkg):
    os.remove(gpkg)
out = ogr.GetDriverByName("GPKG").CreateDataSource(gpkg)
cx0, cy0, cx1, cy1 = X0, Y0, X1, Y1


def fade_of(x, y):
    dx, dy = x - FRAME_C[0], y - FRAME_C[1]
    u = dx * FRAME_U[0] + dy * FRAME_U[1]
    v = -dx * FRAME_U[1] + dy * FRAME_U[0]
    d = min(FRAME_HW - abs(u), FRAME_HH - abs(v))
    t = max(0.0, min(1.0, d / FADE))
    return round(t * t * (3 - 2 * t), 2)


def add_layer(name, fields):
    lyr = out.CreateLayer(name, utm, ogr.wkbLineString)
    for f, kind in fields:
        lyr.CreateField(ogr.FieldDefn(f, kind))
    lyr.CreateField(ogr.FieldDefn("fade", ogr.OFTReal))
    return lyr


def write_pieces(lyr, geom, attrs, piece=400.0):
    """Cut a line into pieces about `piece` m long, each with its own fade."""
    geom = geom.Clone()
    geom.FlattenTo2D()
    lines = [geom.GetGeometryRef(i) for i in range(geom.GetGeometryCount())] if geom.GetGeometryType() in (
        ogr.wkbMultiLineString, ogr.wkbMultiLineString25D) else [geom]
    for line in lines:
        pts = np.array(line.GetPoints())
        if len(pts) < 2:
            continue
        seg = np.hypot(*np.diff(pts, axis=0).T)
        d = np.concatenate([[0], np.cumsum(seg)])
        cuts = np.arange(0, d[-1] + piece, piece)
        for a, b in zip(cuts[:-1], cuts[1:]):
            keep = (d > a) & (d < b)
            xa, ya = np.interp(a, d, pts[:, 0]), np.interp(a, d, pts[:, 1])
            xb, yb = np.interp(min(b, d[-1]), d, pts[:, 0]), np.interp(min(b, d[-1]), d, pts[:, 1])
            p = np.vstack([[xa, ya], pts[keep], [xb, yb]])
            mid = p[len(p) // 2]
            f = fade_of(*mid)
            if f <= 0:
                continue
            g = ogr.Geometry(ogr.wkbLineString)
            for x, y in p:
                g.AddPoint_2D(float(x), float(y))
            feat = ogr.Feature(lyr.GetLayerDefn())
            for k, v in attrs.items():
                feat.SetField(k, v)
            feat.SetField("fade", f)
            feat.SetGeometry(g)
            lyr.CreateFeature(feat)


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
lyr = add_layer("contours", [("elev_ft", ogr.OFTInteger), ("index", ogr.OFTInteger)])
for f in cl:
    g = f.GetGeometryRef().SimplifyPreserveTopology(6)
    if g.Length() < 300:
        continue
    e = int(round(f.GetField("elev_ft")))
    write_pieces(lyr, g, {"elev_ft": e, "index": int(e % 250 == 0)})
print("contours", lyr.GetFeatureCount(), flush=True)


# 3b. Water: shorelines and waterlines stepping in from the shore
def polygons(*paths):
    union = None
    for p in paths:
        src = ogr.Open(p)
        for f in src.GetLayer():
            g = f.GetGeometryRef()
            if g is None:
                continue
            g = g.Clone()
            g.FlattenTo2D()
            g = g.MakeValid()
            union = g if union is None else union.Union(g)
    # close the hairline gaps where river and lake polygons meet, so no seam is drawn across the water
    return union.Buffer(3, 4).Buffer(-3, 4).SimplifyPreserveTopology(4)


water = polygons(rivers_src, lakes_src)
shore = add_layer("shoreline", [])
write_pieces(shore, water.GetBoundary(), {})
lines = add_layer("waterlines", [("step", ogr.OFTInteger)])
for step, dist in enumerate((120, 300, 550), start=1):
    inner = water.Buffer(-dist, 6)
    if inner is None or inner.IsEmpty():
        continue
    write_pieces(lines, inner.SimplifyPreserveTopology(6).GetBoundary(), {"step": step})
print("waterlines", lines.GetFeatureCount(), flush=True)

# 3c. Named streams, outside the water
st = add_layer("streams", [("name", ogr.OFTString)])
streams_ds = ogr.Open(streams_src)
for f in streams_ds.GetLayer():
    g = f.GetGeometryRef()
    if g is None:
        continue
    g = g.Difference(water)
    if g is None or g.IsEmpty() or g.Length() < 400:
        continue
    write_pieces(st, g.SimplifyPreserveTopology(5), {"name": f.GetField("gnis_name")})
print("streams", st.GetFeatureCount(), flush=True)

# 3d. Williston's streets: NG911 centerlines inside the city limits
city_ds = ogr.Open(gis("_Archive", "Williston Area", "Williston Area.gpkg"))
city = city_ds.GetLayer("city_limits")
city_feat = city.GetNextFeature()
cg = city_feat.GetGeometryRef().Clone()
roads_ds = ogr.Open(gis("Western North Dakota Open Data", "NG911 Roads.gpkg"))
roads = roads_ds.GetLayer()
wgs = roads.GetSpatialRef()
wgs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
to_utm = osr.CoordinateTransformation(wgs, utm)
roads.SetSpatialFilterRect(-103.75, 48.10, -103.52, 48.25)
rd = add_layer("streets", [])
for f in roads:
    g = f.GetGeometryRef().Clone()
    g.Transform(to_utm)
    g = g.Intersection(cg)
    if g is None or g.IsEmpty():
        continue
    write_pieces(rd, g, {}, piece=2000)
print("streets", rd.GetFeatureCount(), flush=True)

out = None
print("done", gpkg)
