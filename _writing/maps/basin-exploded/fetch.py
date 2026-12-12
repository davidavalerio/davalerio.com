# Fetch the base lines for the crop from published, dated products, and write them as the four GeoJSON files
# prep.py draws on the ground sheet:
#   states, counties   U.S. Census Bureau, 2025 Cartographic Boundary Files, 1:500,000 (the sheet is drawn at about
#                      1:1,700,000, so the 1:500,000 file is finer than it needs and the 1:5,000,000 too coarse)
#   rivers, lake       USGS National Hydrography Dataset (NHD) High Resolution, staged GeoPackages by subbasin,
#                      each published 2023-12-17: the Missouri, the Yellowstone and the Little Missouri (NHDFlowline)
#                      and Lake Sakakawea (NHDWaterbody)
# A file already in the downloads folder is not fetched again; downloads are taken one at a time, a pause between.
# uv run --project ../../print python fetch.py <downloads_dir>   (the print engine's Python: the layers are read, cut to
# the box, simplified and written with geopandas)
import sys, os, time, zipfile, urllib.request
import geopandas as gpd
import pandas as pd
out = sys.argv[1]
BBOX = (-107.2, 45.2, -99.8, 49.5)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import GENZ, NHD_HU8 as NHD, SUBBASINS
RIVERS = ('Missouri River', 'Yellowstone River', 'Little Missouri River')


def get(url):
    """Download a zip into the downloads folder (once) and unpack it beside itself; returns the unpacked folder."""
    name = url.rsplit('/', 1)[1]
    z = os.path.join(out, name); d = z[:-4]
    if not os.path.exists(z):
        req = urllib.request.Request(url, headers={'User-Agent': 'map-build'})
        with urllib.request.urlopen(req, timeout=600) as r, open(z + '.part', 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        os.replace(z + '.part', z)
        time.sleep(12)
    if not os.path.isdir(d):
        zipfile.ZipFile(z).extractall(d)
    return d


def features(path, layer, where, fields, simplify=0.002):
    """A layer's features inside the box, flat, simplified to about 200 m, with the named fields."""
    g = gpd.read_file(path, layer=layer, bbox=BBOX, where=where, force_2d=True, engine='pyogrio')
    g = g[g.geometry.notna()]
    have = {c.lower(): c for c in g.columns}
    return gpd.GeoDataFrame({k: g[have[v.lower()]].values for k, v in fields.items()},
                            geometry=g.geometry.simplify(simplify, preserve_topology=True).values, crs=g.crs)


def write(name, g):
    g.to_file(os.path.join(out, name + '.geojson'), driver='GeoJSON', engine='pyogrio')
    print(name, len(g))


d = get(GENZ + 'cb_2025_us_state_500k.zip')
write('states', features(os.path.join(d, 'cb_2025_us_state_500k.shp'), None, None, {'NAME': 'NAME', 'STUSAB': 'STUSPS'}))
d = get(GENZ + 'cb_2025_us_county_500k.zip')
write('counties', features(os.path.join(d, 'cb_2025_us_county_500k.shp'), None, None, {'NAME': 'NAMELSAD', 'STATE': 'STATEFP', 'GEOID': 'GEOID'}))
rivers, lake = [], []
names = ', '.join("'%s'" % n for n in RIVERS)
for h in SUBBASINS:
    d = get(NHD + 'NHD_H_%s_HU8_GPKG.zip' % h)
    g = os.path.join(d, 'NHD_H_%s_HU8_GPKG.gpkg' % h)
    rivers.append(features(g, 'NHDFlowline', 'gnis_name IN (%s)' % names, {'GNIS_NAME': 'gnis_name', 'FTYPE': 'ftype', 'ID': 'permanent_identifier'}))
    lake.append(features(g, 'NHDWaterbody', "gnis_name = 'Lake Sakakawea'", {'GNIS_NAME': 'gnis_name', 'FTYPE': 'ftype', 'AREASQKM': 'areasqkm', 'ID': 'permanent_identifier'}))
# a reach on a subbasin's edge is in both packages: kept once
write('rivers', pd.concat(rivers, ignore_index=True).drop_duplicates('ID'))
write('lake', pd.concat(lake, ignore_index=True).drop_duplicates('ID'))
