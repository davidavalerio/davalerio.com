"""The Blacktail Creek Spill: the ground at the spill site from the USGS 1 m LiDAR elevation.

    uv run --project _writing/print python _writing/maps/blacktail-creek-spill/lidar.py <out folder>

Four 10 km tiles of the USGS 3DEP 1 m DEM meet near the rupture (survey ND_3DEPProcessing_D22, published 2024-10-24,
its LiDAR flown between 2016-11-14 and 2021-04-29, so it shows the ground after the works of 2015). Only the site's
window is read from each over the network; they are joined at 1 m, as published (NAD 83, UTM zone 13N), and written
into the out folder (never into Drive) as Elevation 1m.tif, with the citation in its description.
"""
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.windows import from_bounds

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from drive import pulled  # noqa: E402

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
BASE = 'https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/ND_3DEPProcessing_D22/TIFF/'
TILES = ['x59y536', 'x59y537', 'x60y536', 'x60y537']
BOX = (599200, 5358700, 605200, 5363300)          # west, south, east, north, in the tiles' UTM zone 13N
parts = []
for t in TILES:
    name = f'USGS_1M_13_{t}_ND_3DEPProcessing_D22'
    part = OUT / f'{name}-window.tif'
    if not part.exists():
        with rasterio.open('/vsicurl/' + BASE + name + '.tif') as src:
            b = (max(BOX[0], src.bounds.left), max(BOX[1], src.bounds.bottom), min(BOX[2], src.bounds.right), min(BOX[3], src.bounds.top))
            w = from_bounds(*b, transform=src.transform).round_offsets().round_lengths()
            z = src.read(1, window=w)
            prof = src.profile
            prof.update(height=z.shape[0], width=z.shape[1], transform=src.window_transform(w), compress='deflate', predictor=3,
                        tiled=True, blockxsize=512, blockysize=512)
        with rasterio.open(part, 'w', **prof) as dst:
            dst.write(z, 1)
        print(part.name, z.shape, flush=True)
    parts.append(rasterio.open(part))
z, transform = merge(parts, bounds=BOX, res=1, nodata=parts[0].nodata)
z = z[0]
assert not np.any(z == parts[0].nodata), 'the four windows leave a gap'
prof = parts[0].profile
prof.update(height=z.shape[0], width=z.shape[1], transform=transform)
with rasterio.open(OUT / 'Elevation 1m.tif', 'w', **prof) as dst:
    dst.write(z, 1)
    dst.update_tags(TIFFTAG_IMAGEDESCRIPTION='Elevation: USGS 3DEP 1 m LiDAR, survey ND_3DEPProcessing_D22, published 2024-10-24\n'
                    'U.S. Geological Survey, 3D Elevation Program, 1 meter DEM, tiles x59y536, x59y537, x60y536 and x60y537 of project '
                    'ND_3DEPProcessing_D22, published 2024-10-24, from LiDAR flown 2016-11-14 to 2021-04-29. ' + BASE + ' . NAD 83, UTM zone 13N. '
                    f'Pulled {pulled(*(p.name for p in parts))}.')
print('Elevation 1m.tif', z.shape, f'{z.min():.1f} to {z.max():.1f} m')
