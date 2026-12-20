"""Build the tiles for the map of the Blacktail Creek spill.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/blacktail-creek-spill/tiles.py <scratch folder>

Reads the Blacktail Creek Spill project in Drive without touching it (data.py and works.py beside this file build
it), fetches a coarser 3DEP elevation for the land around it, and writes into maps/blacktail-creek-spill/
vectors.pmtiles (the streams, water, highways and towns; the remediation works, their lines and areas; the sampled
places and the reaches; each with what a reader sees on clicking it), names.json (the numbers of the trenches and
wells, set beside them from zoom 15.5), terrain.pmtiles, lidar.pmtiles (the 1 m LiDAR elevation at the site, which
lidar.py reads, to zoom 17 in steps of 1/32 m, its heights stretched six times so the flat ground shades; it is for
shading only), and one imagery-<date>.pmtiles, to zoom 16, for each of the
three aerial photographs the map offers (PICTURES; fetch_imagery.py reads them into the project's Imagery folder).
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import maptiles  # noqa: E402
from drive import REPO, gis  # noqa: E402

SRC = gis("Blacktail Creek Spill")
OUT = os.path.join(REPO, "maps", "blacktail-creek-spill")
scratch = sys.argv[1]
os.makedirs(scratch, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

gpkg = os.path.join(SRC, "Blacktail Creek Spill.gpkg")
q = lambda cols, table: (gpkg, "SELECT {}, geom FROM {}".format(cols, table))
maptiles.vectors({
    "streams": q("name, kind", "streams"),
    "water": q("name", "water"),
    "roads": q("name, kind", "roads"),
    "towns": q("name", "towns"),
    "reaches": q('kind, cls, "first", "last", title, why, source', "reaches"),
    "points": q('kind, cls, ring, "first", "last", title, l1, l2, l3, l4, l5, l6, l7, source', "points"),
    "stations": q("kind, cls, ring, title, l1, l2, l3, l4, l5, l6, l7, source", "stations"),
    "works": q("kind, title, l1, l2, l3, l4, l5, l6, source", "works"),
    "works_lines": q("kind, title, why, source", "works_lines"),
    "works_areas": q("kind, title, why, source", "works_areas"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=8, maxzoom=14)

# The numbers of the trenches and wells, as names set beside their symbols once the map is close enough to tell them apart.
import json  # noqa: E402

import geopandas as gpd  # noqa: E402

works = gpd.read_file(gpkg, layer="works", engine="pyogrio").to_crs(4326)
works = works[works.kind.isin(["trench", "trench-removed", "extraction", "monitoring"])].sort_values(["kind", "title"])
LAYER = {"trench": "trenches", "trench-removed": "trenches-removed", "extraction": "extraction", "monitoring": "monitoring"}   # each shows with its symbol's layer
names = [[r.title.split(" Sumps ")[-1].split(" Sump ")[-1].split(" Well ")[-1], round(r.geometry.x, 6), round(r.geometry.y, 6), "city", 15.5, LAYER[r.kind]]
         for r in works.itertuples()]
with open(os.path.join(OUT, "names.json"), "w") as f:
    json.dump(names, f, separators=(",", ":"))
print("names:", len(names))

# 3DEP at about 60 m over the land around the project's 10 m elevation, so tilted views have ground past its edge.
coarse = maptiles.coarse((-104.2, 47.85, -103.0, 48.8), 32613, 57, scratch, "region-dem-blacktail")
fine = os.path.join(scratch, "fine-dem.tif")
maptiles.feather(os.path.join(SRC, "Elevation 10m.tif"), coarse, fine, trim=5, cells=80)
n = maptiles.terrain([coarse, fine], os.path.join(OUT, "terrain.pmtiles"), scratch,
                     region=(-104.2, 47.9, -103.0, 48.75), core=(-104.02, 48.06, -103.18, 48.56),
                     region_maxzoom=10, core_maxzoom=13, minzoom=8)
print("terrain tiles:", n)
# The site itself from the 1 m LiDAR, an archive of its own that the map shades over the regional relief.
import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.warp import transform_bounds  # noqa: E402

lidar = os.path.join(SRC, "Elevation 1m.tif")
STEEPER = 6          # the prairie is nearly flat: its heights are stretched about their lowest, for the shading alone
with rasterio.open(lidar) as src:
    site = tuple(round(v, 5) for v in transform_bounds(src.crs, 4326, *src.bounds))
    z, prof = src.read(1), src.profile
steep = os.path.join(scratch, "lidar-steep.tif")
# Toward its edge the ground gives way, over 300 m, to a smoothed copy of itself, so the shading fades out there and
# the heights carried past the edge (extend) are smooth too.
from scipy.ndimage import gaussian_filter  # noqa: E402

i, j = np.arange(z.shape[0])[:, None], np.arange(z.shape[1])[None, :]
inward = np.clip(np.minimum(np.minimum(i, z.shape[0] - 1 - i), np.minimum(j, z.shape[1] - 1 - j)) / 300, 0, 1)
z = inward * z + (1 - inward) * gaussian_filter(z, 150, mode="nearest")
with rasterio.open(steep, "w", **prof) as dst:
    dst.write((z.min() + (z - z.min()) * STEEPER).astype(prof["dtype"]), 1)
n = maptiles.terrain([steep], os.path.join(OUT, "lidar.pmtiles"), scratch, region=site, core=site,
                     region_maxzoom=17, core_maxzoom=17, minzoom=11, steps=32, extend=True)
print("lidar tiles:", n, site)
# The dated pictures, each cut into tiles by rio-pmtiles with the ground outside its square left clear.
import glob  # noqa: E402
import subprocess  # noqa: E402


PICTURES = ("2014-08-14", "2015-10-12", "2025-07-01")          # before the rupture, during the cleanup, and the newest
pictures = [f for f in sorted(glob.glob(os.path.join(SRC, "Imagery", "* NAIP.tif"))) if os.path.basename(f)[:10] in PICTURES]
if len(pictures) != len(PICTURES):
    sys.exit("no pictures in the project's Imagery folder: run fetch_imagery.py and data.py, and move Imagery/ into the project")
for tif in pictures:
    date, source = os.path.basename(tif)[:-4].split(" ", 1)
    with rasterio.open(tif) as src:
        rgb, alpha, prof = src.read(), src.dataset_mask(), src.profile
    prof.update(count=4, compress="deflate", photometric="RGB", alpha="YES")
    prof.pop("jpeg_quality", None)
    rgba = os.path.join(scratch, "imagery.tif")
    with rasterio.open(rgba, "w", **prof) as dst:
        dst.write(np.concatenate([rgb, alpha[None]]))
    out = os.path.join(scratch, "imagery-{}.pmtiles".format(date))
    subprocess.run([os.path.join(os.path.dirname(sys.executable), "rio"), "pmtiles", rgba, out, "--rgba", "-f", "WEBP",
                    "--tile-size", "256", "--zoom-levels", "11..16", "--silent",
                    "--resampling", "bilinear", "--co", "QUALITY=80"],
                   check=True)
    shutil.copyfile(out, os.path.join(OUT, os.path.basename(out)))
    print(os.path.basename(out), source, round(os.path.getsize(out) / 1e6, 1), "MB")
for f in ("vectors.pmtiles", "terrain.pmtiles", "lidar.pmtiles"):
    print(f, round(os.path.getsize(os.path.join(OUT, f)) / 1e6, 1), "MB")
