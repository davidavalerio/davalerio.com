"""Build the tiles for the map of North Dakota's data centers.

Run on the mini from the repo root with QGIS's Python and its data paths:

    A=/Applications/QGIS-final-<version>.app/Contents
    PROJ_DATA=$A/Resources/qgis/proj GDAL_DATA=$A/Resources/qgis/gdal \
        $A/MacOS/python _writing/maps/nd-data-centers.py <scratch folder>

Reads the North Dakota Data Centers project in Drive without touching it and writes vectors.pmtiles into
maps/nd-data-centers/: the data centers with what a reader sees on clicking one, the transmission lines, rivers
and lakes, highways, reservations, the state outline, counties (with their data center actions), towns and power plants. The relief
is the geology map's terrain.pmtiles, made from the same 100 m elevation, which the definition names.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maptiles  # noqa: E402

SRC = os.path.expanduser("~/My Drive (david@davalerio.com)/1-Practice/GIS/North Dakota Data Centers")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "maps", "nd-data-centers")
scratch = sys.argv[1]
os.makedirs(scratch, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

gpkg = os.path.join(SRC, "North Dakota Data Centers.gpkg")
maptiles.vectors({
    "sites": (gpkg, "SELECT name, label, operator, workload, status, status_text, expanding, mw_text, years, place, note, source_url, geom FROM data_centers"),
    "transmission": (gpkg, 'SELECT name, kv, "class" AS cls, geom FROM transmission'),
    "rivers": (gpkg, "SELECT name, geom FROM rivers"),
    "lakes": (gpkg, "SELECT name, geom FROM lakes"),
    "highways": (gpkg, "SELECT name, kind, geom FROM highways"),
    "reservations": (gpkg, "SELECT name, geom FROM reservations"),
    "counties": (gpkg, "SELECT name, moratorium, geom FROM counties"),
    "state": (gpkg, "SELECT geom FROM study_area"),
    "towns": (gpkg, "SELECT name, pop2020, moratorium, geom FROM towns"),
    "plants": (gpkg, "SELECT name, operator, fuel, mw, geom FROM power_plants"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=4, maxzoom=12)
print("vectors.pmtiles", round(os.path.getsize(os.path.join(OUT, "vectors.pmtiles")) / 1e6, 1), "MB")
