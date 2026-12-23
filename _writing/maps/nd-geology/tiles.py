"""Build the tiles for the Geologic Map of North Dakota.

Run on the mini from the repo root under the print engine's Python:

    uv run --project _writing/print python _writing/maps/nd-geology/tiles.py <scratch folder>

Reads the North Dakota Geology project in Drive without touching it and
writes vectors.pmtiles (the units, each with its legend wording, the glacial
features, counties and towns), names.json (the towns' names, which the map sets as text) and terrain.pmtiles (its 100 m
elevation, faded into a coarser download around it) into maps/nd-geology/. UNITS is the print map's legend, so
the web map and the print say the same thing.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import maptiles  # noqa: E402
from drive import REPO, gis  # noqa: E402

SRC = gis("North Dakota Geology")
OUT = os.path.join(REPO, "maps", "nd-geology")
scratch = sys.argv[1]
os.makedirs(scratch, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

UNITS = {
    "Qor": "River sediment: overbank clay and sand over channel sand", "Qod": "Windblown sand in dunes",
    "Qol": "Windblown silt", "Qop": "Pond sediment in ephemeral ponds", "ls": "Landslide deposits",
    "Qccg": "Collapsed glacial sediment, gently undulating", "Qccu": "Collapsed glacial sediment, undulating",
    "Qccr": "Collapsed glacial sediment, rolling", "Qcch": "Collapsed glacial sediment, hilly",
    "Qcdc": "Collapsed sediment draped over older topography", "Qcdg": "Draped over older glacial topography",
    "Qcdn": "Draped over nonglacial topography", "Qcm": "On subglacially molded ridges and grooves",
    "Qct": "On glacial thrust masses", "Qcer": "Eroded by meltwater rivers", "Qces": "Eroded by slopewash on valley sides",
    "Qcew": "Eroded by waves", "Qcs": "Shoreline sediment: beach-ridge complexes", "Qcoh": "Ice-walled-lake and collapsed lake sediment", "Qcof": "Proglacial-lake sediment",
    "Qcoe": "Eroded lake sediment on valley sides", "Qcrf": "River sediment of outwash plains and terraces",
    "Qcrh": "Collapsed river sediment", "QTu": "Terrace, fan and pediment sediment, undivided",
    "QTou": "Windblown and older sand, undivided", "Tm": "Sandstone and limestone, Oligocene to Pliocene",
    "Tw": "White River Group, Oligocene", "Tg": "Golden Valley Formation, Paleocene–Eocene",
    "Ts": "Sentinel Butte Formation, Paleocene", "Tb": "Bullion Creek Formation, Paleocene",
    "Tp": "Slope Formation, Paleocene", "Tc": "Cannonball Formation, Paleocene, marine",
    "Tl": "Ludlow Formation, Paleocene", "Kh": "Hell Creek Formation", "Kf": "Fox Hills Formation, marine",
    "Kp": "Pierre Formation, marine shale", "Kn": "Niobrara and Carlile Formations, marine shale",
    "SP": "Not described in the survey's data", "water": "Water",
}
label = "CASE Abbreviation " + " ".join("WHEN '{}' THEN '{}'".format(k, v.replace("'", "''")) for k, v in UNITS.items()) + " END"

gpkg = os.path.join(SRC, "North Dakota Geology.gpkg")
maptiles.vectors({
    "units": (gpkg, "SELECT Abbreviation AS abbr, {} AS label, geom FROM surface_geology".format(label)),
    "glacial": (gpkg, "SELECT FEATURE1 AS kind, FEATURE2 AS certainty, geom FROM linear_features"),
    "counties": (gpkg, "SELECT geom FROM counties"),
    "towns": (gpkg, "SELECT name, pop2020, geom FROM towns"),
}, os.path.join(OUT, "vectors.pmtiles"), scratch, minzoom=4, maxzoom=11)

# The towns' names, in the order they claim their room, the largest first: [text, longitude, latitude, kind, least
# zoom]. Closer than the whole state every town is named; the largest are labels of the definition's own.
import json  # noqa: E402

import geopandas as gpd  # noqa: E402

towns = gpd.read_file(gpkg, sql="SELECT name, geom FROM towns ORDER BY pop2020 DESC, name", engine="pyogrio",
                      IMMUTABLE="YES", NOLOCK="YES").to_crs("EPSG:4326")
with open(os.path.join(OUT, "names.json"), "w", encoding="utf-8") as f:
    json.dump([[r.name, round(r.geometry.x, 4), round(r.geometry.y, 4), "city", 7.1] for r in towns.itertuples(index=False)],
              f, ensure_ascii=False, separators=(",", ":"))
print("names.json written,", len(towns), "names")

# 3DEP at about 600 m over the map's bounds, so the relief runs on past the project's own
# elevation instead of ending at a cliff, and the project's 100 m faded into it.
coarse = maptiles.coarse((-106.9, 44.3, -93.7, 50.6), 32614, 600, scratch, "region-dem-nd-geology")
fine = os.path.join(scratch, "project-dem.tif")
maptiles.feather(os.path.join(SRC, "Elevation.tif"), coarse, fine, trim=5, cells=40)
n = maptiles.terrain([coarse, fine], os.path.join(OUT, "terrain.pmtiles"), scratch,
                     region=(-106.5, 44.6, -94.1, 50.3), core=(-104.7, 45.6, -96.2, 49.3),
                     region_maxzoom=8, core_maxzoom=10, minzoom=4)
print("terrain tiles:", n)
for f in ("vectors.pmtiles", "terrain.pmtiles"):
    print(f, round(os.path.getsize(os.path.join(OUT, f)) / 1e6, 1), "MB")
