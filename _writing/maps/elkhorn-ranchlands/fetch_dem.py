"""Elkhorn Ranchlands: read the area's elevation from the USGS 1-meter tiles into a downloads folder.

    uv run --project _writing/print python _writing/maps/elkhorn-ranchlands/fetch_dem.py <downloads folder>

Four tiles of the USGS 3DEP 1-meter DEM (project ND_SouthWest_2021_D21, published 2023-06-13) cover the map, each
10 km square in UTM zone 13N. Each is read over the network at 2 m (the mean of its 1 m cells, which is what a
36 x 24 inch sheet at 1:25,000 prints at 350 dpi) and saved as <tile>-2m.tif. Tiles already there are skipped.
"""
import sys, time
from pathlib import Path

import rasterio
from rasterio.enums import Resampling

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
BASE = 'https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/ND_SouthWest_2021_D21/TIFF/'
TILES = ['USGS_1M_13_x60y523_ND_SouthWest_2021_D21', 'USGS_1M_13_x60y524_ND_SouthWest_2021_D21',
         'USGS_1M_13_x61y523_ND_SouthWest_2021_D21', 'USGS_1M_13_x61y524_ND_SouthWest_2021_D21']

for t in TILES:
    dest = OUT / f'{t}-2m.tif'
    if dest.exists():
        continue
    with rasterio.open(f'/vsicurl/{BASE}{t}.tif') as src:
        h, w = src.height // 2, src.width // 2
        z = src.read(1, out_shape=(h, w), resampling=Resampling.average)
        prof = src.profile
        prof.update(height=h, width=w, transform=src.transform * src.transform.scale(src.width / w, src.height / h),
                    compress='deflate', predictor=3, tiled=True, blockxsize=512, blockysize=512, BIGTIFF='NO')
        prof.pop('photometric', None)
    tmp = dest.with_suffix('.part')
    with rasterio.open(tmp, 'w', **prof) as dst:
        dst.write(z, 1)
    tmp.rename(dest)
    print(dest.name, z.shape, round(dest.stat().st_size / 1e6), 'MB', flush=True)
    time.sleep(5)
