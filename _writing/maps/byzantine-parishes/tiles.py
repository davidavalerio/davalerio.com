"""Build the tiles for the Byzantine Catholic Parishes map.

Run on the mini from the repo root with QGIS's Python and its data paths:

    A=/Applications/QGIS-final-<version>.app/Contents
    PROJ_DATA=$A/Resources/qgis/proj GDAL_DATA=$A/Resources/qgis/gdal \
        $A/MacOS/python _writing/maps/byzantine-parishes/tiles.py <scratch folder>

Reads the Byzantine Catholic Parishes project in Drive without touching it and
writes vectors.pmtiles into maps/byzantine-parishes/: the parishes with what a
reader sees on clicking one, the state boundaries (the Census Bureau's 2025
cartographic boundary file of the states, 1:500,000), and the USGS coal fields of
the conterminous United States by rank (East 2013, Open-File Report 2012-1205,
kept in the project as Coal Fields.gpkg); beside it, the parish records for
download (parishes.csv and parishes.geojson).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import maptiles  # noqa: E402
from drive import REPO, gis  # noqa: E402

SRC = gis("Byzantine Catholic Parishes")
OUT = os.path.join(REPO, "maps", "byzantine-parishes")
scratch = sys.argv[1]
os.makedirs(scratch, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

gpkg = os.path.join(SRC, "Byzantine Catholic Parishes.gpkg")
maptiles.vectors({
    "parishes": (gpkg, 'SELECT name, city, state, "group" AS grp, eparchy, status, sunday_liturgy, geom FROM parishes'),
    "states": (gpkg, "SELECT geom FROM states"),
    "coal": (os.path.join(SRC, "Coal Fields.gpkg"), "SELECT rank, geom FROM coal_fields"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=2, maxzoom=10)
print("vectors.pmtiles", round(os.path.getsize(os.path.join(OUT, "vectors.pmtiles")) / 1e6, 1), "MB")

# The parish records, for readers to download under CC BY 4.0 with their sources credited (the map page links them
# through the definition's `data`): as CSV with longitude and latitude, and as GeoJSON.
import shutil  # noqa: E402

from osgeo import gdal  # noqa: E402

gdal.UseExceptions()
fields = ('name, city, state, jurisdiction, eparchy, "group", status, address, sunday_liturgy, phone, website, '
          'source_url, notes, location_source, last_verified')
made = {}
for name, fmt, opts in (("parishes.csv", "CSV", ["GEOMETRY=AS_XY"]), ("parishes.geojson", "GeoJSON", ["RFC7946=YES"])):
    made[name] = os.path.join(scratch, name)          # made in scratch, and only both finished replace the site's copies
    if os.path.exists(made[name]):
        os.remove(made[name])
    gdal.VectorTranslate(made[name], gpkg, format=fmt, dstSRS="EPSG:4326", layerName="parishes", layerCreationOptions=opts,
                         SQLStatement=f"SELECT {fields}, geom FROM parishes ORDER BY state, city, name")
with open(made["parishes.csv"], encoding="utf-8") as f:     # GDAL heads the coordinates X and Y; readers get lon and lat
    text = f.read()
with open(made["parishes.csv"], "w", encoding="utf-8") as f:
    f.write(text.replace("X,Y,", "lon,lat,", 1))
for name, path in made.items():
    shutil.copyfile(path, os.path.join(OUT, name))
print("parishes.csv and parishes.geojson written")
