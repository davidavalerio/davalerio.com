"""Build the tiles for the Byzantine Catholic Parishes map.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/byzantine-parishes/tiles.py <scratch folder>

Reads the Byzantine Catholic Parishes project in Drive without touching it and
writes into maps/byzantine-parishes/: vectors.pmtiles, holding the parishes with
what a reader sees on clicking one, the state boundaries and the county boundaries
(the Census Bureau's 2025 cartographic boundary files, 1:500,000), and the Ruthenian and
Ukrainian eparchies with the lines between them; names.json, the
names the map sets as text (the parish cities, those with the most parishes first,
then the counties that hold a parish, each with the least zoom it shows at); and
the parish records for download (parishes.csv and parishes.geojson).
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
# A click shows the parish's street address (its city and state where none is on record), and a link to its own
# website or, where it has none, to the directory listing its record came from.
maptiles.vectors({
    "parishes": (gpkg, """SELECT name, coalesce(nullif(address, ''), city || ', ' || state) AS place, county, "group" AS grp, eparchy,
                          status, sunday_liturgy, phone, website,
                          CASE WHEN coalesce(website, '') = '' THEN source_url END AS listing, geom FROM parishes"""),
    "states": (gpkg, "SELECT geom FROM states"),
    "counties": (gpkg, "SELECT geom FROM counties"),
    "eparchies": (gpkg, "SELECT church, eparchy, geom FROM eparchies"),
    "eparchy_lines": (gpkg, "SELECT church, geom FROM eparchy_lines"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=2, maxzoom=10)
print("vectors.pmtiles", round(os.path.getsize(os.path.join(OUT, "vectors.pmtiles")) / 1e6, 1), "MB")

# The parish records, for readers to download under CC BY 4.0 with their sources credited (the map page links them
# through the definition's `data`): as CSV with longitude and latitude, and as GeoJSON.
import shutil  # noqa: E402

import geopandas as gpd  # noqa: E402

fields = ('name, city, county, state, jurisdiction, eparchy, "group", status, address, sunday_liturgy, phone, website, '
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

# The names the map sets as text, in the order they claim their room: [text, longitude, latitude, kind, least zoom].
# The country shows the cities with three parishes or more, and closer views the rest, then the counties.
import json  # noqa: E402

read = lambda sql: gpd.read_file(gpkg, sql=sql, engine="pyogrio", IMMUTABLE="YES", NOLOCK="YES").to_crs("EPSG:4326")  # noqa: E731
cities = read("SELECT city, parishes, geom FROM cities ORDER BY parishes DESC, city, state")
counties = read("SELECT NAME, parishes, geom FROM counties WHERE parishes > 0 ORDER BY parishes DESC, NAME, STUSPS")
inside = counties.geometry.representative_point()
names = [[r.city, round(r.geometry.x, 4), round(r.geometry.y, 4), "city", 0 if r.parishes >= 3 else 5 if r.parishes == 2 else 6.2]
         for r in cities.itertuples()]
names += [[r.NAME, round(p.x, 4), round(p.y, 4), "county", 7.2] for r, p in zip(counties.itertuples(), inside)]
with open(os.path.join(OUT, "names.json"), "w", encoding="utf-8") as f:
    json.dump(names, f, ensure_ascii=False, separators=(",", ":"))
print("names.json written,", len(names), "names")
