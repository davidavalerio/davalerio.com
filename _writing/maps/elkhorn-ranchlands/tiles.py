"""Build the tiles for the Elkhorn Ranchlands map.

Run on the mini from the repo root with QGIS's Python and its data paths:

    A=/Applications/QGIS-final-<version>.app/Contents
    PROJ_DATA=$A/Resources/qgis/proj GDAL_DATA=$A/Resources/qgis/gdal \
        $A/MacOS/python _writing/maps/elkhorn-ranchlands/tiles.py <scratch folder>

Reads the Elkhorn Ranchlands project in Drive without touching it (data.py beside this file builds it), fetches a
coarser 3DEP elevation for the land around it, and writes vectors.pmtiles (each feature with what a reader sees on
clicking it and the address of the record it comes from) and terrain.pmtiles into maps/elkhorn-ranchlands/, and copies
the newest wall map and exhibit PDFs from the project beside them, so run it again after a print map is rebuilt.
"""
import os
import sys
import time
import urllib.request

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
coarse = os.path.join(scratch, "region-dem-elkhorn-nad83.tif")
if not os.path.exists(coarse):
    time.sleep(2)
    urllib.request.urlretrieve(
        "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
        "?bbox=570000,5190000,650000,5270000&bboxSR=26913&imageSR=26913&size=1400,1400"
        "&format=tiff&pixelType=F32&interpolation=RSP_BilinearInterpolation&f=image", coarse)
fine = os.path.join(scratch, "fine-dem.tif")
maptiles.feather(os.path.join(SRC, "Elevation 2m.tif"), coarse, fine, trim=5, cells=300)
n = maptiles.terrain([coarse, fine], os.path.join(OUT, "terrain.pmtiles"), scratch,
                     region=(-103.95, 46.95, -103.1, 47.5), core=(-103.68, 47.13, -103.4, 47.31),
                     region_maxzoom=11, core_maxzoom=14, minzoom=8)
print("terrain tiles:", n)
# The printed forms the page offers: the newest wall map and exhibit PDFs in the project, under the names the definition gives.
import glob  # noqa: E402
import shutil  # noqa: E402
for stem in ("Elkhorn-Ranchlands-Map", "Elkhorn-Ranchlands-Tract-Exhibit", "Elkhorn-Ranchlands-Gravel-Exhibit"):
    built = sorted(glob.glob(os.path.join(SRC, "????-??-??-" + stem + ".pdf")))
    if built:
        shutil.copyfile(built[-1], os.path.join(OUT, stem + ".pdf"))
        print(stem + ".pdf", "from", os.path.basename(built[-1]))
for f in ("vectors.pmtiles", "terrain.pmtiles"):
    print(f, round(os.path.getsize(os.path.join(OUT, f)) / 1e6, 1), "MB")
