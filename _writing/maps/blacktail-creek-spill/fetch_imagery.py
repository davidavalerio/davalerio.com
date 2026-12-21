"""The Blacktail Creek Spill: read the dated imagery of the creek into a downloads folder.

    uv run --project _writing/print python _writing/maps/blacktail-creek-spill/fetch_imagery.py <downloads folder>

One aerial photograph for each year the creek was flown, over the 10 km square around the
creek, each saved as <downloads>/imagery/<date> <source>.tif in UTM zone 13N, with its citation in its
description. The scenes are named below by the identifiers their publishers gave them and read from Microsoft's
Planetary Computer, which holds the publishers' files and serves a window of one over the network; only the
square is read.

  NAIP     USDA Farm Service Agency, National Agriculture Imagery Program: aerial photographs, four quarter
           quadrangles to a date (two dates in 2015), natural color, read at 1.5 m (flown at 1 m, 0.6 m or 0.3 m)

Pictures already there are skipped.
"""
import json, sys, time, urllib.request
from datetime import date as day
from pathlib import Path

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.transform import from_origin
from rasterio.windows import from_bounds

OUT = Path(sys.argv[1]) / 'imagery'; OUT.mkdir(parents=True, exist_ok=True)
CRS, PULLED = 'EPSG:26913', day.today().isoformat()          # a picture is cited as it is read
BOX = (-103.69, 48.35, -103.555, 48.44)                      # west, south, east, north
W, S, E, N = (round(v / 30) * 30 for v in transform_bounds('EPSG:4326', CRS, *BOX))
STAC = 'https://planetarycomputer.microsoft.com/api/stac/v1/collections/{}/items/{}'
QUADS = ['4810335_se', '4810336_sw', '4810343_ne', '4810344_nw']

# date of the picture: (source, the scenes)
NAIP = {
    '2014-08-14': ['nd_m_{}_13_1_20140814_20140922'.format(q) for q in QUADS],
    '2015-10-12': ['nd_m_4810335_se_13_1_20151012_20151221', 'nd_m_4810343_ne_13_1_20151012_20151221',
                   'nd_m_4810336_sw_13_1_20150928_20151221', 'nd_m_4810344_nw_13_1_20150928_20151221'],
    '2016-07-24': ['nd_m_4810335_se_13_h_20160724', 'nd_m_4810336_sw_13_h_20160724', 'nd_m_4810343_ne_13_h_20160725',
                   'nd_m_4810344_nw_13_h_20160724'],
    '2017-10-04': ['nd_m_{}_13_.6_20171004_20171117'.format(q) for q in QUADS],
    '2021-09-28': ['nd_m_{}_13_060_20210928'.format(q) for q in QUADS],
    '2025-07-01': ['nd_m_{}_13_030_20250701'.format(q) for q in QUADS],
}


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.load(r)
    time.sleep(4)
    return out


TOKENS = {}


def signed(collection, item, asset):
    """The address of one file of a scene, with the reading token the Planetary Computer gives anyone who asks:
    one token for each collection, asked for once."""
    if collection not in TOKENS:
        TOKENS[collection] = get('https://planetarycomputer.microsoft.com/api/sas/v1/token/' + collection)['token']
    return '/vsicurl/' + get(STAC.format(collection, item))['assets'][asset]['href'] + '?' + TOKENS[collection]


def save(name, rgb, transform, cite, crs=CRS, covered=None):
    tmp = OUT / (name + '.part')
    with rasterio.open(tmp, 'w', driver='GTiff', width=rgb.shape[2], height=rgb.shape[1], count=3, dtype='uint8', crs=crs,
                       transform=transform, tiled=True, blockxsize=512, blockysize=512,
                       compress='jpeg', jpeg_quality=90, photometric='YCBCR') as dst:
        dst.write(rgb)
        if covered is not None:                               # the ground no photograph of the date covers
            dst.write_mask(covered)
        dst.update_tags(TIFFTAG_IMAGEDESCRIPTION=cite)
    tmp.rename(OUT / (name + '.tif'))
    print(name, rgb.shape[1:], flush=True)


for date, items in NAIP.items():
    name = date + ' NAIP'
    if (OUT / (name + '.tif')).exists():
        continue
    res, parts = 1.5, []
    for item in items:
        with rasterio.open(signed('naip', item, 'image')) as src:
            w = from_bounds(W, S, E, N, src.transform).intersection(rasterio.windows.Window(0, 0, src.width, src.height))
            b = rasterio.windows.bounds(w, src.transform)
            shape = (3, max(1, round((b[3] - b[1]) / res)), max(1, round((b[2] - b[0]) / res)))
            data = src.read([1, 2, 3], window=w, out_shape=shape, resampling=Resampling.average)
            parts.append((data, from_origin(b[0], b[3], (b[2] - b[0]) / shape[2], (b[3] - b[1]) / shape[1])))
    width, height = round((E - W) / res), round((N - S) / res)
    rgb = np.zeros((3, height, width), dtype=np.uint8)
    covered = np.zeros((height, width), dtype=bool)
    out_t = from_origin(W, N, res, res)
    for data, t in parts:                                     # each quarter quadrangle laid into the square
        part = np.zeros_like(rgb)
        reproject(data, part, src_transform=t, src_crs=CRS, dst_transform=out_t, dst_crs=CRS, resampling=Resampling.bilinear)
        rgb = np.where(part.sum(axis=0) > 0, part, rgb)
        covered |= part.sum(axis=0) > 0
    days = sorted({i.split('_')[6] for i in items})
    days = ', '.join('{}-{}-{}'.format(d[:4], d[4:6], d[6:]) for d in days)
    save(name, rgb, out_t, 'Aerial photograph of {}: USDA National Agriculture Imagery Program\n'
         'U.S. Department of Agriculture, Farm Service Agency, National Agriculture Imagery Program (NAIP), North Dakota, natural color, '
         'flown {}, quarter quadrangles {}, read at 1.5 m from the files held by Microsoft Planetary Computer, '
         'https://planetarycomputer.microsoft.com/dataset/naip . NAD 83, UTM zone 13N. Pulled {}.'.format(date, days, ', '.join(items), PULLED), covered=covered)
