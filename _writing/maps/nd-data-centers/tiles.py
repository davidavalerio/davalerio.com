"""Build the tiles for the map of North Dakota's data centers.

Run on the mini from the repo root with QGIS's Python and its data paths:

    A=/Applications/QGIS-final-<version>.app/Contents
    PROJ_DATA=$A/Resources/qgis/proj GDAL_DATA=$A/Resources/qgis/gdal \
        $A/MacOS/python _writing/maps/nd-data-centers/tiles.py <scratch folder>

Reads the North Dakota Data Centers project in Drive without touching it and writes vectors.pmtiles into
maps/nd-data-centers/: the data centers with what a reader sees on clicking one,
highways, reservations, the state outline, counties (with their data center actions) and towns; beside it, the
research tables for download (data-centers.csv, moratoria.csv, and data-centers.geojson of the sites placed).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import maptiles  # noqa: E402
from drive import REPO, gis  # noqa: E402

SRC = gis("North Dakota Data Centers")
OUT = os.path.join(REPO, "maps", "nd-data-centers")
scratch = sys.argv[1]
os.makedirs(scratch, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

gpkg = os.path.join(SRC, "North Dakota Data Centers.gpkg")
maptiles.vectors({
    "sites": (gpkg, "SELECT name, label, operator, workload, status, status_text, expanding, mw_text, years, place, note, source_url, geom FROM data_centers"),
    "highways": (gpkg, "SELECT name, kind, geom FROM highways"),
    "reservations": (gpkg, "SELECT name, geom FROM reservations"),
    "counties": (gpkg, "SELECT name, moratorium, geom FROM counties"),
    "state": (gpkg, "SELECT geom FROM study_area"),
    "towns": (gpkg, "SELECT name, pop2020, moratorium, geom FROM towns"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=4, maxzoom=12)
print("vectors.pmtiles", round(os.path.getsize(os.path.join(OUT, "vectors.pmtiles")) / 1e6, 1), "MB")

# The research behind the map, for readers to download under CC BY 4.0 (the map page links them through the
# definition's `data`): the two tables as compiled, and as GeoJSON the sites the map places (not those marked unplaced).
import shutil  # noqa: E402

import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402

shutil.copyfile(os.path.join(SRC, "Data Centers.csv"), os.path.join(OUT, "data-centers.csv"))
shutil.copyfile(os.path.join(SRC, "Moratoria.csv"), os.path.join(OUT, "moratoria.csv"))
rows = pd.read_csv(os.path.join(SRC, "Data Centers.csv"), dtype=str, keep_default_na=False, encoding="utf-8")
placed = rows[(rows["lat"] != "") & (rows["lon"] != "") & (rows["precision"] != "unplaced")]
sites = gpd.GeoDataFrame(placed.drop(columns=["lat", "lon"]), crs="EPSG:4326",
                         geometry=gpd.points_from_xy(placed["lon"].astype(float), placed["lat"].astype(float)))
with open(os.path.join(OUT, "data-centers.geojson"), "w", encoding="utf-8") as f:
    f.write(sites.to_json(drop_id=True, ensure_ascii=False, indent=1) + "\n")
print("data-centers.geojson", len(sites), "of", len(rows), "sites placed")
