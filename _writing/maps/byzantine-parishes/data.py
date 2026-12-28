"""Rebuild the Byzantine Catholic Parishes GeoPackage with what the map's lettering needs.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/byzantine-parishes/data.py <downloads folder> <out folder>

Reads the project's GeoPackage in Drive without touching it and writes a new one of the same name into the out
folder, to be checked and moved into the project: the parishes and the states as they are, each parish given the
county it stands in; the counties of the 50 states and the District of Columbia (the Census Bureau's 2025
cartographic boundary file, 1:500,000, downloaded once into the downloads folder), each with its count of parishes;
the cities of the parish records, each a point at the mean of its parishes with their count, those with the most parishes first;
and the eparchies of the two churches whose eparchies divide the country among them (Ruthenian and Ukrainian), each the
union of the states and counties its founding decree or its own policies give it (EPARCHIES below). The Melkite Eparchy
of Newton and the Romanian Eparchy of St. George in Canton each cover the whole country, so neither has a line to draw.
"""
import itertools
import os
import sqlite3
import sys
import urllib.request

import geopandas as gpd
import pandas as pd
import shapely

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drive import gis  # noqa: E402

COUNTIES = "https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_us_county_500k.zip"
NAME = "Byzantine Catholic Parishes.gpkg"

# Where each eparchy runs. The decrees are the apostolic constitutions printed in the Acta Apostolicae Sedis (AAS).
# Ruthenian: AAS 56 (1964) 488-490 divides Passaic from Pittsburgh, in Pennsylvania along the western borders of
# Tioga, Lycoming, Union, Mifflin, Juniata and Franklin counties; AAS 61 (1969) 607-608 gives Parma its states, and Ohio
# but for thirteen counties, Ashtabula down to Lawrence, which leave the four on the river beyond them (Jefferson,
# Belmont, Monroe, Washington) cut off from Parma, so all seventeen are Pittsburgh's, as its parishes in Jefferson County
# are; AAS 74 (1982) 259-260 gives Van Nuys, now Phoenix, thirteen states. Pittsburgh keeps the rest.
# Ukrainian: AAS 54 (1962) 493-495 gives Chicago everything west of Ohio, Kentucky, Tennessee and Mississippi; AAS 76
# (1984) 345-346 gives Parma its states and western Pennsylvania, which the eparchy's own policies
# (https://stjosaphateparchy.com/policies/) put at Potter, Clinton, Centre, Mifflin, Huntingdon and Fulton counties and all west of
# them; Stamford has New York and New England, and Philadelphia keeps the rest.
WESTERN_PA = """Allegheny Armstrong Beaver Bedford Blair Butler Cambria Cameron Centre Clarion Clearfield Clinton Crawford Elk Erie
    Fayette Forest Fulton Greene Huntingdon Indiana Jefferson Lawrence McKean Mercer Potter Somerset Venango Warren
    Washington Westmoreland""".split()                 # west of the 1963 line; the Ukrainian line takes in Mifflin too
EASTERN_OH = """Ashtabula Trumbull Mahoning Columbiana Carroll Harrison Guernsey Noble Morgan Athens Meigs Gallia Lawrence
    Jefferson Belmont Monroe Washington""".split()
EPARCHIES = [  # church, eparchy, the states it holds whole, (a state it shares, the counties it holds there or, with None, what is left), tint
    ("Ruthenian", "Archeparchy of Pittsburgh", "WV KY TN AL MS LA AR OK TX", {"PA": WESTERN_PA, "OH": EASTERN_OH}, 1),
    ("Ruthenian", "Eparchy of Passaic", "ME NH VT MA RI CT NY NJ DE DC MD VA NC SC GA FL", {"PA": None}, 2),
    ("Ruthenian", "Eparchy of Parma", "IN MI IL WI MN IA MO KS NE ND SD", {"OH": None}, 2),
    ("Ruthenian", "Eparchy of Phoenix", "MT WY NV CO NM AZ UT ID WA OR CA HI AK", {}, 3),
    ("Ukrainian", "Archeparchy of Philadelphia", "DC VA MD DE NJ", {"PA": None}, 1),
    ("Ukrainian", "Eparchy of Stamford", "NY CT RI MA VT NH ME", {}, 2),
    ("Ukrainian", "Eparchy of St. Josaphat in Parma", "OH MS WV KY TN AL GA NC SC FL", {"PA": WESTERN_PA + ["Mifflin"]}, 2),
    ("Ukrainian", "Eparchy of St. Nicholas in Chicago", "MI IN IL WI MN IA MO AR LA ND SD NE KS OK TX MT WY CO NM ID UT AZ NV WA OR CA AK HI", {}, 3),
]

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

# The eparchies: every county given to one eparchy of each church, then joined into one shape an eparchy.
parts = []
for church in ("Ruthenian", "Ukrainian"):
    held = counties[["NAME", "STUSPS", "geometry"]].assign(eparchy=None, tint=0)
    ours = [e for e in EPARCHIES if e[0] == church]
    for _, eparchy, whole, shared, tint in sorted(ours, key=lambda e: None in e[3].values()):      # what is left of a state goes last
        mine = held.STUSPS.isin(whole.split())
        for state, names in shared.items():
            there = held.STUSPS == state
            if names and len(set(names) - set(held.NAME[there])):
                sys.exit(f"{eparchy}: no such county in {state}: {set(names) - set(held.NAME[there])}")
            mine |= there & (held.NAME.isin(names) if names else held.eparchy.isna())
        if held.eparchy[mine].notna().any():
            sys.exit(f"{eparchy} takes in ground another {church} eparchy holds")
        held.loc[mine, ["eparchy", "tint"]] = eparchy, tint
    if held.eparchy.isna().any():
        sys.exit(f"no {church} eparchy holds {sorted(set(held.STUSPS[held.eparchy.isna()]))}")
    parts.append(held.dissolve(by="eparchy", as_index=False)[["eparchy", "tint", "geometry"]].assign(church=church))
eparchies = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=counties.crs)[["church", "eparchy", "tint", "geometry"]]
named = parishes.eparchy.str.replace(" (Ukrainian)", "")          # as a record names it, whatever its church (Phoenix has a Russian community)
eparchies["parishes"] = [int((named == e).sum()) for e in eparchies.eparchy]
# The lines between them, without the coast and the national border, which the states already draw.
between = gpd.GeoDataFrame([{"church": church, "geometry": shapely.line_merge(shapely.union_all(
    [shapely.intersection(a, b) for a, b in itertools.combinations(g.geometry.boundary, 2)]))}
    for church, g in eparchies.groupby("church")], crs=counties.crs)
between["geometry"] = [shapely.MultiLineString([x for x in shapely.get_parts(shapely.get_parts(g)) if x.geom_type == "LineString"]) for g in between.geometry]

# A parish the records give to one eparchy that stands in another's territory is worth a look, so each is named.
for church, g in eparchies.groupby("church"):
    stand = gpd.sjoin_nearest(parishes[named.isin(g.eparchy)].to_crs("EPSG:5070"), g[["eparchy", "geometry"]].to_crs("EPSG:5070"), rsuffix="ground")
    for p in stand[stand.eparchy_left.str.replace(" (Ukrainian)", "") != stand.eparchy_ground].itertuples():
        print(f"outside its eparchy: {p.name}, {p.city}, {p.state}: {p.eparchy_left} on the ground of the {p.eparchy_ground}")

for layer, g in (("parishes", parishes), ("states", states), ("counties", counties), ("cities", cities), ("eparchies", eparchies), ("eparchy_lines", between)):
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
described["eparchies"] = (
    "Eparchial boundaries: apostolic constitutions in the Acta Apostolicae Sedis, 1962 to 1984, and the policies of the Ukrainian Eparchy of St. Josaphat in Parma\n"
    "The territories of the four Ruthenian and four Ukrainian eparchies of the United States, joined from the counties layer of this "
    "file as the founding decrees describe them: Acta Apostolicae Sedis 54 (1962) 493-495, 56 (1964) 488-490, 61 (1969) 607-608, "
    "74 (1982) 259-260 and 76 (1984) 345-346 (https://www.vatican.va/archive/aas/index_it.htm), the Ukrainian line in Pennsylvania from the "
    "policies of the Eparchy of St. Josaphat in Parma (https://stjosaphateparchy.com/policies/), all read 2026-12-28; data.py in the map's folder "
    "holds the list of states and counties. `parishes` counts the parish records of each. The Melkite Eparchy of Newton and "
    "the Romanian Eparchy of St. George in Canton each cover the whole country and are not drawn.")
described["eparchy_lines"] = described["eparchies"].split("\n")[0] + (
    "\nMade from the eparchies layer of this file: for each church, the lines where two of its eparchies meet, without the coast and the national border.")
if "`county` is" not in described["parishes"]:
    described["parishes"] += (" `county` is the county or county equivalent each record's point stands in, from the "
                              "counties layer of this file.")
con = sqlite3.connect(dst)
for layer, text in described.items():
    con.execute("update gpkg_contents set description = ? where table_name = ?", (text, layer))
con.commit()
print(con.execute("pragma integrity_check").fetchone()[0], {t: n for t, n in ((t, con.execute(f'select count(*) from "{t}"').fetchone()[0])
                                                                           for t in ("parishes", "states", "counties", "cities", "eparchies", "eparchy_lines"))})
con.close()
