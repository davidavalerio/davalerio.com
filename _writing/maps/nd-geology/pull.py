"""North Dakota Geology: pull the North Dakota Geological Survey's surface geology and glacial linear features for the
whole state from the ND GIS Hub, as served.

    python3 pull.py <downloads folder>

Writes each page of 1,000 features as GeoJSON in WGS 84 (surface_geology-000.geojson, linear_features-000.geojson, ...),
one request at a time, 30 seconds apart; pages already saved are not asked for again, so a stopped run resumes.
"""
import json, sys, time, urllib.parse, urllib.request
from pathlib import Path

BASE = 'https://ndgishub.nd.gov/arcgis/rest/services/All_Geology/MapServer'
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
last = 0.0


def get(url):
    global last
    time.sleep(max(0, 30 - (time.time() - last)))
    last = time.time()
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.load(r)


for name, n in (('surface_geology', 2), ('linear_features', 1)):
    count = None
    page = 0
    while True:
        f = OUT / f'{name}-{page:03d}.geojson'
        if f.exists():
            got = len(json.loads(f.read_text())['features'])
        else:
            q = urllib.parse.urlencode({'where': '1=1', 'outFields': '*', 'outSR': 4326, 'orderByFields': 'OBJECTID',
                                        'resultOffset': page * 1000, 'resultRecordCount': 1000, 'f': 'geojson'})
            d = get(f'{BASE}/{n}/query?{q}')
            if 'features' not in d:
                sys.exit(f'{name} page {page}: {str(d)[:300]}')
            f.write_text(json.dumps(d))
            got = len(d['features'])
            print(name, page, got, flush=True)
        if got < 1000:
            break
        page += 1
