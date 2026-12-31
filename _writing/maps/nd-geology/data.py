"""North Dakota Geology: rebuild the project's data from its published sources.

    uv run --project ~/Projects/davalerio.com/_writing/print python data.py <downloads folder> <out folder>

The downloads folder holds, as received:
  surface_geology.geojson, linear_features.geojson   the North Dakota Geological Survey's statewide layers,
                                        as pull.py saved them from the ND GIS Hub
  USGS_13_<tile>_<date>_eighth.tif      each USGS 3DEP 1/3 arc-second tile over the state, read from its own overviews
                                        at an eighth of its resolution (about 80 m) by fetch_dem.py
  cb_2025_us_state_500k.zip, cb_2025_us_county_500k.zip, cb_2025_38_place_500k.zip   Census 2025 cartographic boundary files
  nd2020.pl.zip                         the 2020 Census redistricting file for North Dakota, for town populations (these
                                        four as nd-data-centers/pull.py saves them)
Writes Elevation.tif and the GeoPackage into the out folder (never into Drive), every layer in UTM zone 14N with its
full citation in its description.
"""
import csv, glob, math, re, sqlite3, sys, zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import reproject, Resampling

from rings import separate_rings

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from drive import pulled  # noqa: E402
OUT.mkdir(parents=True, exist_ok=True)
CRS, CELL, PAD = 'EPSG:32614', 100.0, 40000.0
TOWNS = ['Amidon', 'Ashley', 'Beach', 'Beulah', 'Bismarck', 'Bottineau', 'Bowbells', 'Bowman', 'Cando', 'Carrington', 'Carson', 'Cavalier',
         'Center', 'Cooperstown', 'Crosby', 'Devils Lake', 'Dickinson', 'Elgin', 'Ellendale', 'Fargo', 'Fessenden', 'Finley', 'Forman',
         'Fort Yates', 'Garrison', 'Glen Ullin', 'Grafton', 'Grand Forks', 'Halliday', 'Hazen', 'Hettinger', 'Hillsboro', 'Jamestown',
         'Kenmare', 'Killdeer', 'LaMoure', 'Lakota', 'Langdon', 'Linton', 'Lisbon', 'Mandan', 'McClusky', 'Medora', 'Minnewaukan',
         'Minot', 'Mohall', 'Mott', 'Napoleon', 'New Rockford', 'New Town', 'Rolla', 'Rugby', 'Stanley', 'Stanton', 'Steele', 'Tioga',
         'Towner', 'Valley City', 'Wahpeton', 'Washburn', 'Watford City', 'Williston']   # every county seat but Manning (not in the places file), and the towns of the earlier western map

GENZ = 'https://www2.census.gov/geo/tiger/GENZ2025/shp/'
cite_cb = lambda what, f, more='': (f'{what}: U.S. Census Bureau, 2025 Cartographic Boundary Files\n'
                                    f'U.S. Census Bureau, 2025 Cartographic Boundary Files, {more}1:500,000, {f}.zip. {GENZ}{f}.zip . NAD 83. Pulled {pulled(SRC / f"{f}.zip")}.')
CITE_GEO = ('Geology: North Dakota Geological Survey, after Clayton (1980)\n'
            'North Dakota Geological Survey, {layer}, the digital version of Lee Clayton, 1980, Geologic Map of North Dakota, 1:500,000 '
            '(U.S. Geological Survey and North Dakota Geological Survey), served on the ND GIS Hub in the All_Geology map service, '
            'https://ndgishub.nd.gov/arcgis/rest/services/All_Geology/MapServer/{n} . The service states no release date. '
            'Pulled {day} for the whole state, reprojected to UTM zone 14N, WGS 84.')

# ---- boundaries first: the state sets the grid
shp = lambda f: gpd.read_file(f'zip://{SRC / f}.zip')
st = shp('cb_2025_us_state_500k')
nd = st[st['STUSPS'] == 'ND'].to_crs(CRS)
x0, y0, x1, y1 = nd.total_bounds
X0, Y1 = math.floor((x0 - PAD) / CELL) * CELL, math.ceil((y1 + PAD) / CELL) * CELL
W, H = math.ceil((x1 + PAD - X0) / CELL), math.ceil((Y1 - (y0 - PAD)) / CELL)
GRID = Affine(CELL, 0, X0, 0, -CELL, Y1)
study = gpd.GeoDataFrame({'name': ['North Dakota']}, geometry=nd.geometry.values, crs=CRS)
co = shp('cb_2025_us_county_500k')
co = co[co['STATEFP'] == '38'].to_crs(CRS).sort_values('NAME')
counties = gpd.GeoDataFrame({'NAME': co['NAMELSAD'].values, 'BASENAME': co['NAME'].values}, geometry=co.geometry.values, crs=CRS)
with zipfile.ZipFile(SRC / 'nd2020.pl.zip') as z:
    pop = {row[86]: int(row[90]) for row in csv.reader(z.read('ndgeo2020.pl').decode('latin-1').splitlines(), delimiter='|') if row[2] == '160'}
pl = shp('cb_2025_38_place_500k').to_crs(CRS)
pl = pl[pl['NAME'].isin(TOWNS) & pl['LSAD'].isin(['25', '43', '47'])].sort_values('NAME')       # cities and towns, not same-named townships
assert sorted(pl['NAME']) == sorted(TOWNS), set(TOWNS) ^ set(pl['NAME'])
towns = gpd.GeoDataFrame({'name': pl['NAME'].values, 'pop2020': [pop[n] for n in pl['NAME']]}, geometry=pl.geometry.representative_point().values, crs=CRS)

# ---- elevation: the tiles, mosaicked and resampled to 100 m over the state and 40 km around it
tiles = sorted(glob.glob(str(SRC / 'USGS_13_*_eighth.tif')))
names = [re.search(r'USGS_13_(n\d+w\d+)_(\d{8})', t).groups() for t in tiles]
srcs = [rasterio.open(t) for t in tiles]
mosaic, mt = merge(srcs, nodata=np.nan)
dem = np.full((H, W), np.nan, 'float32')
reproject(mosaic[0], dem, src_transform=mt, src_crs=srcs[0].crs, src_nodata=np.nan, dst_transform=GRID, dst_crs=CRS, dst_nodata=np.nan, resampling=Resampling.bilinear)
CITE_DEM = ('Elevation: USGS 3DEP 1/3 arc-second, 2023 to 2026\n'
            'U.S. Geological Survey, 3D Elevation Program (3DEP), 1/3 arc-second seamless digital elevation model, 1 x 1 degree tiles '
            + ', '.join(f'{t} ({d[:4]}-{d[4:6]}-{d[6:]})' for t, d in names) + ', the newest version of each, '
            'https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/historical/ . NAD 83, elevations in meters, NAVD 88. '
            f'Read from each tile\'s overviews at an eighth of its resolution on {pulled(*tiles)}, and resampled (bilinear) to 100 m in UTM zone 14N, WGS 84. '
            'No tile covers the ground north of 49 degrees N, which is left empty.')
prof = dict(driver='GTiff', dtype='float32', width=W, height=H, count=1, crs=CRS, transform=GRID, compress='deflate', predictor=3, tiled=True, nodata=-9999.0)
with rasterio.open(OUT / 'Elevation.tif', 'w', **prof) as o:
    o.write(np.where(np.isnan(dem), -9999.0, dem).astype('float32'), 1)
    o.update_tags(TIFFTAG_IMAGEDESCRIPTION=CITE_DEM)

# ---- geology: preserve the source boundaries, separate self-touching rings
read = lambda name: gpd.read_file(SRC / f'{name}.geojson').set_crs(4326, allow_override=True).to_crs(CRS)
geology, linear = separate_rings(read('surface_geology')), read('linear_features')
assert geology['OBJECTID'].is_unique and linear['OBJECTID'].is_unique

gpkg = OUT / 'North Dakota Geology Map.gpkg'
if gpkg.exists():
    gpkg.unlink()
layers = (('surface_geology', geology, CITE_GEO.format(layer='Surface Geology', n=2, day=pulled(SRC / 'surface_geology.geojson'))),
          ('linear_features', linear, CITE_GEO.format(layer='Linear Geologic Surface Features', n=1, day=pulled(SRC / 'linear_features.geojson'))),
          ('study_area', study, cite_cb('Boundaries', 'cb_2025_us_state_500k', 'States, ') + ' North Dakota.'),
          ('counties', counties, cite_cb('Boundaries', 'cb_2025_us_county_500k', 'Counties, ') + ' North Dakota.'),
          ('towns', towns, 'Towns: U.S. Census Bureau, 2025 Cartographic Boundary Files and 2020 Census\n'
           f'A point inside each place of U.S. Census Bureau, 2025 Cartographic Boundary Files, Places, North Dakota, 1:500,000, cb_2025_38_place_500k.zip, {GENZ}cb_2025_38_place_500k.zip ; '
           'pop2020 is its total population (POP100) in the 2020 Census Redistricting Data (P.L. 94-171) Summary File, North Dakota, ndgeo2020.pl, '
           f'https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/North_Dakota/nd2020.pl.zip . Pulled {pulled(SRC / "cb_2025_38_place_500k.zip", SRC / "nd2020.pl.zip")}.'))
for name, g, cite in layers:
    g.to_file(gpkg, layer=name, driver='GPKG', engine='pyogrio', geometry_name='geom', layer_options={'DESCRIPTION': cite})
    print(name, len(g), [c for c in g.columns if c != 'geometry'][:8])
con = sqlite3.connect(gpkg)
print('integrity:', con.execute('pragma integrity_check').fetchone()[0])
con.close()
print('grid:', W, H, 'origin', X0, Y1)
print('towns over 20,000:', towns[towns.pop2020 > 20000][['name', 'pop2020']].values.tolist())
print('elevation m:', float(np.nanmin(dem)), float(np.nanmax(dem)), 'empty cells', int(np.isnan(dem).sum()))
