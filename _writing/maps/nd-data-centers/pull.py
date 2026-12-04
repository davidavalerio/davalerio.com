"""North Dakota Data Centers: pull the published base data into a downloads folder, as received.

    python3 pull.py <downloads folder>

Census Bureau 2025 cartographic boundary files (states, counties, North Dakota places, American Indian areas), the
TIGER/Line 2025 North Dakota primary and secondary roads and the 2020 Census redistricting file for town populations. Files already there are skipped; a pause between requests, and a refusal stops the run.
"""
import sys, time, urllib.request
from pathlib import Path

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
C = 'https://www2.census.gov/geo/tiger/'
FILES = [C + f'GENZ2025/shp/{f}.zip' for f in ('cb_2025_us_state_500k', 'cb_2025_us_county_500k', 'cb_2025_38_place_500k', 'cb_2025_us_aiannh_500k')]
FILES += [C + 'TIGER2025/PRISECROADS/tl_2025_38_prisecroads.zip',
          'https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/North_Dakota/nd2020.pl.zip']

for url in FILES:
    dest = OUT / url.rsplit('/', 1)[1]
    if dest.exists():
        continue
    tmp = dest.with_suffix(dest.suffix + '.part')
    urllib.request.urlretrieve(url, tmp)
    if tmp.read_bytes()[:200].lstrip().lower().startswith(b'<html'):      # the server's refusal page, not the file
        tmp.unlink()
        sys.exit(f'{dest.name}: refused by the server; run again later')
    tmp.rename(dest)
    print(dest.name, round(dest.stat().st_size / 1e6, 1), 'MB', flush=True)
    time.sleep(5)
