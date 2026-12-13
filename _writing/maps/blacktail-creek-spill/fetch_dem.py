"""The Blacktail Creek Spill: read the area's elevation from the USGS 1/3 arc-second tile into a downloads folder.

    uv run --project _writing/print python _writing/maps/blacktail-creek-spill/fetch_dem.py <downloads folder>

One tile of the USGS 3DEP 1/3 arc-second seamless DEM covers the map: n49w104, its newest file
USGS_13_n49w104_20260722.tif (published 2026-07-29). Only the map's window is read over the network, as received.
"""
import sys
from pathlib import Path

import rasterio
from rasterio.windows import from_bounds

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
URL = 'https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/historical/n49w104/USGS_13_n49w104_20260722.tif'
BOX = (-103.86, 48.07, -103.36, 48.55)          # west, south, east, north
dest = OUT / 'USGS_13_n49w104_20260722-window.tif'
if not dest.exists():
    with rasterio.open('/vsicurl/' + URL) as src:
        w = from_bounds(*BOX, transform=src.transform).round_offsets().round_lengths()
        z = src.read(1, window=w)
        prof = src.profile
        prof.update(height=z.shape[0], width=z.shape[1], transform=src.window_transform(w), compress='deflate',
                    predictor=3, tiled=True, blockxsize=512, blockysize=512)
    with rasterio.open(dest, 'w', **prof) as dst:
        dst.write(z, 1)
    print(dest.name, z.shape, round(dest.stat().st_size / 1e6), 'MB')
