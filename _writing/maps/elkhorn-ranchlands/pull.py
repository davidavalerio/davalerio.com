"""Elkhorn Ranchlands: pull the published base data into a downloads folder, as received.

    python3 pull.py <downloads folder>

From the North Dakota Department of Mineral Resources, Oil and Gas Division (gis.dmr.nd.gov, files rewritten nightly):
wells, horizontal well paths, drilling spacing units and the section grid, as shapefiles. From the USGS: the National
Hydrography Dataset staged GeoPackages of subbasins 10110203 and 10110205 (published 2023-12-17) and the Geographic Names
file for North Dakota. From the Census Bureau: the 2025 county and place boundary files and the TIGER/Line 2025 roads, for
the wall map's locator. The elevation is
read by fetch_dem.py. The Forest Service, BLM and county road layers come from the Western North Dakota Land Status
and Open Data projects in Drive, pulled 2026-11-22 and 2026-11-20. Files already there are skipped; the state server
gets one request at a time, half a minute apart, and a refusal stops the run.
"""
import sys, time, urllib.request
from pathlib import Path

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
DMR = 'https://gis.dmr.nd.gov/downloads/oilgas/shapefile/'
NHD = 'https://prd-tnm.s3.amazonaws.com/StagedProducts/Hydrography/NHD/HU8/GPKG/'
FILES = [(DMR + f'{f}.zip', 32) for f in ('OGD_Wells', 'OGD_Horizontals_Line', 'OGD_DrillingSpacingUnits', 'Sections')]
FILES += [(NHD + f'NHD_H_{u}_HU8_GPKG.zip', 5) for u in ('10110203', '10110205')]
FILES += [('https://prd-tnm.s3.amazonaws.com/StagedProducts/GeographicNames/DomesticNames/DomesticNames_ND_Text.zip', 5)]
FILES += [(f'https://www2.census.gov/geo/tiger/GENZ2025/shp/{f}.zip', 5) for f in ('cb_2025_us_county_500k', 'cb_2025_38_place_500k')]
FILES += [('https://www2.census.gov/geo/tiger/TIGER2025/PRISECROADS/tl_2025_38_prisecroads.zip', 5)]

for url, pause in FILES:
    dest = OUT / url.rsplit('/', 1)[1]
    if dest.exists():
        continue
    tmp = dest.with_suffix(dest.suffix + '.part')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, 'wb') as f:
        f.write(r.read())
    if tmp.read_bytes()[:200].lstrip().lower().startswith((b'<html', b'<!doc')):      # the server's refusal page, not the file
        tmp.unlink()
        sys.exit(f'{dest.name}: refused by the server; run again later')
    tmp.rename(dest)
    print(dest.name, round(dest.stat().st_size / 1e6, 1), 'MB', flush=True)
    time.sleep(pause)
