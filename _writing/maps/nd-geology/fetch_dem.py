"""North Dakota Geology: read each USGS 3DEP 1/3 arc-second tile over North Dakota from its own overviews at an eighth
of its resolution (about 80 m), the newest dated version of each, found by listing the tile's folder in the staged products.

    uv run --project ~/Projects/davalerio.com/_writing/print python fetch_dem.py <downloads folder>

Writes USGS_13_<tile>_<date>_eighth.tif into the downloads folder, as data.py expects; tiles already there are skipped.
"""
import re, sys, time, urllib.request
from pathlib import Path

import rasterio
from rasterio.enums import Resampling

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
S3, PREFIX = 'https://prd-tnm.s3.amazonaws.com/', 'StagedProducts/Elevation/13/TIFF/historical/'
for lat in range(46, 50):
    for lon in range(97, 106):
        tile = f'n{lat}w{lon:03d}'
        if list(OUT.glob(f'USGS_13_{tile}_*_eighth.tif')):
            continue
        listing = urllib.request.urlopen(f'{S3}?list-type=2&prefix={PREFIX}{tile}/', timeout=60).read().decode()
        keys = sorted(re.findall(r'<Key>([^<]*_(\d{8})\.tif)</Key>', listing), key=lambda k: k[1])
        time.sleep(2)
        if not keys:
            print(tile, 'no tile'); continue
        key, date = keys[-1]
        url = S3 + key
        with rasterio.open('/vsicurl/' + url) as s:
            h, w = s.height // 8, s.width // 8
            a = s.read(1, out_shape=(h, w), resampling=Resampling.average, masked=True)
            prof = dict(driver='GTiff', dtype='float32', width=w, height=h, count=1, crs=s.crs, nodata=-999999.0, compress='deflate', predictor=3,
                        transform=s.transform * s.transform.scale(s.width / w, s.height / h))
        with rasterio.open(OUT / f'USGS_13_{tile}_{date}_eighth.tif', 'w', **prof) as o:
            o.write(a.filled(-999999.0).astype('float32'), 1)
        print(tile, date, w, h, flush=True)
        time.sleep(2)
