"""Build the tiles for the Byzantine Catholic Parishes map.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/byzantine-parishes/tiles.py <scratch folder>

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

import geopandas as gpd  # noqa: E402

fields = ('name, city, state, jurisdiction, eparchy, "group", status, address, sunday_liturgy, phone, website, '
          'source_url, notes, location_source, last_verified')
records = gpd.read_file(gpkg, sql=f"SELECT {fields}, geom FROM parishes ORDER BY state, city, name", engine="pyogrio",
                        IMMUTABLE="YES", NOLOCK="YES").to_crs("EPSG:4326")
made = {name: os.path.join(scratch, name) for name in ("parishes.csv", "parishes.geojson")}
for path in made.values():                            # made in scratch, and only both finished replace the site's copies
    if os.path.exists(path):
        os.remove(path)
table = records.drop(columns="geometry")
table.insert(0, "lat", records.geometry.y)
table.insert(0, "lon", records.geometry.x)
table.to_csv(made["parishes.csv"], index=False, encoding="utf-8")
records.to_file(made["parishes.geojson"], driver="GeoJSON", engine="pyogrio", layer="parishes", RFC7946="YES")
for name, path in made.items():
    shutil.copyfile(path, os.path.join(OUT, name))
print("parishes.csv and parishes.geojson written")
