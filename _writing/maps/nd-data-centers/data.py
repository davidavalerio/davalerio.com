"""North Dakota Data Centers: rebuild the project's data from its sources.

    uv run --project _writing/print python _writing/maps/nd-data-centers/data.py <downloads folder> <out folder>

The downloads folder holds what pull.py saved, as received. The research tables are in the North Dakota Data Centers project in Drive:
  Data Centers.csv   the merged research, one row per campus (Moratoria.csv beside it, one row per county or city action)
Writes the GeoPackage into the out folder (never into Drive), every layer in UTM zone 14N with its
full citation in its description.
"""
import csv, re, sqlite3, sys, zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from drive import gis, pulled  # noqa: E402
HERE = Path(gis("North Dakota Data Centers"))
OUT.mkdir(parents=True, exist_ok=True)
AS_OF, CRS = '2026-12-01', 'EPSG:32614'     # AS_OF: the day the research tables were compiled to
MANDAN = '2026-12-16'   # the day Mandan's row of Moratoria.csv was brought up to its vote
GENZ = 'https://www2.census.gov/geo/tiger/GENZ2025/shp/'
cite_cb = lambda what, f, more='': (f'{what}: U.S. Census Bureau, 2025 Cartographic Boundary Files\n'
                                    f'U.S. Census Bureau, 2025 Cartographic Boundary Files, {more}1:500,000, {f}.zip. {GENZ}{f}.zip . NAD 83. Pulled {pulled(SRC / f"{f}.zip")}.')

CITIES = ['Bismarck', 'Dickinson', 'Fargo', 'Grand Forks', 'Jamestown', 'Minot', 'Williston']   # the cities named on the map

shp = lambda f: gpd.read_file(f'zip://{SRC / f}.zip')

# ---- boundaries
st = shp('cb_2025_us_state_500k')
nd = st[st['STUSPS'] == 'ND'].to_crs(CRS)
study = gpd.GeoDataFrame({'name': ['North Dakota']}, geometry=nd.geometry.values, crs=CRS)
ND = nd.geometry.iloc[0]
co = shp('cb_2025_us_county_500k')
co = co[co['STATEFP'] == '38'].to_crs(CRS).sort_values('NAME')
counties = gpd.GeoDataFrame({'name': co['NAME'].values}, geometry=co.geometry.values, crs=CRS)
ai = shp('cb_2025_us_aiannh_500k').to_crs(CRS)
ai = ai[ai.intersects(ND)]
reservations = gpd.GeoDataFrame({'name': ai['NAME'].values}, geometry=ai.geometry.intersection(ND).values, crs=CRS)
reservations = reservations[reservations.area > 1e6].sort_values('name')

# ---- the research tables
dc = pd.read_csv(HERE / 'Data Centers.csv', dtype=str).fillna('')
mor = pd.read_csv(HERE / 'Moratoria.csv', dtype=str).fillna('')

# ---- towns: the cities named on the map and every city with its own data center action
with zipfile.ZipFile(SRC / 'nd2020.pl.zip') as z:
    pop = {r[86]: int(r[90]) for r in csv.reader(z.read('ndgeo2020.pl').decode('latin-1').splitlines(), delimiter='|') if r[2] == '160'}
want = sorted(set(CITIES) | {r.jurisdiction for r in mor.itertuples() if r.kind == 'city'})
pl = shp('cb_2025_38_place_500k').to_crs(CRS)
pl = pl[pl['NAME'].isin(want) & pl['LSAD'].isin(['25', '43', '47', '57'])].drop_duplicates('NAME').sort_values('NAME')
missing = set(want) - set(pl['NAME'])
if missing:
    print('towns not in the places file (left off):', sorted(missing))
city_action = {r.jurisdiction: f'{r.action}, {r.dates}' for r in mor.itertuples() if r.kind == 'city'}
towns = gpd.GeoDataFrame({'name': pl['NAME'].values, 'pop2020': [pop.get(n, 0) for n in pl['NAME']],
                          'moratorium': [city_action.get(n, '') for n in pl['NAME']]},
                         geometry=pl.geometry.representative_point().values, crs=CRS)
county_action = {r.jurisdiction.replace(' County', ''): f'{r.action}, {r.dates}' for r in mor.itertuples() if r.kind == 'county'}
counties['moratorium'] = [county_action.get(n, '') for n in counties['name']]
assert set(county_action) <= set(counties['name']), set(county_action) - set(counties['name'])

# ---- highways: interstates and US highways, TIGER/Line 2025
rd = shp('tl_2025_38_prisecroads')
rd = rd[rd['RTTYP'].isin(['I', 'U'])].to_crs(CRS)
rd = rd[~rd['FULLNAME'].str.contains(' Bus| Byp', regex=True, na=False)]
roads = gpd.GeoDataFrame({'name': rd['FULLNAME'].values, 'kind': np.where(rd['RTTYP'] == 'I', 'interstate', 'us')}, geometry=rd.geometry.values, crs=CRS)
roads = roads.dissolve(['name', 'kind'], as_index=False)
roads['geometry'] = roads.geometry.intersection(ND)
roads = roads[~roads.geometry.is_empty]


# ---- data centers
num = lambda s: float(s) if re.fullmatch(r'\d+(\.\d+)?', s or '') else None
fmt = lambda x: f'{x:,.0f}' if x >= 10 else f'{x:g}'
STATUS = {'operating': 'Operating', 'construction': 'Under construction', 'approved': 'Approved', 'proposed': 'Proposed',
          'unconfirmed': 'Status unconfirmed', 'closed': 'Closed', 'cancelled': 'Cancelled or withdrawn'}
assert set(dc['status']) <= set(STATUS), set(dc['status']) - set(STATUS)
def mw_text(r):
    e, a = num(r.mw_energized), num(r.mw_announced)
    parts = []
    if e:
        parts.append(f'{fmt(e)} MW energized' + (f' ({r.mw_energized_measure})' if r.mw_energized_measure else ''))
    if a and a != e:
        parts.append(f'{fmt(a)} MW announced' + (f' ({r.mw_announced_measure})' if r.mw_announced_measure else ''))
    return ', '.join(parts)
def label_mw(r):
    e, a = num(r.mw_energized), num(r.mw_announced)
    if r.status == 'operating' and e and e >= 50:
        return f'{r.name}, {e:,.0f} MW' + (', expanding' if r.expanding == 'yes' else '')
    if r.status not in ('operating', 'closed', 'cancelled') and (a or e) and (a or e) >= 50:
        return f'{r.name}, {(a or e):,.0f} MW planned'
    return r.name
def years(r):
    if r.closed:
        return f'{r.opened or "?"}–{r.closed}'
    return f'Opened {r.opened}' if r.opened and r.status in ('operating', 'unconfirmed') else ''
placed = dc[(dc['lat'] != '') & (dc['precision'] != 'unplaced')]
sites = gpd.GeoDataFrame({
    'id': placed['id'], 'name': placed['name'], 'label': [label_mw(r) for r in placed.itertuples()],
    'operator': placed['operator'], 'workload': placed['workload'], 'status': placed['status'],
    'status_text': [STATUS[r.status] + (', expanding' if r.expanding == 'yes' else '') + (f' (as of {r.status_date})' if r.status_date else '') for r in placed.itertuples()],
    'expanding': placed['expanding'] == 'yes', 'mw_text': [mw_text(r) for r in placed.itertuples()], 'years': [years(r) for r in placed.itertuples()],
    'place': [', '.join(x for x in (r.town, f'{r.county} County' if r.county else '') if x) + (' (location approximate)' if r.precision in ('section', 'site') else '') for r in placed.itertuples()],
    'precision': placed['precision'], 'note': placed['notes'], 'source_url': placed['source_url'],
    'lon': placed['lon'].astype(float), 'lat': placed['lat'].astype(float)},
    geometry=[Point(float(x), float(y)) for x, y in zip(placed['lon'], placed['lat'])], crs=4326).to_crs(CRS)
unplaced = dc[~dc.index.isin(placed.index)]

CITE_DC = ('Data centers: compiled by David A. Valerio from public records, ' + AS_OF + '\n'
           'Data centers in North Dakota, historical, current and proposed, as publicly documented to ' + AS_OF + ': one record per campus, '
           'compiled from county and city records, air and water permits, SEC filings, Public Service Commission dockets, legislative committee '
           'materials, company releases and news reports, each record carrying its primary source (source_url). Locations are placed from a '
           'published address, parcel or site plan where one exists; precision says how closely. Data Centers.csv in the project is the full table.')
CITE_MOR = ('Moratoria: compiled by David A. Valerio from county and city records, ' + AS_OF + '\n'
            'County data center moratoria, ordinances and votes in North Dakota as publicly documented to ' + AS_OF + ', from Moratoria.csv in the '
            'project (each with its source), on the counties of ' + cite_cb('', 'cb_2025_us_county_500k', 'Counties, ').split('\n')[1])

gpkg = OUT / 'North Dakota Data Centers.gpkg'
if gpkg.exists():
    gpkg.unlink()
layers = (
    ('data_centers', sites, CITE_DC),
    ('counties', counties, CITE_MOR if county_action else cite_cb('Boundaries', 'cb_2025_us_county_500k', 'Counties, ') + ' North Dakota.'),
    ('study_area', study, cite_cb('Boundaries', 'cb_2025_us_state_500k', 'States, ') + ' North Dakota.'),
    ('reservations', reservations, cite_cb('Reservations', 'cb_2025_us_aiannh_500k', 'American Indian/Alaska Native/Native Hawaiian Areas, ') + ' Cut to North Dakota.'),
    ('towns', towns, 'Towns: U.S. Census Bureau, 2025 Cartographic Boundary Files and 2020 Census\n'
     f'A point inside each place of U.S. Census Bureau, 2025 Cartographic Boundary Files, Places, North Dakota, 1:500,000, cb_2025_38_place_500k.zip, {GENZ}cb_2025_38_place_500k.zip ; '
     'pop2020 is its total population (POP100) in the 2020 Census Redistricting Data (P.L. 94-171) Summary File, North Dakota, '
     f'https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/North_Dakota/nd2020.pl.zip . The cities named on the map and every city with its own data center action. Pulled {pulled(SRC / "cb_2025_38_place_500k.zip", SRC / "nd2020.pl.zip")}. Its moratorium field is the city\'s data center action from Moratoria.csv in the project, as publicly documented to {AS_OF}, updated on {MANDAN} for Mandan\'s ban of 2026-12-15.'),
    ('highways', roads, 'Highways: U.S. Census Bureau, TIGER/Line 2025\n'
     'U.S. Census Bureau, TIGER/Line Shapefiles 2025, Primary and Secondary Roads, North Dakota, tl_2025_38_prisecroads.zip, '
     f'https://www2.census.gov/geo/tiger/TIGER2025/PRISECROADS/tl_2025_38_prisecroads.zip . Interstates and US highways, business routes and bypasses left out, cut to the state. Pulled {pulled(SRC / "tl_2025_38_prisecroads.zip")}.'),
)
for name, g, cite in layers:
    g.to_file(gpkg, layer=name, driver='GPKG', engine='pyogrio', geometry_name='geom', layer_options={'DESCRIPTION': cite})
    print(name, len(g))
con = sqlite3.connect(gpkg)
print('integrity:', con.execute('pragma integrity_check').fetchone()[0])
con.close()
print('unplaced:', unplaced[['name', 'status']].values.tolist())
