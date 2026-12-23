"""Elkhorn Ranchlands: rebuild the project's data from its sources.

    uv run --project _writing/print python _writing/maps/elkhorn-ranchlands/data.py <downloads folder> <out folder>

The downloads folder holds what pull.py and fetch_dem.py saved. The Forest Service and BLM land status layers and the
NG911 roads are read from the Western North Dakota Land Status and Open Data projects in Drive, as pulled. Writes
Elkhorn Ranchlands.gpkg, Elevation 2m.tif and Tract Schedule.csv into the out folder (never into Drive), every layer
in UTM zone 13N with its citation in its description.

No private person is named in anything written: the acquisition's tracts are Phase I and Phase II, a right of way is
named for its road or trail, and land outside the federal and state holdings is "Private".
"""
import csv, re, sqlite3, sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import rasterio
import shapely
from rasterio.merge import merge
from shapely.geometry import LineString, Point, box

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from drive import gis  # noqa: E402
OUT.mkdir(parents=True, exist_ok=True)
CRS = 'EPSG:26913'            # NAD 83, UTM zone 13N: the datum of the elevation and of the state's files
X0, Y0, X1, Y1 = 600000, 5220000, 620000, 5240000          # the ground the four elevation tiles cover
BOX = box(X0, Y0, X1, Y1)
ACRE = 4046.8564224
import zipfile
from datetime import date
_dmr = SRC / 'OGD_Wells.zip'
PULLED = date.fromtimestamp(_dmr.stat().st_mtime).isoformat()                                            # the day the state's files were downloaded
FILED = '%04d-%02d-%02d' % max(i.date_time for i in zipfile.ZipFile(_dmr).infolist())[:3]                 # the day the state wrote them
LAND, OPEN = Path(gis('Western North Dakota Land Status')), Path(gis('Western North Dakota Open Data'))
FS, BLM = LAND / 'Forest Service Dakota Prairie Grasslands.gpkg', LAND / 'BLM Land Status.gpkg'
EDW = 'https://apps.fs.usda.gov/arcx/rest/services/EDW/'

box_in = lambda crs: tuple(gpd.GeoSeries([BOX], crs=CRS).to_crs(crs).total_bounds)


def fs(layer):
    g = pyogrio.read_dataframe(FS, layer=layer).to_crs(CRS)
    return g[g.intersects(BOX)].copy()


def clip(g):
    g = g.copy()
    g['geometry'] = g.geometry.intersection(BOX)
    return g[~g.geometry.is_empty]


def cite_fs(what, service, n):
    return (f'{what}: USDA Forest Service, Enterprise Data Warehouse, pulled 2026-11-22\n'
            f'USDA Forest Service, Enterprise Data Warehouse, {service}, layer {n}. {EDW}{service}/MapServer/{n} . '
            'The service states no release date. Pulled 2026-11-22.')


cite_dmr = lambda what, f: (f'{what}: North Dakota Department of Mineral Resources, Oil and Gas Division, {PULLED}\n'
                            f'North Dakota Department of Mineral Resources, Oil and Gas Division, GIS data download, {f}.zip, file of {FILED}. '
                            f'https://gis.dmr.nd.gov/downloads/oilgas/shapefile/{f}.zip . NAD 83. Pulled {PULLED}.')
cite_nhd = lambda what: (f'{what}: USGS National Hydrography Dataset, 2023-12-17\n'
                         'U.S. Geological Survey, National Hydrography Dataset Best Resolution, staged GeoPackages for subbasins 10110203 and 10110205, '
                         f'published 2023-12-17. https://prd-tnm.s3.amazonaws.com/StagedProducts/Hydrography/NHD/HU8/GPKG/ . Pulled {PULLED}.')
layers = {}          # name: (GeoDataFrame, citation)

# ---- the acquisition: the two purchases as the Forest Service's land status records give them
so = fs('surface_ownership')
acq = so[so.statusmethod.eq('Purchase') & so.actioncalyear.isin([2006, 2007]) & so.localcaseid.isin(['DPGPUR0001', 'DPGPUR0002'])].copy()
assert len(acq) == 2, len(acq)
acq['phase'] = acq.localcaseid.map({'DPGPUR0001': 'Phase I', 'DPGPUR0002': 'Phase II'})
acq = acq.sort_values('phase')
RANCH = acq.union_all()
phases = gpd.GeoDataFrame({'phase': acq.phase.values, 'year': acq.actioncalyear.astype(int).values, 'case_id': acq.localcaseid.values,
                           'record_acres': acq.recordedacres.values, 'gis_acres': acq.gis_acres.round(1).values,
                           'label': [f'{p}, {int(y)}' for p, y in zip(acq.phase, acq.actioncalyear)]}, geometry=acq.geometry.values, crs=CRS)
layers['ranchlands'] = (phases, cite_fs('Acquisition and Surface Ownership', 'EDW_SurfaceOwnership_01', 0))

# its tracts: each separate piece of ground, numbered largest first within its phase
rows = []
for r in phases.itertuples():
    for part in sorted(shapely.get_parts(r.geometry), key=lambda p: (-p.area,)):
        rows.append({'phase': r.phase, 'year': r.year, 'case_id': r.case_id, 'geometry': part})
tracts = gpd.GeoDataFrame(rows, crs=CRS)
tracts['tract'] = range(1, len(tracts) + 1)
tracts['gis_acres'] = (tracts.area / ACRE).round(1)

# ---- sections and townships
sec = gpd.read_file(f'zip://{SRC / "Sections.zip"}', bbox=box_in('EPSG:4269')).to_crs(CRS)
sec = sec[sec.intersects(BOX.buffer(-1))].copy()
sec['trs'] = [f'T{t}N R{r}W Sec. {s}' for t, r, s in zip(sec.TOWNSHIP, sec.RANGE, sec.SECTION)]
sections = gpd.GeoDataFrame({'section': sec.SECTION.astype(int).values, 'township': sec.TOWNSHIP.astype(int).values, 'range': sec.RANGE.astype(int).values,
                             'trs': sec.trs.values}, geometry=sec.geometry.values, crs=CRS)
layers['sections'] = (sections, cite_dmr('Sections', 'Sections'))
twp = sections.dissolve(['township', 'range'], as_index=False)[['township', 'range', 'geometry']]
twp['name'] = [f'T. {t} N., R. {r} W.' for t, r in zip(twp.township, twp.range)]
twp['geometry'] = twp.geometry.buffer(1).buffer(-1)
layers['townships'] = (twp, cite_dmr('Townships', 'Sections'))

# ---- who owns the surface, by class: BLM's surface management agency layer
sma = pyogrio.read_dataframe(BLM, layer='surface_management_agency', bbox=box_in('EPSG:4326')).to_crs(CRS)
sma['owner'] = sma.PROPERTY_STATUS.map({'USFS': 'National Forest System', 'NPS': 'National Park Service', 'STL': 'State of North Dakota',
                                        'PV': 'Private', 'WATER': 'Water', 'DOE': 'Other federal'})
assert sma.owner.notna().all(), sma[sma.owner.isna()].PROPERTY_STATUS.unique()
sma['geometry'] = sma.geometry.make_valid()
owners = clip(sma.dissolve('owner', as_index=False)[['owner', 'geometry']])
owners['geometry'] = owners.geometry.buffer(0.5).buffer(-0.5)          # close the slivers between the layer's small pieces
layers['owner_class'] = (owners, 'Surface Ownership by Class: Bureau of Land Management, North Dakota Surface Management Agency, edited 2024-11\n'
                         'Bureau of Land Management, Montana/Dakotas State Office, BLM ND SMA Surface Ownership Polygon, last edited 2024-11-18. '
                         'https://services1.arcgis.com/KbxwQRRfWyEYLgp4/arcgis/rest/services/BLM_ND_SMA_Surface_Ownership_Polygon/FeatureServer/2 . Pulled 2026-11-22.')
park = owners[owners.owner == 'National Park Service'].copy()
park['name'] = 'Elkhorn Ranch Unit\nTheodore Roosevelt National Park'
layers['park'] = (park[['name', 'geometry']], layers['owner_class'][1].replace('Surface Ownership by Class', 'National Park'))

# ---- minerals under the acquisition, as the Forest Service's mineral rights records give them
mr = fs('mineral_rights')
mr['geometry'] = mr.geometry.intersection(RANCH)
mr = mr[mr.area > 100].copy()
def mclass(r):
    if r.claimanttype == 'US':
        return 'united_states', 'Minerals held by the United States'
    if 'EXCEPT' in str(r.minerals):
        return 'reserved_less_coal', 'Reserved in the acquisition deed: all minerals except an unstated share of coal'
    return 'reserved_all', 'Reserved in the acquisition deed: all minerals'
mr[['kind', 'status']] = [mclass(r) for r in mr.itertuples()]
mr['record'] = [f'{m} ({s}, {int(y)})' for m, s, y in zip(mr.minerals, mr.statusmethod, mr.actioncalyear)]
minerals = gpd.GeoDataFrame({'kind': mr.kind.values, 'status': mr.status.values, 'record': mr.record.values, 'case_id': mr.localcaseid.values,
                             'record_acres': mr.official_acres.values, 'year': mr.actioncalyear.astype(int).values,
                             'source': f'{EDW}EDW_MineralRights_01/MapServer/0'}, geometry=mr.geometry.values, crs=CRS)
gap = [g for g in shapely.get_parts(RANCH.difference(minerals.union_all())) if g.area > 5 * ACRE]          # the slivers where two outlines do not quite meet are far smaller
if gap:
    minerals = pd.concat([minerals, gpd.GeoDataFrame({'kind': 'no_record', 'status': 'No mineral record in the Forest Service layer', 'record': '', 'case_id': '', 'record_acres': [round(g.area / ACRE) for g in gap],
                                                      'year': 0, 'source': f'{EDW}EDW_MineralRights_01/MapServer/0'}, geometry=gap, crs=CRS)], ignore_index=True)
minerals['acres_text'] = [f'{a:,.2f} acres of record' if k != 'no_record' else f'{g.area / ACRE:,.1f} acres by GIS' for a, k, g in zip(minerals.record_acres, minerals.kind, minerals.geometry)]
minerals['case_text'] = [f'Forest Service land status case {c}' if c else '' for c in minerals.case_id]
layers['minerals'] = (minerals, cite_fs('Mineral Rights', 'EDW_MineralRights_01', 0))

# ---- rights of way: road and trail corridors of record, named for the road or trail, never the party
rw = clip(fs('rights_of_way'))
PLACE_ROADS = {'Blacktail Creek Road', 'Blacktail/Whitetail Road', 'Magpie Road', 'Goat Pass Road', 'Ash Coulee Road', 'Dry Creek Road', 'Buckhorn Road', 'River Road',
               'Maah Daah Hey Trail'}          # road and trail names taken from the land; any other name in the record may be a person's and is not written
def rw_name(r):
    n = str(r.rightname) if isinstance(r.rightname, str) and r.rightname.strip() else ''
    n = re.sub(r'\s+(No\.?\s*\d+\w*|Fdr)$', '', n.title(), flags=re.I)
    if n in PLACE_ROADS:
        return n
    route = str(r.rw_routeno).strip() if isinstance(r.rw_routeno, str) else ''
    kind = 'Trail' if 'Trail' in str(r.righttype) else 'Road'
    return f'Forest {kind} {route}' if route else f'{kind} right of way'
rw['name'] = [rw_name(r) for r in rw.itertuples()]
rw['on_ranch'] = rw.intersects(RANCH.buffer(5))
rw['holder'] = rw.claimanttype.map({'County': 'Billings County', 'US': 'United States'}).fillna('Not stated')
rw['kind'] = np.where(rw.righttype.str.contains('Trail'), 'trail', 'road')
rw['year'] = rw.actioncalyear.astype('Int64')
rw['summary'] = [f'{"Trail" if k == "trail" else "Road"} right of way, {y}, held by {h}' if h != 'Not stated' else f'{"Trail" if k == "trail" else "Road"} right of way, {y}'
                 for k, y, h in zip(rw.kind, rw.year, rw.holder)]
rights = gpd.GeoDataFrame({'name': rw.name.values, 'kind': rw.kind.values, 'year': rw.year.values, 'holder': rw.holder.values, 'status': rw.statusmethod.values,
                           'case_id': rw.localcaseid.values, 'route': rw.rw_routeno.fillna('').values, 'on_ranch': rw.on_ranch.values, 'summary': rw.summary.values,
                           'source': f'{EDW}EDW_RightofWay_01/MapServer/0'}, geometry=rw.geometry.values, crs=CRS)
layers['rights_of_way'] = (rights, cite_fs('Rights of Way', 'EDW_RightofWay_01', 0))

# ---- range: allotments and pastures
al = clip(fs('range_allotments'))
allot = gpd.GeoDataFrame({'allotment': al.allot_name.values, 'status': al.allot_status.str.title().values, 'acres': al.allot_total_acres.values,
                          'nfs_acres': al.allot_nfs_acres.values, 'on_ranch': al.intersection(RANCH).area.values > 20 * ACRE,
                          'label': ['Allotment ' + a for a in al.allot_name]}, geometry=al.geometry.values, crs=CRS)
layers['allotments'] = (allot, cite_fs('Range Allotments', 'EDW_RangeManagement_01', 0))
pa = clip(fs('range_pastures'))
past = gpd.GeoDataFrame({'pasture': pa.pasture_name.str.split(r' SEC|\(', regex=True).str[0].str.strip().values, 'allotment': pa.allot_name.values, 'status': pa.pasture_status.str.title().values,
                         'acres': pa.gis_acres.round(0).values, 'on_ranch': pa.intersection(RANCH).area.values > 20 * ACRE,
                         'source': f'{EDW}EDW_RangeManagement_01/MapServer/3'}, geometry=pa.geometry.values, crs=CRS)
past['label'] = 'Pasture ' + past.pasture
layers['pastures'] = (past, cite_fs('Range Pastures', 'EDW_RangeManagement_01', 3))

# ---- roads: Forest Service system roads, and the county's from the NG911 centerlines
fr = clip(fs('system_roads'))
GEOGRAPHIC = {'Goat Pass', 'Ash Coulee', 'Blacktail/Whitetail', 'Buckhorn (Magpie)', 'Elkhorn Campground Road', 'Mikes Divide'}
def road_name(n, route):
    n = '' if not isinstance(n, str) else n
    well = 'O/G' in n
    n = re.sub(r'\(FDR\)|\(HIR\)|O/G|\bFDR\b', ' ', n)
    words = ' '.join(t for t in n.split() if not re.fullmatch(r'[\d-]+[A-Z]?(-\d+)?|\d+[A-Z]\d*', t))
    words = words.title().replace(' Cg ', ' Campground ').replace(' Rd', ' Road')
    return (words if words in GEOGRAPHIC else f'Forest Road {route}'), well          # a name not taken from the land may be a person's: the route number instead
fr[['label', 'well_road']] = [road_name(n, r) for n, r in zip(fr.name, fr.id)]
fr['surface'] = fr.surface_type.str.split(' - ').str[1].str.capitalize()
fr['level'] = fr.oper_maint_level.str.split(' - ').str[1].str.capitalize()
roads_fs = gpd.GeoDataFrame({'route': fr.id.values, 'name': fr.label.values, 'surface': fr.surface.values, 'maintenance': fr.level.values,
                             'well_road': fr.well_road.values, 'kind': np.where(fr.well_road, 'well', np.where(fr.functional_class.str.startswith('L'), 'local', 'collector')),
                             'source': f'{EDW}EDW_RoadBasic_01/MapServer/0'}, geometry=fr.geometry.values, crs=CRS)
roads_fs = roads_fs.dissolve(['route', 'name', 'surface', 'maintenance', 'well_road', 'kind', 'source'], as_index=False)
roads_fs['geometry'] = roads_fs.geometry.line_merge()
layers['roads_fs'] = (roads_fs, cite_fs('Forest Service Roads', 'EDW_RoadBasic_01', 0))
ng = pyogrio.read_dataframe(OPEN / 'NG911 Roads.gpkg', bbox=box_in('EPSG:4326')).to_crs(CRS)
ng = clip(ng)
ng['name'] = ng.FULL_NAME.str.title().str.replace(r'\bRd\b', 'Road', regex=True).str.replace('Bta ', 'BTA ')
NAMED = {'Beaver Creek Road', 'Belle Lake Road', 'Blacktail Road', 'Buckhorn Road', 'E River Road', 'Elkhorn Road', 'Goats Pass Road', 'Magpie Road', 'Mikes Creek Road', 'BTA Cut Across Road'}
ng.loc[~ng.name.isin(NAMED), 'name'] = ''          # only names taken from the land are written; any other road (a family's name, a placeholder) is drawn unnamed
roads_county = ng.dissolve('name', as_index=False)[['name', 'geometry']]
roads_county['source'] = 'https://services1.arcgis.com/GOcSXpzwBHyk2nog/arcgis/rest/services/NDGISHUBRoadsNG911/FeatureServer/0'
roads_county['geometry'] = roads_county.geometry.line_merge()
layers['roads_county'] = (roads_county, 'Named Roads: North Dakota GIS Hub, NG911 road centerlines, pulled 2026-11-20\n'
                          'State of North Dakota, ND GIS Hub, NDGISHUBRoadsNG911, road centerlines from Billings County 911. '
                          'https://services1.arcgis.com/GOcSXpzwBHyk2nog/arcgis/rest/services/NDGISHUBRoadsNG911/FeatureServer/0 . Pulled 2026-11-20.')

# ---- water: the Little Missouri, its named streams and the ponds
def nhd(layer):
    out = []
    for u in ('10110203', '10110205'):
        z = SRC / f'NHD_H_{u}_HU8_GPKG.zip'
        out.append(pyogrio.read_dataframe(f'/vsizip/{z}/NHD_H_{u}_HU8_GPKG.gpkg', layer=layer, bbox=box_in('EPSG:4269')))
    g = pd.concat(out).to_crs(CRS)
    g['geometry'] = shapely.force_2d(g.geometry.values)
    return clip(g.drop_duplicates('permanent_identifier'))
fl = nhd('NHDFlowline')
fl = fl[fl.ftype.isin([460, 558])]
named = fl[fl.gnis_name.notna()].dissolve('gnis_name', as_index=False)[['gnis_name', 'geometry']].rename(columns={'gnis_name': 'name'})
named['geometry'] = named.geometry.line_merge()
named['kind'] = np.where(named.name == 'Little Missouri River', 'river', 'named')
big = fl[fl.gnis_name.isna() & (fl.lengthkm > 0.0)].copy()
unnamed = gpd.GeoDataFrame({'name': [''], 'kind': ['unnamed']}, geometry=[shapely.line_merge(big.union_all())], crs=CRS)
layers['streams'] = (pd.concat([named, unnamed], ignore_index=True), cite_nhd('Streams'))
ar = nhd('NHDArea')
ar = ar[ar.ftype == 460]
layers['river'] = (gpd.GeoDataFrame({'name': ['Little Missouri River']}, geometry=[ar.union_all()], crs=CRS), cite_nhd('River'))
wb = nhd('NHDWaterbody')
wb = wb[wb.ftype.isin([390, 436])]
layers['waterbodies'] = (gpd.GeoDataFrame({'name': wb.gnis_name.fillna('').values, 'acres': (wb.area / ACRE).round(1).values}, geometry=wb.geometry.values, crs=CRS), cite_nhd('Ponds'))

# ---- oil and gas: wells, the pads they stand on, horizontal well paths and spacing units
w = clip(gpd.read_file(f'zip://{SRC / "OGD_Wells.zip"}', bbox=box_in('EPSG:4269')).to_crs(CRS))
STATUS = {'A': 'Active', 'IA': 'Inactive', 'TA': 'Temporarily abandoned', 'TAO': 'Temporarily abandoned', 'TAI': 'Temporarily abandoned', 'TASC': 'Temporarily abandoned',
          'TATD': 'Temporarily abandoned', 'PA': 'Plugged and abandoned', 'DRY': 'Dry hole', 'AB': 'Abandoned, not plugged', 'DRL': 'Drilling', 'NC': 'Drilled, not completed',
          'PNC': 'Permit cancelled', 'PNS': 'Permit suspended', 'LOC': 'Permitted, not drilled', 'EXP': 'Permit expired', 'Confidential': 'Confidential'}
PAPER = ['PNC', 'PNS', 'LOC', 'EXP']          # a permit and no hole: left off
assert set(w.status) <= set(STATUS), set(w.status) - set(STATUS)
TYPE = {'OG': 'Oil and gas', 'SWD': 'Saltwater disposal', 'WI': 'Water injection', 'WS': 'Water supply', 'Confidential': 'Confidential'}
# active: the state's status A. former: plugged, or a dry hole. other: every other well (inactive, abandoned and not yet plugged, temporarily abandoned,
# drilling, as the state's Well Status Designations guide describes them, and confidential, whose state is not published)
w['state'] = np.where(w.status == 'A', 'active', np.where(w.status.isin(['PA', 'DRY']), 'former', np.where(w.status.isin(PAPER), 'paper', 'other')))
# a well is known by its state file number: its name often carries a mineral owner's surname and its operator can be a person, and no private name is written
wells = gpd.GeoDataFrame({'file_no': w.fileno.astype(int).values,
                          'status': w.status.map(STATUS).values, 'kind': w.well_type.map(TYPE).values, 'field': w.field_name.str.title().values,
                          'spud': w.spud_date.astype(str).str[:10].replace('NaT', '').replace('None', '').values, 'state': w.state.values,
                          'legal': [f'{q} Sec. {s}, T{t}N R{r}W' for q, s, t, r in zip(w.qq, w.sec, w.twp, w.rng)],
                          'source': 'https://gis.dmr.nd.gov/gisdownload.asp'},
                         geometry=w.geometry.values, crs=CRS)
wells = wells[wells.state != 'paper'].reset_index(drop=True)
layers['wells'] = (wells, cite_dmr('Wells', 'OGD_Wells'))
# a pad: drilled wells within 90 m of one another
drilled = wells[wells.status != 'Confidential'].reset_index(drop=True)          # a confidential well may not be drilled: on the map, in no pad
pts = np.array([(g.x, g.y) for g in drilled.geometry])
group = np.arange(len(pts))
tree = shapely.STRtree(drilled.geometry.values)
a, b = tree.query(drilled.geometry.values, predicate='dwithin', distance=90)
for i, j in zip(a, b):                       # union the groups
    gi, gj = group[i], group[j]
    if gi != gj:
        group[group == gj] = gi
pads = []
for gid in np.unique(group):
    m = drilled[group == gid]
    act = int((m.state == 'active').sum())
    pads.append({'wells': len(m), 'active': act, 'state': 'active' if act else 'former',      # active: a well the state lists as active, not one idle or shut in
                 'summary': f'{len(m)} well{"s" if len(m) > 1 else ""}' + (f', {act} active' if act else ', none active'),
                 'geometry': Point(m.geometry.x.mean(), m.geometry.y.mean())})
layers['pads'] = (gpd.GeoDataFrame(pads, crs=CRS), cite_dmr('Well Pads (wells within 90 m grouped)', 'OGD_Wells'))
h = clip(gpd.read_file(f'zip://{SRC / "OGD_Horizontals_Line.zip"}', bbox=box_in('EPSG:4269')).to_crs(CRS))
h = h[~h.linekey.str.endswith('VERT')]
allw = gpd.read_file(f'zip://{SRC / "OGD_Wells.zip"}', columns=['fileno', 'status'], ignore_geometry=True)          # the whole state: a path may come in from a pad outside the map
h = h[h.fileno.isin(allw[~allw.status.isin(PAPER)].fileno)]          # a path only where a well was drilled
h = h.merge(pd.DataFrame({'fileno': allw.fileno.astype(int), 'status': allw.status.map(STATUS)}).drop_duplicates('fileno'), on='fileno', how='left')
laterals = gpd.GeoDataFrame({'file_no': h.fileno.astype(int).values, 'status': h.status.fillna('').values}, geometry=shapely.force_2d(h.geometry.values), crs=CRS)
layers['laterals'] = (laterals, cite_dmr('Horizontal Well Paths', 'OGD_Horizontals_Line'))
su = clip(gpd.read_file(f'zip://{SRC / "OGD_DrillingSpacingUnits.zip"}', bbox=box_in('EPSG:4269')).to_crs(CRS))
units = gpd.GeoDataFrame({'formation': su.formation.values, 'acres': su.dssize.astype(int).values, 'source': 'https://gis.dmr.nd.gov/gisdownload.asp',
                          'label': [f'{f} spacing unit, {int(a):,} acres' for f, a in zip(su.formation, su.dssize)]}, geometry=su.geometry.values, crs=CRS)
layers['spacing_units'] = (units, cite_dmr('Drilling Spacing Units', 'OGD_DrillingSpacingUnits'))

# ---- the 2014 gravel proposal: the quarter section the Forest Service's notice names, cut from the section grid
s34 = sections[(sections.township == 144) & (sections.range == 102) & (sections.section == 34)].geometry.iloc[0]
# its north-west quarter, from the section's own corners (the grid's sections lean a little in this projection): the
# north-west corner, the middles of the north and west sides, and the middle of the section
ring = np.array(s34.minimum_rotated_rectangle.exterior.coords[:-1])
ctr = ring.mean(axis=0)
corner = {('N' if y > ctr[1] else 'S') + ('W' if x < ctr[0] else 'E'): np.array([x, y]) for x, y in ring}
nw = shapely.Polygon([corner['NW'], (corner['NW'] + corner['NE']) / 2, ctr, (corner['NW'] + corner['SW']) / 2]).intersection(s34)
gravel = gpd.GeoDataFrame({'name': ['Gravel proposal, 2014'], 'legal': ['NW¼ Sec. 34, T144N R102W'], 'acres': [round(nw.area / ACRE, 1)],
                           'summary': ['24.6 acres within this quarter section: 19.4 to be mined, 5.2 of buffer'],
                           'source': ['https://web.archive.org/web/20260413050847/https://www.fs.usda.gov/r01/dpg/projects/archive/37369']}, geometry=[nw], crs=CRS)
layers['gravel_quarter'] = (gravel, 'Gravel Proposal: quarter section named in the USDA Forest Service notice of 2014-04-29, cut from the section grid\n'
                            'The NW¼ of Section 34, T144N, R102W, as named in the USDA Forest Service, Dakota Prairie Grasslands, Medora Ranger District legal notice '
                            '"Opportunity to Object", Elkhorn Gravel Pit, Bismarck Tribune, 2014-04-29; drawn as the north-west quarter of the section in the North Dakota '
                            'Department of Mineral Resources section grid. The notice gives no outline of the 24.6 acres.')

# ---- the tract schedule: what the records say of each tract
def trs_list(geom):
    hit = sections[sections.intersects(geom)].copy()
    hit['ac'] = hit.intersection(geom).area / ACRE
    hit = hit[hit.ac >= min(5, hit.ac.max())]          # less is the two grids not quite meeting, not land in that section
    out = []
    for (t, r), g in hit.groupby(['township', 'range']):
        secs = [f'{int(s.section)}{"" if s.ac / (s.geometry.area / ACRE) > 0.985 else " (pt)"}' for s in g.sort_values('section').itertuples()]
        out.append(f'T{t}N R{r}W: Sec{"s" if len(secs) > 1 else ""}. ' + ', '.join(secs))
    return '; '.join(out)

def mineral_text(geom):
    """What the mineral rights layer states under a tract: each record's part of it, measured by GIS, with its case."""
    out = []
    words = {'reserved_all': 'all minerals reserved in the acquisition deed', 'reserved_less_coal': 'all minerals except an unstated share of coal reserved in the acquisition deed',
             'united_states': 'minerals held by the United States (donated 1937)', 'no_record': 'no mineral record in the layer'}
    for r in minerals.itertuples():
        ac = r.geometry.intersection(geom).area / ACRE
        if ac >= 1:
            out.append(f'{ac:,.1f} ac by GIS: {words[r.kind]}' + (f' (case {r.case_id})' if r.case_id else ''))
    return '; '.join(out)

def burden_text(geom):
    """The rights of way of record that lie on a tract (a tenth of an acre of it, or a fifth of a small one, not one that only touches its edge), each with its case, and its allotments."""
    out = []
    on = rights.intersection(geom).area
    for r in rights[(on > 0.1 * ACRE) | ((on > 0.02 * ACRE) & (on / rights.area > 0.2))].sort_values('year').itertuples():
        t = f'{r.name if "right of way" not in r.name else ("County road" if r.holder == "Billings County" else "Road")} right of way, {r.year} (case {r.case_id})'
        if t not in out:
            out.append(t)
    al_ = sorted({a.allotment for a in allot.itertuples() if a.geometry.intersection(geom).area > min(5 * ACRE, geom.area / 2)})
    if al_:
        out.append('Grazing allotment' + ('s ' if len(al_) > 1 else ' ') + ', '.join(al_))
    return '; '.join(out)

tracts['legal'] = [trs_list(g) for g in tracts.geometry]
tracts['surface'] = [f'United States, National Forest System (purchased {y})' for y in tracts.year]
tracts['minerals'] = [mineral_text(g) for g in tracts.geometry]
tracts['burdens'] = [burden_text(g) for g in tracts.geometry]
tracts['record'] = [f'Forest Service land status case {c}' for c in tracts.case_id]
tracts['label'] = tracts.tract.astype(str)
tracts['title'] = [f'Tract {t}, {p}' for t, p in zip(tracts.tract, tracts.phase)]
tracts['acres_text'] = [f'{a:,.1f} acres by GIS' for a in tracts.gis_acres]
tracts['source'] = f'{EDW}EDW_SurfaceOwnership_01/MapServer/0'
layers['tracts'] = (tracts[['tract', 'label', 'title', 'phase', 'year', 'case_id', 'gis_acres', 'acres_text', 'legal', 'surface', 'minerals', 'burdens', 'record', 'source', 'geometry']],
                    cite_fs('Tracts (each separate piece of the acquisition)', 'EDW_SurfaceOwnership_01', 0))
with open(OUT / 'Tract Schedule.csv', 'w', newline='', encoding='utf-8') as f:
    wr = csv.writer(f)
    wr.writerow(['Tract', 'Phase', 'Year', 'Legal Description (sections)', 'GIS Acres', 'Surface Owner', 'Minerals of Record', 'Encumbrances of Record', 'Source Record'])
    for r in tracts.itertuples():
        wr.writerow([r.tract, r.phase, r.year, r.legal, f'{r.gis_acres:.1f}', r.surface, r.minerals, r.burdens, r.record])
    for r in phases.itertuples():
        wr.writerow(['', r.phase + ' total', r.year, '', f'{tracts[tracts.phase == r.phase].gis_acres.sum():.1f}', f'Record acres {r.record_acres:,.2f}', '', '', f'Forest Service land status case {r.case_id}'])
    wr.writerow(['', 'Both purchases', '', '', f'{tracts.gis_acres.sum():.1f}', f'Record acres {phases.record_acres.sum():,.2f}', '', '', ''])

# ---- hatching for the black-and-white exhibit: parallel lines across each phase, drawn as lines so they print as vectors
def hatch(geom, spacing, angle):
    cx, cy = geom.centroid.x, geom.centroid.y
    rot = shapely.affinity.rotate(geom, -angle, origin=(cx, cy))
    x0, y0, x1, y1 = rot.bounds
    ys = np.arange(np.floor(y0 / spacing) * spacing, y1 + spacing, spacing)
    lines = shapely.MultiLineString([LineString([(x0 - 10, y), (x1 + 10, y)]) for y in ys])
    return shapely.affinity.rotate(lines.intersection(rot), angle, origin=(cx, cy))
import shapely.affinity  # noqa: E402
hat = gpd.GeoDataFrame({'phase': [*phases.phase.values, 'gravel']}, geometry=[*[hatch(g, 110, a) for g, a in zip(phases.geometry, (45, 135))], hatch(nw, 45, 45)], crs=CRS)
layers['hatch'] = (hat, layers['ranchlands'][1].replace('Acquisition and Surface Ownership', 'Hatching of the acquisition'))
# ground inside a tract's outline that the purchase left out
holes = [shapely.Polygon(i) for g in shapely.get_parts(RANCH) for i in g.interiors]
holes = [h for h in holes if h.area > 0.5 * ACRE]
if holes:
    layers['exclusions'] = (gpd.GeoDataFrame({'name': 'Not part of the acquisition', 'acres': [round(h.area / ACRE, 1) for h in holes]}, geometry=holes, crs=CRS),
                            layers['ranchlands'][1].replace('Acquisition and Surface Ownership', 'Ground the acquisition left out'))

# ---- the locator: western North Dakota's counties, its two highways and towns, and where the ranchlands lie
GENZ = 'https://www2.census.gov/geo/tiger/GENZ2025/shp/'
cite_cb = lambda what, f: (f'{what}: U.S. Census Bureau, 2025 Cartographic Boundary Files, 1:500,000\n'
                           f'U.S. Census Bureau, 2025 Cartographic Boundary Files, 1:500,000, {f}.zip. {GENZ}{f}.zip . NAD 83. Pulled {PULLED}.')
shp = lambda f: gpd.read_file(f'zip://{SRC / f}.zip')
co = shp('cb_2025_us_county_500k')
co = co[(co.STATEFP == '38')].to_crs(CRS)
co = co[co.geometry.centroid.x < 760000]
west = co.union_all()
layers['locator_counties'] = (gpd.GeoDataFrame({'name': co.NAME.values, 'here': (co.NAME == 'Billings').values}, geometry=co.geometry.values, crs=CRS), cite_cb('Counties', 'cb_2025_us_county_500k'))
rd = shp('tl_2025_38_prisecroads')
rd = rd[rd.FULLNAME.isin(['I- 94', 'US Hwy 85'])].to_crs(CRS).dissolve('FULLNAME', as_index=False)
rd['geometry'] = rd.geometry.intersection(west)
layers['locator_highways'] = (gpd.GeoDataFrame({'name': rd.FULLNAME.str.replace('I- 94', 'I-94').str.replace('US Hwy 85', 'US 85').values}, geometry=rd.geometry.values, crs=CRS),
                              'Highways: U.S. Census Bureau, TIGER/Line 2025\nU.S. Census Bureau, TIGER/Line 2025, primary and secondary roads, tl_2025_38_prisecroads.zip. '
                              f'https://www2.census.gov/geo/tiger/TIGER2025/PRISECROADS/tl_2025_38_prisecroads.zip . NAD 83. Pulled {PULLED}.')
pl = shp('cb_2025_38_place_500k').to_crs(CRS)
pl = pl[pl.NAME.isin(['Medora', 'Belfield', 'Beach', 'Watford City', 'Dickinson', 'Williston', 'Killdeer'])].drop_duplicates('NAME')
layers['locator_towns'] = (gpd.GeoDataFrame({'name': pl.NAME.values}, geometry=pl.geometry.representative_point().values, crs=CRS), cite_cb('Towns', 'cb_2025_38_place_500k'))
layers['locator_ranch'] = (gpd.GeoDataFrame({'name': ['Elkhorn Ranchlands']}, geometry=[RANCH.envelope.buffer(1500).envelope], crs=CRS),
                           layers['ranchlands'][1].replace('Acquisition and Surface Ownership', 'Extent of the ranchlands'))
layers['study_area'] = (gpd.GeoDataFrame({'name': ['Elkhorn Ranchlands']}, geometry=[BOX], crs=CRS), 'Extent of the elevation tiles')

# ---- write the GeoPackage
gpkg = OUT / 'Elkhorn Ranchlands.gpkg'
gpkg.unlink(missing_ok=True)
for name, (g, cite) in layers.items():
    g = g[~g.geometry.is_empty & g.geometry.notna()]
    g.to_file(gpkg, layer=name, driver='GPKG', engine='pyogrio')
    print(f'{name:16} {len(g):5}', flush=True)
con = sqlite3.connect(gpkg)
for name, (_, cite) in layers.items():
    con.execute('update gpkg_contents set description = ? where table_name = ?', (cite, name))
con.commit()
assert con.execute('pragma integrity_check').fetchone()[0] == 'ok'
con.close()

# ---- elevation: the four tiles as one raster
tiles = sorted(SRC.glob('USGS_1M_13_x6*-2m.tif'))
assert len(tiles) == 4, tiles
srcs = [rasterio.open(t) for t in tiles]
z, tr = merge(srcs, bounds=(X0, Y0, X1, Y1), res=2, nodata=-9999)
prof = srcs[0].profile
prof.update(height=z.shape[1], width=z.shape[2], transform=tr, nodata=-9999, compress='deflate', predictor=3, tiled=True, blockxsize=512, blockysize=512)
with rasterio.open(OUT / 'Elevation 2m.tif', 'w', **prof) as dst:
    dst.write(z)
    dst.update_tags(TIFFTAG_IMAGEDESCRIPTION='Elevation: USGS 3DEP 1-meter DEM, ND_SouthWest_2021_D21, published 2023-06-13, at 2 m\n'
                    'U.S. Geological Survey, 3D Elevation Program, 1-meter Digital Elevation Model, project ND_SouthWest_2021_D21, tiles x60y523, x60y524, x61y523 and x61y524, '
                    'published 2023-06-13, each cell the mean of four 1 m cells. https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/ND_SouthWest_2021_D21/TIFF/ . '
                    f'UTM zone 13N, NAD 83. Pulled {PULLED}.')
# ---- named summits with their heights: the names from GNIS, each height the highest ground the elevation shows within 150 m of the name's point
import io
with zipfile.ZipFile(SRC / 'DomesticNames_ND_Text.zip') as zf:
    gn = pd.read_csv(io.BytesIO(zf.read('Text/DomesticNames_ND.txt')), sep='|', dtype=str, encoding='utf-8-sig')
    gn_date = '%04d-%02d-%02d' % zf.getinfo('Text/DomesticNames_ND.txt').date_time[:3]
gn = gn[gn.feature_class.isin(['Summit', 'Pillar'])]
gn = gpd.GeoDataFrame(gn, geometry=gpd.points_from_xy(gn.prim_long_dec.astype(float), gn.prim_lat_dec.astype(float)), crs='EPSG:4269').to_crs(CRS)
gn = gn[gn.within(BOX.buffer(-300))]
rows = []
for r in gn.itertuples():
    col, row = ~tr * (r.geometry.x, r.geometry.y)
    win = z[0, int(row) - 75:int(row) + 76, int(col) - 75:int(col) + 76].copy()
    yy, xx = np.ogrid[-75:76, -75:76]
    win[xx * xx + yy * yy > 75 * 75] = -9999          # the circle, not the square around it
    j, i = np.unravel_index(np.argmax(win), win.shape)
    x, y = tr * (int(col) - 75 + i + 0.5, int(row) - 75 + j + 0.5)
    ft = float(win.max()) / 0.3048
    rows.append({'name': r.feature_name, 'elev_ft': round(ft), 'label': f'{r.feature_name}  {ft:,.0f} ft', 'geometry': Point(x, y)})
summits = gpd.GeoDataFrame(rows, crs=CRS)
summits.to_file(gpkg, layer='summits', driver='GPKG', engine='pyogrio')
con = sqlite3.connect(gpkg)
con.execute('update gpkg_contents set description = ? where table_name = ?', (
    f'Summit Names: USGS Geographic Names Information System, file of {gn_date}; heights from the elevation\n'
    f'U.S. Geological Survey, Geographic Names Information System, Domestic Names, North Dakota, DomesticNames_ND_Text.zip, file of {gn_date}. '
    f'https://prd-tnm.s3.amazonaws.com/StagedProducts/GeographicNames/DomesticNames/DomesticNames_ND_Text.zip . Each height is the highest cell of Elevation 2m.tif within 150 m of the name\'s point. Pulled {PULLED}.', 'summits'))
con.commit()
assert con.execute('pragma integrity_check').fetchone()[0] == 'ok'
con.close()
print(summits[['label']].to_string())
good = z[z > -9000]
print('elevation', z.shape, 'range', round(float(good.min()), 1), round(float(good.max()), 1), 'empty cells', int((z <= -9000).sum()))
print(tracts[['tract', 'phase', 'gis_acres', 'legal', 'minerals', 'burdens']].to_string())
