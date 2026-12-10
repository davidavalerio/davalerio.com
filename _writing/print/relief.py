"""Relief computed from an elevation raster: shading from several lights and a tint by elevation, as image tiles."""
import hashlib
import json
import math
import os
import shutil
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import reproject, Resampling
from PIL import Image

TILE, LAP = 8192, 2      # tiles overlap by two pixels so no seam shows between them


def hex_rgb(h):
    h = h.lstrip('#')
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def shade(z, cell, exaggeration, azimuth, altitude):
    """Shading from four lights spread about `azimuth`, each weighted by how obliquely it strikes the slope, so
    ridges of every bearing show. 1.0 is flat ground; brighter faces the light."""
    gy, gx = np.gradient(z * exaggeration, cell)
    gy = -gy                                                     # row 0 is north
    norm = np.sqrt(1 + gx * gx + gy * gy)
    g2 = gx * gx + gy * gy
    alt = math.radians(altitude)
    total = np.zeros_like(z)
    for off in (-67.5, -22.5, 22.5, 67.5):
        az = math.radians(azimuth + off)
        lx, ly = math.sin(az), math.cos(az)
        lit = (math.sin(alt) - math.cos(alt) * (gx * lx + gy * ly)) / norm
        along = gx * lx + gy * ly
        w = np.where(g2 > 0, 1 - along * along / np.where(g2 > 0, g2, 1), 0.5)
        total += w * lit
    return (total / 2) / math.sin(alt)


_dems = {}


def _elevation(path, empty):
    """An elevation raster's cells, empty ones as NaN, read once in a process."""
    st = os.stat(path)
    key = (path, empty, st.st_mtime_ns, st.st_size)
    if key not in _dems:
        with rasterio.open(path) as src:
            z = src.read(1).astype('float32')
            if src.nodata is not None:
                z[z == src.nodata] = np.nan
            if empty is not None:
                z[z <= empty] = np.nan
            _dems[key] = (z, src.transform, src.crs)
    return _dems[key]


def render(frame, dem, dpi, stops, low, high, empty=None, exaggeration=1.0, azimuth=292.5, altitude=45.0, strength=0.5, margin=0.0, hole='#ffffff'):
    """The relief for a frame (and a margin of ground around it, a share of its width and height) as an RGB
    array at the given dots per inch on the page."""
    k = frame.page.k
    gx0, gy0, gx1, gy1 = frame.ground
    mx, my = margin * (gx1 - gx0), margin * (gy1 - gy0)
    gx0, gy0, gx1, gy1 = gx0 - mx, gy0 - my, gx1 + mx, gy1 + my
    W = max(2, round(frame.w * (1 + 2 * margin) * k / 72 * dpi))
    H = max(2, round(frame.h * (1 + 2 * margin) * k / 72 * dpi))
    cell = (gx1 - gx0) / W
    dst = np.full((H, W), np.nan, 'float32')
    z, src_transform, src_crs = _elevation(str(dem), empty)
    reproject(z, dst, src_transform=src_transform, src_crs=src_crs, src_nodata=np.nan,
                  dst_transform=from_origin(gx0, gy1, cell, (gy1 - gy0) / H), dst_crs=frame.crs.to_wkt(), dst_nodata=np.nan,
                  resampling=Resampling.cubic)
    empty_cells = np.isnan(dst)
    zf = np.where(empty_cells, np.nanmin(dst) if not empty_cells.all() else 0, dst)
    s = shade(zf, cell, exaggeration, azimuth, altitude)
    factor = np.clip(1 + strength * (s - 1), 0, 1.12)
    t = np.clip((zf - low) / (high - low), 0, 1)
    xs = np.linspace(0, 1, len(stops))
    cols = np.array([hex_rgb(c) for c in stops], 'float32')
    rgb = np.stack([np.interp(t, xs, cols[:, i]) for i in range(3)], -1) * factor[..., None]
    rgb[empty_cells] = hex_rgb(hole)          # ground the raster does not cover
    return np.clip(rgb + 0.5, 0, 255).astype('uint8')


def tiles(frame, dem, out, name, dpi, margin=0.0, store=None, **opts):
    """Write the relief as JPEG tiles into `out`; returns [(file, x, y, w, h)] in frame units. The file names
    carry a mark of the pixels, so a changed relief is a new file and an unchanged one is not rewritten.
    With `store`, a folder that outlasts the build, the tiles are kept there under a mark of everything the relief
    is drawn from (the elevation file as it stands, the frame, the resolution, the options, this file and the
    engine's locked libraries), and a build
    that finds its mark there copies them instead of drawing them; one relief is kept for each name."""
    kept = None
    if store:
        st = os.stat(dem)
        made_from = (str(dem), st.st_mtime_ns, st.st_size, frame.crs.to_wkt(), frame.ground, frame.w, frame.h, frame.page.k,
                     dpi, margin, sorted(opts.items()), hashlib.sha1(Path(__file__).read_bytes()).hexdigest(),
                     hashlib.sha1(Path(__file__).with_name('uv.lock').read_bytes()).hexdigest())
        kept = Path(store) / name / (hashlib.sha1(repr(made_from).encode()).hexdigest()[:16] + '.json')
        try:
            res = [tuple(r) for r in json.loads(kept.read_text())]
        except (OSError, ValueError):          # nothing kept under this mark, or a list cut short: draw it
            res = None
        if res:
            if all((kept.parent / r[0]).exists() for r in res):
                for r in res:
                    if not (Path(out) / r[0]).exists():
                        shutil.copyfile(kept.parent / r[0], Path(out) / r[0])
                return res
    rgb = render(frame, dem, dpi, margin=margin, **opts)
    H, W = rgb.shape[:2]
    mark = hashlib.sha1(rgb.tobytes()).hexdigest()[:10]
    ux, uy = frame.w * (1 + 2 * margin) / W, frame.h * (1 + 2 * margin) / H
    ox, oy = -margin * frame.w, -margin * frame.h
    res = []
    for ty in range(0, H, TILE):
        for tx in range(0, W, TILE):
            part = rgb[ty:ty + TILE + LAP, tx:tx + TILE + LAP]
            f = f'{name}-{mark}-{ty // TILE}-{tx // TILE}.jpg'
            if not (Path(out) / f).exists():
                Image.fromarray(part).save(Path(out) / f, quality=93, subsampling=0)
            res.append((f, ox + tx * ux, oy + ty * uy, part.shape[1] * ux, part.shape[0] * uy))
    if kept:
        shutil.rmtree(kept.parent, ignore_errors=True)        # the relief kept before, now replaced
        kept.parent.mkdir(parents=True)
        for r in res:
            shutil.copyfile(Path(out) / r[0], kept.parent / r[0])
        kept.write_text(json.dumps(res))                      # written last: a store without it is not used
    return res
