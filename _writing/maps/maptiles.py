"""Turn GIS data into the tile files a map page reads.

Run under the print engine's Python (`uv run --project _writing/print python …`); see a map's own build script for
the call. Vector tiles are cut by tippecanoe, from Homebrew. For the elevation tiles seamless-3dep fetches the coarse
ground around a map, rasterio warps, mercantile does the tile arithmetic and the pmtiles library writes the archive;
the Terrarium encoding and the fade of a fine elevation into a coarser one are this file's own, since no package does
either as the maps need it. Inputs are read in place and never written; every intermediate goes to a scratch
folder, and only the finished .pmtiles files land in the site.
"""
import io
import os
import shutil
import subprocess

import geopandas as gpd
import mercantile
import numpy as np
import rasterio
import seamless_3dep
from PIL import Image
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import write
from rasterio.transform import from_bounds
from rasterio.fill import fillnodata
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window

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


def coarse(box, crs, res, folder, name):
    """A coarser USGS 3DEP elevation over a lon/lat box (west, south, east, north), in the map's projection at about
    `res` meters, for the ground past a map's own elevation. seamless-3dep fetches it from the 3DEP ImageServer,
    keeps a file already in the folder and tries a failed request again. Returns the file."""
    if os.environ.get("EDITION_COARSE"):
        return os.environ["EDITION_COARSE"]
    files = seamless_3dep.get_image_server(
        "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage",
        box, folder, name, crs, res, pixel_max=None)
    return str(files[0])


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


def terrarium(h, steps=4):
    v = np.round(np.clip(h, -32768, 32767) * steps) / steps + 32768.0  # quarter-meter steps compress far better
    r = np.floor(v / 256)
    g = np.floor(v) - r * 256
    b = np.floor((v - np.floor(v)) * 256)
    return np.stack([r, g, b]).astype(np.uint8)


def terrain(dems, out, scratch, region, core, region_maxzoom, core_maxzoom, minzoom=5, size=256, steps=4, extend=False):
    """Terrarium-encoded elevation tiles.

    dems: GeoTIFFs in meters, coarsest first, each drawn over the one before;
    a value of 0 counts as empty, so a finer DEM's blank edges let the coarser
    one show through. region: lon/lat box tiled up to region_maxzoom; core: the
    smaller box tiled further, to core_maxzoom. steps: how many steps to a
    meter the heights are rounded to (4, a quarter meter, suits a 10 m DEM;
    LiDAR on flat ground needs finer, or its shading shows the steps as terraces).
    extend: carry the heights at the DEMs' edge across the empty part of a tile
    that holds some ground, so an archive shaded on its own ends without a cliff.
    """
    tiles = [t for z in range(minzoom, core_maxzoom + 1)
             for t in mercantile.tiles(*(region if z <= region_maxzoom else core), zooms=z)]
    tiles.sort(key=lambda t: zxy_to_tileid(t.z, t.x, t.y))   # the archive is written in its own tile order
    sources = [rasterio.open(d) for d in dems]
    built = os.path.join(scratch, os.path.basename(out))
    with write(built) as archive:
        for t in tiles:
            b = mercantile.xy_bounds(t)
            res = (b.right - b.left) / size
            h = np.full((size, size), -32768, dtype=np.float32)
            for src in sources:
                # A tile coarser than a DEM takes the mean of the ground under each of its cells; a finer one is
                # read between the DEM's cells.
                reproject(rasterio.band(src, 1), h, src_nodata=0, dst_crs="EPSG:3857", dst_nodata=-32768,
                          dst_transform=from_bounds(b.left, b.bottom, b.right, b.top, size, size), init_dest_nodata=False,
                          resampling=Resampling.average if res > max(30, abs(src.transform.a)) else Resampling.bilinear)
            if extend and (h > -32767).any() and (h <= -32767).any():
                h = fillnodata(h, mask=h > -32767, max_search_distance=2 * size)
            h = h.astype(np.float64)
            h[h <= -32767] = 0
            png = io.BytesIO()
            Image.fromarray(np.moveaxis(terrarium(h, steps), 0, -1)).save(png, "PNG", compress_level=9)
            archive.write_tile(zxy_to_tileid(t.z, t.x, t.y), png.getvalue())
        west, south, east, north = region
        e7 = lambda v: int(round(v * 1e7))
        archive.finalize(
            {"tile_type": TileType.PNG, "tile_compression": Compression.NONE, "min_zoom": minzoom, "max_zoom": core_maxzoom,
             "min_lon_e7": e7(west), "min_lat_e7": e7(south), "max_lon_e7": e7(east), "max_lat_e7": e7(north),
             "center_zoom": minzoom, "center_lon_e7": e7((west + east) / 2), "center_lat_e7": e7((south + north) / 2)},
            {"name": os.path.basename(out), "format": "png", "type": "baselayer", "minzoom": str(minzoom),
             "maxzoom": str(core_maxzoom), "encoding": "terrarium"})
    for src in sources:
        src.close()
    shutil.copyfile(built, out)   # the site's copy is replaced only by a finished build

    return len(tiles)
