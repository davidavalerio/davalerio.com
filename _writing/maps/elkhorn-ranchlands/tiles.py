"""Build the tiles for the Elkhorn Ranchlands map.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/elkhorn-ranchlands/tiles.py <scratch folder>

Reads the Elkhorn Ranchlands project in Drive without touching it (data.py beside this file builds it), fetches a
coarser 3DEP elevation for the land around it, and writes vectors.pmtiles (each feature with what a reader sees on
clicking it and the address of the record it comes from) and terrain.pmtiles into maps/elkhorn-ranchlands/.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import maptiles  # noqa: E402
from drive import REPO, gis  # noqa: E402

SRC = gis("Elkhorn Ranchlands")
OUT = os.path.join(REPO, "maps", "elkhorn-ranchlands")
scratch = sys.argv[1]
os.makedirs(scratch, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

gpkg = os.path.join(SRC, "Elkhorn Ranchlands.gpkg")
q = lambda cols, table: (gpkg, "SELECT {}, geom FROM {}".format(cols, table))
maptiles.vectors({
    "owners": q("owner", "owner_class"),
    "minerals": q("kind, status, record, case_id, acres_text, case_text, year, source", "minerals"),
    "park": q("name", "park"),
    "river": q("name", "river"),
    "ponds": q("name", "waterbodies"),
    "streams": q("name, kind", "streams"),
    "sections": q("section, trs", "sections"),
    "spacing_units": q("formation, acres, label, source", "spacing_units"),
    "allotments": q("allotment, label", "allotments"),
    "pastures": q("pasture, allotment, label", "pastures"),
    "rights_of_way": q("name, kind, year, holder, status, case_id, summary, source", "rights_of_way"),
    "roads_county": q("name, source", "roads_county"),
    "roads_fs": q("route, name, surface, maintenance, kind", "roads_fs"),
    "laterals": q("file_no, status", "laterals"),
    "gravel": q("name, legal, summary, source", "gravel_quarter"),
    "tracts": q("tract, title, phase, year, acres_text, legal, surface, minerals, burdens, record, source", "tracts"),
    "ranchlands": q("phase, year, label", "ranchlands"),
    "wells": q("file_no, status, kind, field, spud, state, legal, source", "wells"),
    "pads": q("wells, active, state, summary", "pads"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=8, maxzoom=14)

# 3DEP at about 60 m over the land around the project's 2 m elevation, so tilted views have ground past its edge.
coarse = maptiles.coarse((-104.08, 46.86, -103.01, 47.58), 26913, 57, scratch, "region-dem-elkhorn")
fine = os.path.join(scratch, "fine-dem.tif")
maptiles.feather(os.path.join(SRC, "Elevation 2m.tif"), coarse, fine, trim=5, cells=300)
n = maptiles.terrain([coarse, fine], os.path.join(OUT, "terrain.pmtiles"), scratch,
                     region=(-103.95, 46.95, -103.1, 47.5), core=(-103.82, 47.03, -103.28, 47.40),
                     region_maxzoom=11, core_maxzoom=14, minzoom=8)
print("terrain tiles:", n)
for f in ("vectors.pmtiles", "terrain.pmtiles"):
    print(f, round(os.path.getsize(os.path.join(OUT, f)) / 1e6, 1), "MB")
