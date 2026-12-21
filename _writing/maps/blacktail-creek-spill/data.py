"""The Blacktail Creek Spill: rebuild the project's data from its sources.

    uv run --project _writing/print python _writing/maps/blacktail-creek-spill/data.py <downloads folder> <out folder>

The downloads folder holds what pull.py, fetch_dem.py and fetch_imagery.py saved, as received. Writes into the out folder (never into
Drive) the GeoPackage, every layer in UTM zone 13N with its citation in its description, the elevation at 10 m, and
the dated pictures in Imagery/.

Every dated feature carries the first and last of the dated cuts in CUTS below that it belongs to; the map draws the
reaches of the discovery cut, and works.py beside this file, run once this GeoPackage is in the project, adds the
remediation works, the site boundary, and one point for each sampled place. Three kinds of thing are kept apart:
  a measurement   a sample or a record at a place and date, with its published value
  an estimate     chloride between two samples of one campaign, straight-line along the stream, where the creek ran
                  unbroken between them
  an inference    a reach produced water is taken to have passed through, its concentration unknown
"""
import re, sqlite3, sys, zipfile
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import Resampling, calculate_default_transform, reproject
from shapely import force_2d
from shapely.geometry import LineString, Point, box
from shapely.ops import substring

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from drive import pulled  # noqa: E402
OUT.mkdir(parents=True, exist_ok=True)
CRS = 'EPSG:32613'
BOX = box(-104.02, 48.06, -103.18, 48.56)                         # the map's ground, lon/lat
CUTS = ['before', 'rupture', 'october', 'december', 'discovery', 'february', 'response', 'june-2015', 'june-2016',
        'june-2017', 'court', 'present']
cut = lambda name: CUTS.index(name) + 1

# The documents a feature rests on, as the map links them
JFS = 'https://www.justice.gov/file/1159396/dl?inline='
COMPLAINT = 'https://www.justice.gov/enrd/consent-decree/file/1422091/dl'
INCIDENT = 'https://response.epa.gov/sites/9716/files/rptOilFieldSpillSummary1_OilGas.pdf'
C2017 = 'https://doi.org/10.1016/j.scitotenv.2016.11.157'
C2021 = 'https://doi.org/10.1016/j.scitotenv.2020.142909'
RELEASE = 'https://doi.org/10.5066/P961J30G'
GAUGE = 'https://waterdata.usgs.gov/monitoring-location/06331000/'
TEMP_GAUGE = 'https://waterdata.usgs.gov/monitoring-location/06330515/'

CITE_NHD = ('{}: U.S. Geological Survey, National Hydrography Dataset, High Resolution\n'
            'U.S. Geological Survey, National Hydrography Dataset (NHD) High Resolution, staged GeoPackages of subbasins '
            '10110101 and 10110102, published 2023-12-17. https://prd-tnm.s3.amazonaws.com/StagedProducts/Hydrography/NHD/HU8/GPKG/ . '
            f'NAD 83. Pulled {pulled(*SRC.glob("NHD_H_1011010?_HU8_GPKG.zip"))}.')
CITE_RELEASE = ('Jaeschke, J.B., Cozzarelli, I.M., Kent, D., Engle, M., Mumford, A., Benthem, A., Polite, B., and Baesman, S., 2020, '
                'Geochemistry Data from Samples Collected in 2015-2017 to study an OG wastewater spill in Blacktail Creek, North Dakota: '
                f'U.S. Geological Survey data release, https://doi.org/10.5066/P961J30G. Pulled {pulled(SRC / "Blacktail Creek CSV files.zip")}.')
CITE_WQP = ('U.S. Geological Survey, National Water Information System, chloride results at stations 06331000 and 06330515, '
            f'through the Water Quality Portal, https://www.waterqualitydata.us/ . Pulled {pulled(SRC / "gauge-chloride.csv")}.')
CITE_COURT = ('United States v. Summit Midstream Partners, LLC, No. 1:21-cr-00152 (D.N.D.), Joint Factual Statement, filed 2021-08-05; '
              'United States and State of North Dakota v. Summit Midstream Partners, LLC, No. 1:21-cv-00161 (D.N.D.), Complaint, filed 2021-08-05.')
CITE_INCIDENT = ('North Dakota Department of Health, Oil Field Environmental Incident Summary, Incident 20150107160242, '
                 f'printed 2015-01-13, in EPA\'s response archive for the spill, {INCIDENT} . Pulled {pulled(SRC / "nd-incident-20150107160242.pdf")}.')

# ---- hydrography: every flowline on the map's ground, and the route the release took to the Missouri
def nhd(layer):
    parts = []
    for z in sorted(SRC.glob('NHD_H_1011010?_HU8_GPKG.zip')):
        f = SRC / z.name.replace('.zip', '.gpkg')
        if not f.exists():
            zipfile.ZipFile(z).extract(f.name, SRC)
        g = gpd.read_file(f, layer=layer, bbox=BOX.bounds, engine='pyogrio')
        g.columns = [c.lower() for c in g.columns]
        parts.append(g)
    g = pd.concat(parts, ignore_index=True)
    g['geometry'] = force_2d(g.geometry.values)
    return gpd.GeoDataFrame(g, geometry='geometry', crs=parts[0].crs).to_crs(CRS)

flow = nhd('NHDFlowline')
flow = flow[flow.ftype.isin([460, 558, 336])].explode(index_parts=False).reset_index(drop=True)
ground = gpd.GeoSeries([BOX], crs='EPSG:4326').to_crs(CRS).iloc[0]
RUPTURE = gpd.GeoSeries([Point(-103.63971, 48.40152)], crs='EPSG:4326').to_crs(CRS).iloc[0]     # the state incident report

G = nx.Graph()
key = lambda xy: (round(xy[0], 1), round(xy[1], 1))
for i, line in enumerate(flow.geometry):
    G.add_edge(key(line.coords[0]), key(line.coords[-1]), weight=line.length, i=i)
blacktail = flow[flow.gnis_name == 'Blacktail Creek']
muddy = flow[flow.gnis_name == 'Little Muddy River']
start = min((n for l in blacktail.geometry for n in (key(l.coords[0]), key(l.coords[-1]))), key=lambda n: Point(n).distance(RUPTURE))
end = min((n for l in muddy.geometry for n in (key(l.coords[0]), key(l.coords[-1]))), key=lambda n: n[1])   # its southern end, at the Missouri
nodes = nx.shortest_path(G, start, end, weight='weight')
coords, names = [], []
for a, b in zip(nodes, nodes[1:]):
    line = flow.geometry.iloc[G[a][b]['i']]
    pts = list(line.coords) if key(line.coords[0]) == a else list(line.coords)[::-1]
    coords += pts if not coords else pts[1:]
    names.append(flow.gnis_name.iloc[G[a][b]['i']])
whole = LineString(coords)
# The route begins where the creek passes nearest the rupture; the flowline above that point is put back on first.
up = blacktail.geometry[blacktail.geometry.distance(Point(start)) < 0.5]
up = [l for l in up if key(l.coords[0]) != nodes[1] and key(l.coords[-1]) != nodes[1]]
if up and up[0].project(RUPTURE) < up[0].length:
    pts = list(up[0].coords) if key(up[0].coords[-1]) == start else list(up[0].coords)[::-1]
    whole = LineString(pts + coords[1:])
ENTRY = whole.project(RUPTURE)
route = substring(whole, ENTRY, whole.length)
km = lambda p: route.project(p) / 1000                              # stream distance below the point nearest the rupture
# the confluence: where the route leaves the flowlines named Blacktail Creek
last_bt = max(i for i, n in enumerate(names) if n == 'Blacktail Creek')
CONFLUENCE = route.project(Point(nodes[last_bt + 1]))
print(f'rupture to creek {RUPTURE.distance(whole):.0f} m; confluence {CONFLUENCE / 1000:.1f} km; Missouri {route.length / 1000:.1f} km')

on_route = flow.geometry.apply(lambda l: l.interpolate(0.5, normalized=True).distance(whole) < 1)
streams = gpd.GeoDataFrame({
    'name': flow.gnis_name.fillna(''),
    'kind': np.where(flow.gnis_name.isin(['Blacktail Creek', 'Little Muddy River']) | on_route, 'main',
                     np.where(flow.gnis_name.notna(), 'named', 'unnamed'))}, geometry=flow.geometry.values, crs=CRS)
streams = streams[streams.intersects(ground)]
wb = pd.concat([nhd('NHDWaterbody'), nhd('NHDArea')], ignore_index=True)
wb = wb[(wb.ftype != 466) & (wb.geometry.area > 20000)]             # no marsh, no stock ponds
water = gpd.GeoDataFrame({'name': wb.gnis_name.fillna('')}, geometry=wb.geometry.values, crs=CRS).clip(ground)

# ---- roads and towns
roads = gpd.read_file(f'zip://{SRC}/tl_2025_38_prisecroads.zip', bbox=BOX.bounds).to_crs(CRS)
roads = roads[roads.RTTYP.isin(['U', 'S', 'I'])]
roads = gpd.GeoDataFrame({'name': roads.FULLNAME.values, 'kind': np.where(roads.RTTYP == 'U', 'us', 'state')},
                         geometry=roads.geometry.values, crs=CRS).clip(ground)
places = gpd.read_file(f'zip://{SRC}/cb_2025_38_place_500k.zip', bbox=BOX.bounds).to_crs(CRS)
towns = gpd.GeoDataFrame({'name': places.NAME.values}, geometry=places.geometry.values, crs=CRS).clip(ground)
us85 = roads[roads.name == 'US Hwy 85'].geometry.union_all()
x = route.intersection(us85)
HWY85 = min(getattr(x, 'geoms', [x]), key=lambda p: route.project(p))    # the first crossing below the rupture
print(f'Highway 85 crossing {km(HWY85):.2f} km below the rupture')

# ---- chloride classes: one fixed scale for every cut, in mg/L
BREAKS = [25, 250, 1000, 10000]
CLASS = ['Under 25', '25 to 250', '250 to 1,000', '1,000 to 10,000', 'Over 10,000']
cls = lambda v: 1 + sum(v >= b for b in BREAKS)
num = lambda v: f'{v:,.0f}' if v >= 100 else f'{v:g}'

points, reaches = [], []
def point(geom, kind, first, last, title, lines, source, chloride=None, ring=0):
    lines = [l for l in lines if l] + [''] * 7
    points.append(dict(kind=kind, first=first, last=last, cls=cls(chloride) if chloride is not None else 0, ring=ring,
                       title=title, l1=lines[0], l2=lines[1], l3=lines[2], l4=lines[3], l5=lines[4], l6=lines[5], l7=lines[6], source=source, geometry=geom))

def reach(a, b, kind, first, last, title, why, source, c=0):
    reaches.append(dict(kind=kind, cls=c, first=first, last=last, title=title, why=why, source=source,
                        geometry=substring(route, a, b)))

def estimate(a, va, b, vb, n, why, source):
    """Chloride between two samples of one campaign, straight-line along the stream, cut where it crosses a class."""
    stops = sorted({a, b, *(a + (t - va) / (vb - va) * (b - a) for t in BREAKS if min(va, vb) < t < max(va, vb))})
    for s, e in zip(stops, stops[1:]):
        mid = va + ((s + e) / 2 - a) / (b - a) * (vb - va)
        reach(s, e, 'estimated', n, n, f'Estimated chloride, {CLASS[cls(mid) - 1].lower()} mg/L', why, source, cls(mid))

at = lambda lon, lat: gpd.GeoSeries([Point(lon, lat)], crs='EPSG:4326').to_crs(CRS).iloc[0]

# ---- the gauges and what they recorded
gz = pd.read_csv(SRC / 'gauges.rdb', sep='\t', comment='#', dtype=str).iloc[1:]
gz = {r.site_no: at(float(r.dec_long_va), float(r.dec_lat_va)) for r in gz.itertuples()}
GAUGE_AT = route.project(gz['06331000'])
cl = pd.read_csv(SRC / 'gauge-chloride.csv', low_memory=False)
cl = cl[(cl.MonitoringLocationIdentifier == 'USGS-06331000') & cl.ResultMeasureValue.notna()].copy()
cl['v'] = pd.to_numeric(cl.ResultMeasureValue, errors='coerce')
cl = cl.dropna(subset=['v']).sort_values('ActivityStartDate')
before = cl[cl.ActivityStartDate < '2014-08-17']
record = (f'{len(cl)} chloride samples on record, {cl.ActivityStartDate.min()[:4]} to {cl.ActivityStartDate.max()[:4]}; '
          f'median before the rupture {num(before.v.median())} mg/L, highest before it {num(before.v.max())}')
gv = lambda d: float(cl.loc[cl.ActivityStartDate == d, 'v'].iloc[0])
point(gz['06331000'], 'gauge', 1, len(CUTS), 'Little Muddy River Gauge', ['USGS station 06331000, Little Muddy River below Cow Creek',
      f'{km(gz["06331000"]):.1f} km below the rupture along the mapped stream', 'Flow on record since 1954'], GAUGE)
for d, n, note in [('2014-10-20', cut('october'), 'The highest chloride in the station\'s record; the complaint reports the sample also carried the isotope signature of produced water'),
                   ('2015-01-16', cut('discovery'), 'Ten days after the pipeline was shut in'),
                   ('2015-03-10', cut('response'), 'During spring runoff')]:
    point(gz['06331000'], 'sample', n, n, 'Little Muddy River Gauge', [f'Chloride {num(gv(d))} mg/L, {d}', note, record,
          'Measured: USGS water sample at station 06331000'], GAUGE, chloride=gv(d))
latest = cl.iloc[-1]
since = cl[cl.ActivityStartDate >= '2018-01-01']
point(gz['06331000'], 'sample', cut('present'), cut('present'), 'Little Muddy River Gauge',
      [f'Chloride {num(latest.v)} mg/L, {latest.ActivityStartDate}, the latest sample on record',
       f'{len(since)} samples since 2018: {num(since.v.min())} to {num(since.v.max())} mg/L, median {num(since.v.median())}', record,
       'Measured: USGS water samples at station 06331000. The station is below other oil and gas activity too, and no study attributes its recent values'],
      GAUGE, chloride=float(latest.v))
point(gz['06330515'], 'gauge', cut('response'), cut('june-2015'), 'Temporary Blacktail Creek Gauge',
      ['USGS station 06330515, Blacktail Creek near Marmon, March to November 2015',
       'No flow on 129 of the 256 days it recorded, the creek dammed and the groundwater pumped',
       f'{km(gz["06330515"]):.1f} km below the rupture along the mapped stream'], TEMP_GAUGE)

# ---- the rupture, the discovery, and the first samples
point(RUPTURE, 'rupture', cut('rupture'), len(CUTS), 'The Rupture', ['Reported location of the break in the produced water pipeline',
      'Ruptured about midnight on 2014-08-16 to 17 and leaked until the line was shut in on 2015-01-06',
      'About 700,000 barrels (29.4 million gallons) of produced water',
      '178 feet from the creek in the court record; about 70 m in the USGS studies',
      'Location: North Dakota incident report 20150107160242'], INCIDENT)
point(route.interpolate(0), 'event', cut('rupture'), cut('rupture'), 'Where the Release Reached the Creek',
      ['Aerial photographs of 2014-09-07 and 09-16 show the creek discolored below the rupture and not above it',
       'How far downstream the discoloration ran is not recorded', 'Later photographs, to 2014-12-10, show the same',
       'Place: the point of the mapped creek nearest the reported rupture; the photographs are described in the complaint and were not seen for this map'], COMPLAINT)
point(HWY85, 'event', cut('discovery'), cut('discovery'), 'Highway 85 Crossing', ['On the afternoon of 2015-01-06 the creek was seen flowing here while the land around it was frozen',
      'A pipeline operator tasted the water and found it salty; the line was shut in that evening',
      'Place: where the stream line crosses US Highway 85'], JFS)
point(route.interpolate(CONFLUENCE), 'sample', cut('discovery'), cut('discovery'), 'Confluence With the Little Muddy River',
      ['Chloride 76,976 mg/L, 2015-01-07', 'One of four samples taken the day the spill was reported',
       'The state stream standard is 250 mg/L as a 30-day average',
       'Measured: sample reported in the Joint Factual Statement; placed at the confluence, where it says the sample was taken'], JFS, chloride=76976)

# ---- the USGS campaigns: February and June 2015, June 2016, June 2017
T = SRC / 'csv' / 'Blacktail Creek CSV files'
if not T.exists():
    zipfile.ZipFile(SRC / 'Blacktail Creek CSV files.zip').extractall(SRC / 'csv')
read = lambda f: pd.read_csv(T / f, encoding='latin-1', dtype=str).apply(lambda c: c.str.strip())
sites, ions, radium = read('Table-S02-Site-Locations.csv'), read('Table-S05-Cation-Anions-Trace.csv'), read('Table-S06-Radium-Analysis.csv')
radium['Site'] = radium.Site.str.replace('Spill site', 'Spill Site')
year = lambda d: d[-4:] + ('-02' if d.startswith('02') else '-06')
for t in (sites, ions, radium):
    t['when'] = t['Sampling Date'].map(year)
val = lambda s: float(s.split('±')[0]) if s not in ('ND', '') and not s.startswith('<') else None
NAMES = {'BCR': 'Upstream Reference, Blacktail Creek', 'Spill Site': 'Spill Site, 0.1 km Below the Rupture', '4.7 km': 'Site 4.7 km',
         '7.2 km (1)': 'Site 7.2 km', 'LMR': 'Upstream Reference, Little Muddy River', '22.9 km (1)': 'Site 22.9 km, at the Gauge',
         '43.8 km': 'Site 43.8 km, at Williston', '7.2 km GW seep': 'Bank Seep at Site 7.2 km', 'BCR GW seep': 'Bank Seep at the Upstream Reference'}
REF = {'Spill Site': 'BCR', '4.7 km': 'BCR', '7.2 km (1)': 'BCR', '22.9 km (1)': 'LMR', '43.8 km': 'LMR', '7.2 km GW seep': 'BCR GW seep'}
CAMPAIGN = {'2015-02': (cut('february'), 'February 2015, under ice', C2017), '2015-06': (cut('june-2015'), 'June 2015', C2017),
            '2016-06': (cut('june-2016'), 'June 2016', C2021), '2017-06': (cut('june-2017'), 'June 2017', C2021)}
measured = {}
for when, (n, label, paper) in CAMPAIGN.items():
    chloride = {r.Site: val(r._4) for r in ions[ions.when == when].itertuples()}        # _4: Cl (mg/L)
    ra = {(r.Site, r.Matrix): val(r._12) for r in radium[radium.when == when].itertuples()}   # _12: Ra-226 (Bq/kg)
    for s in sites[sites.when == when].itertuples():
        if s.Site not in NAMES or chloride.get(s.Site) is None:
            continue
        lat, lon = s._4, s._5                                   # the table heads latitude (X), longitude (Y)
        if lat == 'ND':                                         # the Little Muddy reference in 2017: its 2016 place
            prev = sites[(sites.Site == s.Site) & (sites.when == '2016-06')].iloc[0]
            lat, lon = prev.iloc[3], prev.iloc[4]
        p = at(float(lon), float(lat))
        v, ref = chloride[s.Site], REF.get(s.Site)
        seep = 'seep' in s.Site
        lines = [f'Chloride {num(v)} mg/L, {label}' + (', in water seeping from the bank' if seep else '')]
        if ref:
            lines.append(f'{num(chloride[ref])} mg/L at the {"reference seep upstream" if seep else "upstream reference"} in the same campaign')
        dup = chloride.get(s.Site.replace('(1)', '(2)')) if '(1)' in s.Site else None
        if dup:
            lines.append(f'Duplicate sample: {num(dup)} mg/L')
        ring = 0
        for (site, matrix), r in ra.items():
            if site == s.Site and r is not None:
                up = ra.get((REF.get(site, ''), 'sediment')) if matrix == 'sediment' else None
                what = ('Sediment at the seep' if seep else 'Bed sediment') if matrix == 'sediment' else 'Floodplain sediment, {} to {} cm deep,'.format(*re.findall(r'\d+', matrix))
                lines.append(f'{what} radium-226 {num(r)} Bq/kg' + (f'; {num(up)} at the upstream reference' if up else ''))
                # ringed where radium is more than three times the upstream reference of the same campaign (the 2016
                # floodplain cores had no reference core: three times the highest reference value of any campaign)
                ring = max(ring, int(r > 3 * (up or 32)))
        lines.append(f'{km(p):.1f} km below the rupture along the mapped stream' if ref and not seep and p.distance(route) < 300 else '')
        lines.append('Measured: USGS data release, doi:10.5066/P961J30G')
        point(p, 'seep' if seep else 'sample', n, n, NAMES[s.Site], lines, paper, chloride=v, ring=ring)
        measured[(when, s.Site)] = (route.project(p), v)

# ---- reaches
entry_note = 'It begins where the creek passes nearest the reported rupture.'
reach(0, GAUGE_AT, 'inferred', cut('october'), cut('october'), 'Produced Water Passed Here; Concentration Unknown',
      'Produced water had reached the Little Muddy gauge by 2014-10-20, where the sample of that day was the highest chloride in the '
      'station\'s record. The route between the rupture and the gauge is inferred from the connected stream; nothing was measured along it, '
      'and the sample does not show that every part of it was affected at once.', COMPLAINT)
reach(0, CONFLUENCE, 'inferred', cut('december'), cut('december'), 'Produced Water Passed Here; Concentration Unknown',
      'On 2014-12-10 an aerial photograph showed the creek under ice above the rupture and open below it, and a landowner downstream reported the '
      'creek running rusty from October until the line was shut in. On 2015-01-07 the creek held brine as far as the confluence. '
      'Nothing was measured in December; how far below the confluence the water was affected then is not recorded.', JFS)
reach(0, CONFLUENCE, 'estimated', cut('discovery'), cut('discovery'), 'Estimated chloride, over 10,000 mg/L',
      'Three samples of 2015-01-07 in Blacktail Creek held 53,983 to 91,971 mg/L of chloride, and a fourth at the confluence 76,976. '
      'The court record does not say where on the creek the three were taken, so the reach between the rupture and the confluence is marked from them as a whole.', JFS, 5)
reach(CONFLUENCE, GAUGE_AT, 'inferred', cut('discovery'), cut('discovery'), 'Produced Water Passed Here; Concentration Unknown',
      'Brine was at the confluence on 2015-01-07, and the gauge downstream measured 134 mg/L of chloride on 01-16, against a median of '
      f'{num(before.v.median())} before the rupture. Nothing was measured between them.', JFS)
CLEANUP = 3000
reach(0, CLEANUP, 'cleanup', cut('february'), cut('court'), 'The Cleanup Reach',
      'About 3 km of creek below the rupture were dammed (eleven dams by 2017), the stream water was led around the contaminated ground, and the '
      'groundwater was pumped. Water sampled here is not the creek\'s own, so no estimate is carried through this reach. Its length is from '
      'the 2021 study; its ends are approximate.', C2021)
why_est = ('Estimated between two USGS samples of the same campaign, straight-line by stream distance. Upstream of the first lies the cleanup '
           'reach, where the creek was dammed and pumped; no estimate is made there or below the confluence.')
for when in ('2015-02', '2015-06', '2017-06'):
    n, label, paper = CAMPAIGN[when]
    (a, va), (b, vb) = measured[(when, '4.7 km')], measured[(when, '7.2 km (1)')]
    estimate(a, va, b, vb, n, why_est, paper)
a, _ = measured[('2015-02', '7.2 km (1)')]
reach(CONFLUENCE, GAUGE_AT, 'inferred', cut('february'), cut('february'), 'Produced Water Passed Here; Concentration Unknown',
      'In February 2015 chloride at the gauge was 123 mg/L, against 15.4 at the Little Muddy reference above the confluence, and the study '
      'reports the spill\'s signature as far as the gauge. The Little Muddy dilutes what Blacktail Creek delivers, so no figure is estimated between the confluence and the gauge.', C2017)

# ---- the layers
frame = lambda rows: gpd.GeoDataFrame(rows, geometry='geometry', crs=CRS)
layers = {
    'streams': (streams, CITE_NHD.format('Streams')),
    'water': (water, CITE_NHD.format('Water bodies')),
    'route': (frame([dict(name='Rupture to the Missouri River', km=round(route.length / 1000, 2), confluence_km=round(CONFLUENCE / 1000, 2),
                          gauge_km=round(GAUGE_AT / 1000, 2), geometry=route)]),
              CITE_NHD.format('The stream line from the point nearest the reported rupture to the Missouri, joined from the flowlines')),
    'roads': (roads, 'Highways: U.S. Census Bureau, TIGER/Line 2025, Primary and Secondary Roads\nU.S. Census Bureau, TIGER/Line Shapefiles 2025, '
              f'tl_2025_38_prisecroads.zip. https://www2.census.gov/geo/tiger/TIGER2025/PRISECROADS/ . NAD 83. Pulled {pulled(SRC / "tl_2025_38_prisecroads.zip")}.'),
    'towns': (towns, 'Towns: U.S. Census Bureau, 2025 Cartographic Boundary Files\nU.S. Census Bureau, 2025 Cartographic Boundary Files, places of North Dakota, '
              f'1:500,000, cb_2025_38_place_500k.zip. https://www2.census.gov/geo/tiger/GENZ2025/shp/ . NAD 83. Pulled {pulled(SRC / "cb_2025_38_place_500k.zip")}.'),
    'points': (frame(points), 'Measurements and events: USGS data release, USGS gauge records, the court record, and the state incident report\n'
               + '\n'.join([CITE_RELEASE, CITE_WQP, CITE_COURT, CITE_INCIDENT])),
    'reaches': (frame(reaches), 'Estimated and inferred reaches: compiled by David A. Valerio from the samples and records in the points layer, along the NHD stream line\n'
                + '\n'.join([CITE_RELEASE, CITE_WQP, CITE_COURT])),
    'study_area': (frame([dict(name='The Blacktail Creek Spill', geometry=ground)]), 'Extent of the map'),
}
gpkg = OUT / 'Blacktail Creek Spill.gpkg'
gpkg.unlink(missing_ok=True)
for name, (g, cite) in layers.items():
    g = g[~g.geometry.is_empty & g.geometry.notna()]
    g.to_file(gpkg, layer=name, driver='GPKG', engine='pyogrio')
    print(f'{name:12} {len(g):5}', flush=True)
con = sqlite3.connect(gpkg)
for name, (_, cite) in layers.items():
    con.execute('update gpkg_contents set description = ? where table_name = ?', (cite, name))
con.commit()
assert con.execute('pragma integrity_check').fetchone()[0] == 'ok'
con.close()

# ---- elevation: the tile's window at 10 m in UTM zone 13N
with rasterio.open(SRC / 'USGS_13_n49w104_20260722-window.tif') as src:
    transform, w, h = calculate_default_transform(src.crs, CRS, src.width, src.height, *src.bounds, resolution=10)
    z = np.zeros((h, w), dtype=np.float32)
    reproject(rasterio.band(src, 1), z, dst_transform=transform, dst_crs=CRS, resampling=Resampling.bilinear)
with rasterio.open(OUT / 'Elevation 10m.tif', 'w', driver='GTiff', width=w, height=h, count=1, dtype='float32', crs=CRS,
                   transform=transform, compress='deflate', predictor=3, tiled=True, blockxsize=512, blockysize=512) as dst:
    dst.write(z, 1)
    dst.update_tags(TIFFTAG_IMAGEDESCRIPTION='Elevation: USGS 3DEP 1/3 arc-second DEM, tile n49w104, published 2026-07-29, at 10 m\n'
                    'U.S. Geological Survey, 3D Elevation Program, 1/3 arc-second seamless DEM, USGS_13_n49w104_20260722.tif, published 2026-07-29. '
                    'https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/historical/n49w104/USGS_13_n49w104_20260722.tif . '
                    f'Resampled to 10 m in UTM zone 13N. Pulled {pulled(SRC / "USGS_13_n49w104_20260722-window.tif")}.')
print('Elevation 10m.tif', z.shape)

# ---- the dated pictures fetch_imagery.py read, as they are
import shutil
(OUT / 'Imagery').mkdir(exist_ok=True)
for tif in sorted((SRC / 'imagery').glob('* NAIP.tif')):
    shutil.copyfile(tif, OUT / 'Imagery' / tif.name)
print('Imagery', len(list((OUT / 'Imagery').glob('*.tif'))))

# what the cuts hold, for a look
p = frame(points)
for n, name in enumerate(CUTS, 1):
    shown = p[(p['first'] <= n) & (p['last'] >= n)]
    r = [x for x in reaches if x['first'] <= n <= x['last']]
    print(f'{n:2} {name:10} points {len(shown):2}  reaches {", ".join(sorted({x["kind"] for x in r})) or "none"}')
