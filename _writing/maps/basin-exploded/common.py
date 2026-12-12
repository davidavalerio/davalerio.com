# Shared pieces of the Basin Exploded build: grid reading, the projection, the crop and the camera.
import glob, os, json, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drive import gis  # noqa: E402
# The tunable settings (shape, light, colours, camera), declared with their ranges in settings.json and tuned in the workbench
SETTINGS = {s['key']: s['value'] for s in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json')))['settings']}
if 'QGIS' in sys.executable:   # QGIS's Python does not find its own PROJ data; the print engine's carries its own
    APP = sorted(glob.glob('/Applications/QGIS-final-*.app'))[-1]
    os.environ.setdefault('PROJ_DATA', APP + '/Contents/Resources/qgis/proj')
GRIDS = gis('Williston Basin Subsurface', 'USGS Data Release', 'Stratigraphic horizon grids')
FT_PER_MI = 5280.0
PRJ = ('+proj=aea +lat_0=23 +lon_0=-96 +lat_1=29.5 +lat_2=45.5 +x_0=0 +y_0=0 '
       '+ellps=clrk66 +datum=NAD27 +units=us-ft +no_defs')
SIDE_MI = 196.0     # diameter of the core, the widest circle near the McKenzie low inside the model area
PAGE_MI_PER_IN = 27.0   # page scale: screen miles per inch on the tabloid page

def horizons(grids):
    """The named horizon grids ({key: file name}) as one xarray Dataset on the release's Albers grid, read with
    rioxarray: depth relative to sea level in feet, positive below sea level, NaN where empty; x and y are the cell
    centres in US survey feet, y descending with row (row 0 is north). Runs in the print engine's Python."""
    import rioxarray, xarray as xr
    def one(name):
        with rioxarray.open_rasterio(os.path.join(GRIDS, name + '.asc'), masked=True, DATATYPE='Float64') as da:
            return da.squeeze('band', drop=True).load()
    das = {k: one(n) for k, n in grids.items()}
    xr.align(*das.values(), join='exact')   # every horizon on the one grid: a cropped or shifted file stops the build
    return xr.Dataset(das, attrs={})

def transformer(inverse=False):
    from pyproj import Transformer
    # The grids are in NAD 27: without NOAA's shift grid PROJ converts to NAD 83 some 10 m off and says nothing.
    lon, lat = Transformer.from_crs(PRJ, 'EPSG:4269', always_xy=True).transform(-1500000.0, 9000000.0)
    assert abs(lon + 102.038786) < 2e-5 and abs(lat - 47.552257) < 2e-5, \
        'the NAD 27 to NAD 83 shift grid is missing: in _writing/print, run  uv run pyproj sync --file us_noaa_conus.tif'
    if inverse:
        return Transformer.from_crs(PRJ, 'EPSG:4269', always_xy=True)
    return Transformer.from_crs('EPSG:4269', PRJ, always_xy=True)

# The base lines on the ground sheet, from published, dated products (fetch.py pulls them, finish.py cites them)
GENZ = 'https://www2.census.gov/geo/tiger/GENZ2025/shp/'
NHD_HU8 = 'https://prd-tnm.s3.amazonaws.com/StagedProducts/Hydrography/NHD/HU8/GPKG/'
SUBBASINS = ['10060005', '10100001', '10100004', '10110101', '10110201', '10110203', '10110205', '10130101']
CITE_SURFACES = ('Surfaces: USGS, Gelman and Johnson (2023), doi:10.5066/P9N7O1OT\n'
                 'Gelman, S.E., and Johnson, B.G., 2023, Data release for the 3D petroleum systems model of the Williston Basin, USA: U.S. Geological '
                 'Survey data release, https://doi.org/10.5066/P9N7O1OT (public domain), stratigraphic horizon grids, downloaded from ScienceBase '
                 '2026-11-17 and kept as released in Williston Basin Subsurface/USGS Data Release/. Five of its horizon surfaces, rendered in Blender.')
CITE_LINES = ('Base lines: U.S. Census Bureau, 2025 Cartographic Boundary Files; USGS NHD High Resolution, 2023-12-17\n'
              'U.S. Census Bureau, 2025 Cartographic Boundary Files, States and Counties, 1:500,000 (cb_2025_us_state_500k.zip, cb_2025_us_county_500k.zip), '
              + GENZ + ' ; U.S. Geological Survey, National Hydrography Dataset (NHD) High Resolution, staged GeoPackages for subbasins '
              + ', '.join(SUBBASINS) + ', each published 2023-12-17, ' + NHD_HU8 + ' : the Missouri, Yellowstone and Little Missouri Rivers '
              '(NHDFlowline) and Lake Sakakawea (NHDWaterbody). NAD 83. Pulled 2026-11-25.')

# Camera: orthographic, from the settings (as designed, from the south-southwest at 25 degrees above the horizon).
AZ, EL = np.radians(SETTINGS['camera']['azimuth']), np.radians(SETTINGS['camera']['elevation'])
CAM_R = np.array([np.cos(AZ), -np.sin(AZ), 0.0])                               # screen right
CAM_U = np.array([np.sin(AZ) * np.sin(EL), np.cos(AZ) * np.sin(EL), np.cos(EL)])  # screen up
CAM_D = np.array([np.sin(AZ) * np.cos(EL), np.cos(AZ) * np.cos(EL), -np.sin(EL)])  # view direction

def project(p):
    """Scene points (miles; x east, y north, z up) to screen miles (right, up)."""
    p = np.asarray(p, dtype=float)
    return p @ CAM_R, p @ CAM_U

# Layer names, with their periods and age spans, shared by the page and the web copy. From the USGS release
# (Relative_Geologic_Age in its overview table; Age_Ma in Model input tables/Williston_Basin_age_assignment.csv,
# the age of each horizon). A unit's span runs from the age of the horizon at its base to the age of its top:
# Pierre layer (with the Colorado Group) Mowry 97 to 70, Bakken Three Forks 368 to 357, Red River Icebox 458 to 445.
# The release gives the basement only its top, 542.
NAMES = {'ground': ('Ground Surface', None), 'pierre': ('Pierre Shale and Colorado Group', 'Cretaceous, 97–70 Million Years'),
         'bakken': ('Bakken Formation', 'Devonian–Mississippian,\n368–357 Million Years'),
         'redriver': ('Red River Formation', 'Ordovician, 458–445 Million Years'), 'basement': ('Precambrian Basement', 'Over 542 Million Years')}

def depth_line(s):
    """A sheet's depth at Watford City from its scene.json entry, read from the grid as released and rounded to 10 ft."""
    if s['key'] == 'ground':
        v = int(np.floor(-s['watford_depth_sl'] / 10.0 + 0.5) * 10); return v, 'Elevation {:,} ft'.format(v)
    v = int(np.floor(s['watford_below_ground_ft'] / 10.0 + 0.5) * 10); return v, '{:,} ft Deep'.format(v)
