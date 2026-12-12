"""Turn GIS data into the tile files a map page reads.

Run under the print engine's Python (`uv run --project _writing/print python …`), which carries geopandas, rasterio
and Pillow; see a map's own build script for the call. Vector tiles are cut by tippecanoe and elevation tiles packed
by pmtiles, both from Homebrew. Inputs are read in place and never written; every intermediate goes to a scratch
folder, and only the finished .pmtiles files land in the site.
"""
import io
import math
import os
import shutil
import sqlite3
import subprocess

import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window

ORIGIN = 20037508.342789244  # half the width of the web-mercator world, in meters


def tile_bounds(z, x, y):
    size = 2 * ORIGIN / 2 ** z
    return (-ORIGIN + x * size, ORIGIN - (y + 1) * size, -ORIGIN + (x + 1) * size, ORIGIN - y * size)


def tile_range(z, west, south, east, north):
    """Tiles at zoom z covering a lon/lat box."""
    def xy(lon, lat):
        n = 2 ** z
        x = int((lon + 180) / 360 * n)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        return x, y
    x0, y0 = xy(west, north)
    x1, y1 = xy(east, south)
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def vectors(layers, out, scratch, minzoom, maxzoom):
    """layers: {name: (gpkg path, SQL selecting the kept columns and geometry)}."""
    named = []
    for name, (src, sql) in layers.items():
        path = os.path.join(scratch, name + ".geojsonl")
        if os.path.exists(path):
            os.remove(path)
        # The GeoPackage opened read-only and immutable, so no -wal or -shm file appears beside it in Drive.
        g = gpd.read_file(src, sql=sql, engine="pyogrio", IMMUTABLE="YES", NOLOCK="YES")
        g = g[g.geometry.notna() & ~g.geometry.is_empty].to_crs("EPSG:4326")
        g.to_file(path, driver="GeoJSONSeq", engine="pyogrio")
        named.append("--named-layer={}:{}.geojsonl".format(name, name))
    # Nothing is thinned out to keep a tile small, features keep the order the data gives them, neighbours keep the
    # boundary they share when it is simplified, and the last zoom, which the map magnifies past, is drawn at full
    # detail. A line too short to show at a zoom drops out of that zoom. Run inside the scratch folder with relative
    # names, since the archive records the command that made it.
    built = "vectors.pmtiles"
    subprocess.run(["tippecanoe", "--quiet", "--force", "-o", built, "-n", os.path.basename(out),
                    "-Z", str(minzoom), "-z", str(maxzoom), "--drop-rate=1", "--no-feature-limit",
                    "--no-tile-size-limit", "--no-tiny-polygon-reduction", "--simplify-only-low-zooms",
                    "--no-simplification-of-shared-nodes", "--preserve-input-order", *named], check=True, cwd=scratch)
    shutil.copyfile(os.path.join(scratch, built), out)   # the site's copy is replaced only by a finished build


def feather(fine, coarse, out, trim=30, cells=80):
    """Blend a detailed DEM into a coarser one around it, so the two meet
    without a step: the detailed DEM loses its outer `trim` cells, then fades
    into the coarse elevation over the next `cells` cells."""
    with rasterio.open(fine) as src, rasterio.open(coarse) as low:
        w, h = src.width - 2 * trim, src.height - 2 * trim
        window = Window(trim, trim, w, h)
        a = src.read(1, window=window).astype(np.float64)
        transform = src.window_transform(window)
        under = np.zeros((h, w), dtype=np.float32)
        reproject(rasterio.band(low, 1), under, dst_transform=transform, dst_crs=src.crs,
                  resampling=Resampling.bilinear)
        i = np.arange(h)[:, None]
        j = np.arange(w)[None, :]
        weight = np.clip(np.minimum(np.minimum(i, h - 1 - i), np.minimum(j, w - 1 - j)) / cells, 0, 1)
        weight[a <= 0] = 0
        blended = weight * a + (1 - weight) * under
        with rasterio.open(out, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32", crs=src.crs,
                           transform=transform) as dst:
            dst.write(blended.astype(np.float32), 1)


def terrarium(h):
    v = np.round(np.clip(h, -32768, 32767) * 4) / 4 + 32768.0  # quarter-meter steps compress far better
    r = np.floor(v / 256)
    g = np.floor(v) - r * 256
    b = np.floor((v - np.floor(v)) * 256)
    return np.stack([r, g, b]).astype(np.uint8)


def terrain(dems, out, scratch, region, core, region_maxzoom, core_maxzoom, minzoom=5, size=256):
    """Terrarium-encoded elevation tiles.

    dems: GeoTIFFs in meters, coarsest first, each drawn over the one before;
    a value of 0 counts as empty, so a finer DEM's blank edges let the coarser
    one show through. region: lon/lat box tiled up to region_maxzoom; core: the
    smaller box tiled further, to core_maxzoom.
    """
    mb = os.path.join(scratch, "terrain.mbtiles")
    if os.path.exists(mb):
        os.remove(mb)
    db = sqlite3.connect(mb)
    db.execute("create table metadata (name text, value text)")
    db.execute("create table tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob)")
    meta = {"name": os.path.basename(out), "format": "png", "type": "baselayer", "minzoom": minzoom,
            "maxzoom": core_maxzoom, "bounds": ",".join(str(v) for v in region),
            "encoding": "terrarium"}
    db.executemany("insert into metadata values (?, ?)", [(k, str(v)) for k, v in meta.items()])
    count = 0
    sources = [rasterio.open(d) for d in dems]
    for z in range(minzoom, core_maxzoom + 1):
        box = region if z <= region_maxzoom else core
        for x, y in tile_range(z, *box):
            b = tile_bounds(z, x, y)
            res = (b[2] - b[0]) / size
            h = np.full((size, size), -32768, dtype=np.float32)
            for src in sources:
                # A tile coarser than a DEM takes the mean of the ground under each of its cells; a finer one is
                # read between the DEM's cells.
                reproject(rasterio.band(src, 1), h, src_nodata=0, dst_transform=from_bounds(*b, size, size),
                          dst_crs="EPSG:3857", dst_nodata=-32768, init_dest_nodata=False,
                          resampling=Resampling.average if res > max(30, abs(src.transform.a)) else Resampling.bilinear)
            h = h.astype(np.float64)
            h[h <= -32767] = 0
            png = io.BytesIO()
            Image.fromarray(np.moveaxis(terrarium(h), 0, -1)).save(png, "PNG", compress_level=9)
            db.execute("insert into tiles values (?, ?, ?, ?)", (z, x, 2 ** z - 1 - y, png.getvalue()))
            count += 1
    for src in sources:
        src.close()
    db.commit()
    db.close()
    built = os.path.join(scratch, "terrain.pmtiles")
    if os.path.exists(built):
        os.remove(built)
    subprocess.run(["pmtiles", "convert", mb, built], check=True, capture_output=True)
    shutil.copyfile(built, out)   # the site's copy is replaced only by a finished build
    return count
