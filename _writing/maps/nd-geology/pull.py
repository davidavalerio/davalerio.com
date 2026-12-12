"""North Dakota Geology: pull the North Dakota Geological Survey's surface geology and glacial linear features for the
whole state from the ND GIS Hub, as served.

    uv run --project ~/Projects/davalerio.com/_writing/print python pull.py <downloads folder>

Writes surface_geology.geojson and linear_features.geojson in WGS 84, read page by page with esridump (arcgis.py
beside the maps), one request at a time, 30 seconds apart; a layer already saved is not asked for again.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from arcgis import pull  # noqa: E402

BASE = 'https://ndgishub.nd.gov/arcgis/rest/services/All_Geology/MapServer'
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)

for name, n in (('surface_geology', 2), ('linear_features', 1)):
    print(name, pull(f'{BASE}/{n}', OUT / f'{name}.geojson', pause=30), flush=True)
