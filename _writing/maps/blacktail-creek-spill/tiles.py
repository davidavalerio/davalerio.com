"""Build the tiles for the map of the Blacktail Creek spill.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/blacktail-creek-spill/tiles.py <scratch folder>

Reads the Blacktail Creek Spill project in Drive without touching it (data.py beside this file builds it), fetches a
coarser 3DEP elevation for the land around it, and writes into maps/blacktail-creek-spill/ vectors.pmtiles (the
streams, water, highways and towns, and the dated points and reaches, each with the first and last cut it is drawn
in and what a reader sees on clicking it) and terrain.pmtiles.
"""
import os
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
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=8, maxzoom=14)

# 3DEP at about 60 m over the land around the project's 10 m elevation, so tilted views have ground past its edge.
coarse = maptiles.coarse((-104.2, 47.85, -103.0, 48.8), 32613, 57, scratch, "region-dem-blacktail")
fine = os.path.join(scratch, "fine-dem.tif")
maptiles.feather(os.path.join(SRC, "Elevation 10m.tif"), coarse, fine, trim=5, cells=80)
n = maptiles.terrain([coarse, fine], os.path.join(OUT, "terrain.pmtiles"), scratch,
                     region=(-104.2, 47.9, -103.0, 48.75), core=(-104.02, 48.06, -103.18, 48.56),
                     region_maxzoom=10, core_maxzoom=13, minzoom=8)
print("terrain tiles:", n)
for f in ("vectors.pmtiles", "terrain.pmtiles"):
    print(f, round(os.path.getsize(os.path.join(OUT, f)) / 1e6, 1), "MB")
