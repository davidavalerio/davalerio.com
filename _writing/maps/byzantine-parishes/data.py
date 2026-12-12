"""Rebuild the Byzantine Catholic Parishes GeoPackage with what the map's lettering needs.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/byzantine-parishes/data.py <downloads folder> <out folder>

Reads the project's GeoPackage in Drive without touching it and writes a new one of the same name into the out
folder, to be checked and moved into the project: the parishes and the states as they are, each parish given the
county it stands in; the counties of the 50 states and the District of Columbia (the Census Bureau's 2025
cartographic boundary file, 1:500,000, downloaded once into the downloads folder), each with its count of parishes;
and the cities of the parish records, each a point at the mean of its parishes with their count, those with the most parishes first.
"""
import os
import sqlite3
import sys
import urllib.request

import geopandas as gpd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drive import gis  # noqa: E402

COUNTIES = "https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_us_county_500k.zip"
NAME = "Byzantine Catholic Parishes.gpkg"
downloads, out = sys.argv[1], sys.argv[2]
os.makedirs(downloads, exist_ok=True)
os.makedirs(out, exist_ok=True)
src, dst = gis("Byzantine Catholic Parishes", NAME), os.path.join(out, NAME)
if os.path.exists(dst) and os.path.samefile(src, dst):
    sys.exit("the out folder is the project itself: build somewhere else, check the file, then move it in")
if os.path.exists(dst):
    os.remove(dst)

zipped = os.path.join(downloads, os.path.basename(COUNTIES))
if not os.path.exists(zipped):
    urllib.request.urlretrieve(COUNTIES, zipped)


def read(layer):
    return gpd.read_file(src, layer=layer, engine="pyogrio", IMMUTABLE="YES", NOLOCK="YES")


con = sqlite3.connect(f"file:{src}?immutable=1", uri=True)
described = dict(con.execute("select table_name, description from gpkg_contents"))
con.close()

states, parishes = read("states"), read("parishes")
parishes = parishes.drop(columns=[c for c in ("county",) if c in parishes.columns])
counties = gpd.read_file(zipped, engine="pyogrio")[["GEOID", "NAME", "NAMELSAD", "STUSPS", "geometry"]]
counties = counties[counties.STUSPS.isin(set(states.STUSPS))].to_crs("EPSG:4326").reset_index(drop=True)

# The county each parish stands in: the one that holds its point, or the nearest for a point the generalized
# shoreline leaves just outside.
near = gpd.sjoin_nearest(parishes[["geometry"]].to_crs("EPSG:5070"), counties[["GEOID", "NAMELSAD", "geometry"]].to_crs("EPSG:5070"))
near = near[~near.index.duplicated()]
parishes["county"] = near.NAMELSAD.reindex(parishes.index)
counties["parishes"] = counties.GEOID.map(near.GEOID.value_counts()).fillna(0).astype(int)

# The cities of the records: one point a city, at the mean of its parishes, with how many it has.
at = parishes.assign(x=parishes.geometry.x, y=parishes.geometry.y).groupby(["city", "state"], as_index=False).agg(
    x=("x", "mean"), y=("y", "mean"), parishes=("name", "size"))
cities = gpd.GeoDataFrame({"key": at.city + ", " + at.state, "city": at.city, "state": at.state, "parishes": at.parishes},
                          geometry=gpd.points_from_xy(at.x, at.y), crs=parishes.crs)
cities = cities.sort_values(["parishes", "key"], ascending=[False, True]).reset_index(drop=True)   # the order their names are placed in

for layer, g in (("parishes", parishes), ("states", states), ("counties", counties), ("cities", cities)):
    g.to_file(dst, layer=layer, driver="GPKG", engine="pyogrio")

described["counties"] = (
    "County boundaries: U.S. Census Bureau, 2025 Cartographic Boundary Files, Counties, 1:500,000\n"
    "U.S. Census Bureau, 2025 Cartographic Boundary File, Counties, 1:500,000 (cb_2025_us_county_500k, " + COUNTIES + "), "
    "the counties and county equivalents of the 50 states and the District of Columbia, downloaded 2026-12-12; "
    "`parishes` counts the parish records standing in each.")
described["cities"] = (
    "Parish cities: the cities named in the parish records\n"
    "Made from the parishes layer of this file: one point for each city and state the records name, at the mean of "
    "its parishes' locations, with their count.")
described["parishes"] += (" `county` is the county or county equivalent each record's point stands in, from the "
                          "counties layer of this file.")
con = sqlite3.connect(dst)
for layer, text in described.items():
    con.execute("update gpkg_contents set description = ? where table_name = ?", (text, layer))
con.commit()
print(con.execute("pragma integrity_check").fetchone()[0], {t: n for t, n in ((t, con.execute(f'select count(*) from "{t}"').fetchone()[0])
                                                                           for t in ("parishes", "states", "counties", "cities"))})
con.close()
