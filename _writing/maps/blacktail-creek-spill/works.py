"""The Blacktail Creek Spill: the remediation works, the site boundary and the sampled places, added to the project's data.

    uv run --project _writing/print --with pymupdf --with opencv-python-headless --with scipy --with openpyxl \
        python _writing/maps/blacktail-creek-spill/works.py <sources folder> <out folder>

The sources folder holds the documents as received, under the names in the project's Sources/ folder: the three
control measures maps Stantec drew for Meadowlark Midstream (2015-02-16, 2015-03-14 and 2015-04-04) and Stantec's table
of groundwater detections and the removal assessment report, all from EPA's response archive for the spill, and the consent decree. Reads the project's
GeoPackage in Drive without touching it and writes into the out folder (never into Drive) the same GeoPackage with
four layers more, each in UTM zone 13N with its citation in its description:

  works         points: interceptor trenches and sumps, extraction wells, monitoring wells, dams, boom, skimmers, and
                the rupture with what the record says of its depth
  works_lines   the hydraulic wall, the produced water pipeline, and the outlines of excavation and visual impacts
  works_areas   the soil containment cells and the consent decree's remediation boundary
  stations      one point for each sampled place, with the samples taken there (duplicates too) and the class of the highest

Nothing is drawn by hand. The three maps share one frame, drawn over the 2014 NAIP photograph, so each is placed by
matching its page against the project's copy of that photograph (about 1,500 matched points, a quarter of a pixel
apart on average); symbols and labels are read from the PDFs' own drawing, and the two things printed into their
background picture (the containment cells and the yellow outlines) are read from its colours. The consent decree's
boundary is read from the red line of its Appendix C, the figure placed against the project's photographs the same way
(about 25 matched points, within some 20 m).
"""
import json, re, shutil, sqlite3, sys
from pathlib import Path

import cv2
import geopandas as gpd
import numpy as np
import openpyxl
import pymupdf
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds, transform as window_transform
from scipy.optimize import linear_sum_assignment
from shapely.geometry import LineString, Point, Polygon

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from drive import gis, pulled  # noqa: E402

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
PROJECT = Path(gis('Blacktail Creek Spill'))
CRS = 'EPSG:32613'
EPA = 'https://response.epa.gov/sites/9716/files/'
MAPS = {'2015-02-16': ('Operations Site Map 2015-02-17.pdf', EPA + '2015.02.17_Operations%20Site%20Map.pdf'),
        '2015-03-14': ('Operations Site Map 2015-03-15.pdf', EPA + '2015.03.15_Operations%20Site%20Map.pdf'),
        '2015-04-04': ('Control Measures Map 2015-04-04.pdf', EPA + '2015.04.06%20-%20Control%20Measures%20Map.PDF')}
REPORT = EPA + '0001-1505-05%20Blacktail%20Creek%20Removal%20Assessment%20Report-FinalAll.pdf'
GW = EPA + 'Stantec_GroundwaterDetections_All.xlsx'
DECREE = 'https://www.justice.gov/enrd/consent-decree/file/1422086/dl'
FRAME = pymupdf.Rect(54, 45, 1170, 553)                 # the map frame on each page, in points
sift = cv2.SIFT_create(nfeatures=40000)


def register(image, naip, window=None, factor=1, similar=False):
    """The affine from an image's pixels to UTM, by matching it against a NAIP photograph of the project."""
    with rasterio.open(PROJECT / 'Imagery' / naip) as src:
        if window:
            w = from_bounds(*window, src.transform)
            a, t = src.read([1, 2, 3], window=w), window_transform(w, src.transform)
        else:
            a = src.read([1, 2, 3], out_shape=(3, src.height // factor, src.width // factor), resampling=Resampling.average)
            t = src.transform * src.transform.scale(factor, factor)
    ground = cv2.cvtColor(np.moveaxis(a, 0, -1), cv2.COLOR_RGB2GRAY)
    ka, da = sift.detectAndCompute(image, None)
    kb, db = sift.detectAndCompute(ground, None)
    good = [m for m, n in cv2.BFMatcher().knnMatch(da, db, k=2) if m.distance < 0.8 * n.distance]
    p, q = np.float32([ka[m.queryIdx].pt for m in good]), np.float32([kb[m.trainIdx].pt for m in good])
    A, inl = (cv2.estimateAffinePartial2D if similar else cv2.estimateAffine2D)(p, q, method=cv2.RANSAC, ransacReprojThreshold=3)
    keep = inl.ravel() == 1
    miss = np.hypot(*((p[keep] @ A[:, :2].T + A[:, 2]) - q[keep]).T).mean() * t.a
    return (lambda x, y: t * (A[0, 0] * x + A[0, 1] * y + A[0, 2], A[1, 0] * x + A[1, 1] * y + A[1, 2])), int(keep.sum()), miss


def page(date):
    """A control measures map: its page, the page-to-UTM function, its marker glyphs, labels and drawings inside the frame."""
    p = pymupdf.open(SRC / MAPS[date][0])[0]
    z = 1.45                                             # about the photograph's 1.5 m to a pixel
    pm = p.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(FRAME.x0, FRAME.y0, FRAME.x1, 470), alpha=False)
    grey = cv2.cvtColor(np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, 3), cv2.COLOR_RGB2GRAY)
    to, n, miss = register(grey, '2014-08-14 NAIP.tif', window=(599480, 5359622, 604280, 5364022))
    assert n > 1000 and miss < 1, (date, n, miss)
    print(f'{date}: placed on {n} matched points, {miss:.2f} m apart on average', flush=True)
    utm = lambda x, y: to((x - FRAME.x0) * z, (y - FRAME.y0) * z)
    glyphs, labels = [], []
    for b in p.get_text('dict')['blocks']:
        for line in b.get('lines', []):
            for s in line['spans']:
                x, y = (s['bbox'][0] + s['bbox'][2]) / 2, (s['bbox'][1] + s['bbox'][3]) / 2
                if FRAME.contains(pymupdf.Point(x, y)):
                    (glyphs if 'ESRI' in s['font'] else labels).append((s['text'].strip(), s['color'], x, y))
    tone = lambda c: tuple(round(v, 2) for v in (c or ()))
    draws = []
    for d in p.get_drawings():
        r = d['rect']
        if not FRAME.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)):
            continue
        pts = []
        for it in d['items']:
            if it[0] == 'l':
                pts += [it[1], it[2]]
            elif it[0] == 're':
                pts += [it[1].tl, it[1].tr, it[1].br, it[1].bl, it[1].tl]
            elif it[0] == 'qu':
                pts += [it[1].ul, it[1].ur, it[1].lr, it[1].ll, it[1].ul]
        draws.append(dict(col=tone(d.get('color')), fill=tone(d.get('fill')), lw=round(d.get('width') or 0, 2), n=len(d['items']),
                          at=((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2), size=r.width, pts=[(q.x, q.y) for q in pts]))
    return p, utm, glyphs, labels, draws


def named(points, labels, offset=(0, 0)):
    """Each symbol's label: the one-to-one pairing with the least total distance, the label looked for at an offset."""
    if not points or not labels:
        return {}
    d = np.array([[np.hypot(x + offset[0] - lx, y + offset[1] - ly) for _, lx, ly in labels] for x, y in points])
    return {i: labels[j][0] for i, j in zip(*linear_sum_assignment(d))}


def picture(p, clip, z):
    pm = p.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=clip, alpha=False)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, 3).astype(int)


def groundwater():
    """What Stantec's table of detections holds for each monitoring well: benzene, sodium and boron, with the day."""
    out = {}
    wb = openpyxl.load_workbook(SRC / 'Stantec Groundwater Detections.xlsx', read_only=True, data_only=True)
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        head = next(i for i, r in enumerate(rows) if r and r[0] == 'Sample Name')
        for r in rows[head + 1:]:
            if r and r[2] and r[4] and str(r[4]).strip() in ('Benzene', 'Sodium', 'Boron') and re.match(r'MW-?\d+$', str(r[2])):
                well = 'MW-' + re.sub(r'\D', '', str(r[2])).zfill(3)
                value = re.match(r'[\d.]+', str(r[5]).strip()).group(0)               # a laboratory qualifier after the number
                out.setdefault(well, {}).setdefault(str(r[4]).strip(), []).append((str(r[1])[:10], float(value), str(r[6]).replace('ug/l', 'µg/L').replace('mg/l', 'mg/L')))
    return out


num = lambda v: f'{v:,.0f}' if v >= 100 else f'{v:g}'
points, lines, areas = [], [], []
ON = "the contractor's control measures map of {}"


def point(xy, kind, title, texts, source, **more):
    points.append(dict(kind=kind, title=title, **{f'l{i + 1}': t for i, t in enumerate(texts)}, source=source, geometry=Point(xy), **more))


# ---- the three maps: what each shows of the trenches, then the works as the last of them has them
history, at_feb = {}, {}
for date in MAPS:
    p, utm, glyphs, labels, draws = page(date)
    U = lambda q: utm(*q)
    mark = lambda ch, colour: [(x, y) for t, c, x, y in glyphs if t == ch and c == colour]
    squares = [d for d in draws if d['col'] == (0, 0, 0) and d['lw'] == 5.04 and d['n'] == 1 and d['size'] < 9]
    status = {(1.0, 0.67, 0.0): 'installed', (1.0, 0.33, 0.0): 'partly built', (0.51, 0.51, 0.51): 'removed'}   # others are proposed
    inner = lambda d: next((e['col'] for e in draws if e['lw'] == 1.92 and e['n'] == 1 and np.hypot(e['at'][0] - d['at'][0], e['at'][1] - d['at'][1]) < .5), None)
    its = [(t.replace('& ', ''), x, y) for t, _, x, y in labels if re.match(r'(& )?IT-\d+$', t)]
    names = named([d['at'] for d in squares], [(t, x, y) for t, _, x, y in labels if re.match(r'(& )?IT-', t) and 'IT-001' not in t])
    for i, d in enumerate(squares):
        if names.get(i, '').startswith('IT-0') and inner(d) in status:
            history.setdefault(names[i].replace('& ', ''), {})[date] = (status[inner(d)], U(d['at']))
    # IT-001 and IT-002 are one thick line by the break, under one label
    both = next(((x, y) for t, _, x, y in labels if 'IT-001' in t), None)
    line = [d for d in draws if d['col'] == (1.0, 0.67, 0.0) and d['lw'] == 1.92 and d['n'] > 20 and both and np.hypot(d['at'][0] - both[0], d['at'][1] - both[1]) < 40]
    if line:
        history.setdefault('IT-001 and IT-002', {})[date] = ('installed', U(line[0]['at']))
    dams = mark('Ú', 0x70ff)
    dam_names = named(dams, [(t, x, y) for t, _, x, y in labels if t.startswith('SCD')])
    for i, q in enumerate(dams):
        at_feb.setdefault('dams', []).append((date, dam_names.get(i, ''), U(q)))
    if date == '2015-02-16':
        wells = mark('!', 0xc500ff)
        ids = named(wells, [(t, x, y) for t, _, x, y in labels if t.startswith('MW-')], offset=(23, -12))   # a label stands up and to the right of its well
        results = groundwater()
        for i, q in enumerate(wells):
            texts = [f'Shown on {ON.format(date)}']
            for what, rows in results.get(ids[i], {}).items():
                texts += [f'{what} {num(v)} {unit}, {day}' for day, v, unit in rows]
            if ids[i] in results:
                texts.append("Results: the contractor's table of groundwater detections, 2015-01-14 to 02-11")
            point(U(q), 'monitoring', f'Monitoring Well {ids[i]}', texts, GW if ids[i] in results else MAPS[date][1])
        # the outlines of excavation and of visual impacts are printed into the map's picture, in yellow
        clip, z = pymupdf.Rect(110, 215, 215, 330), 11
        im = picture(p, clip, z)
        yellow = ((im[:, :, 0] > 190) & (im[:, :, 1] > 190) & (im[:, :, 2] < 110) & (abs(im[:, :, 0] - im[:, :, 1]) < 45)).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(yellow)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < 40 or st[i, 1] + st[i, 3] > im.shape[0] * 0.8:      # specks, and the cells' own outline below
                continue
            for c in cv2.findContours((lab == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
                k = cv2.approxPolyDP(c, 2.5, True)[:, 0, :]
                if len(k) >= 3:
                    lines.append(dict(kind='impact', title='Outlines of Excavation and Visible Impacts', source=MAPS[date][1], why=(
                        f'Drawn on {ON.format(date)} as the extent of excavation on 2015-01-24 and of visual impacts on 2015-01-26. '
                        'The two cannot be told apart in the published map, and parts lie hidden under its labels. EPA\'s photograph '
                        'log records the overland brine flow area excavated to 12 inches below ground by 2015-01-24.'),
                        geometry=LineString([U((clip.x0 + x / z, clip.y0 + y / z)) for x, y in list(k) + [k[0]]])))
        planned = next(LineString([U(q) for q in d['pts']]) for d in draws if d['col'] == (1.0, 0.98, 0.52) and d['size'] > 20)
    if date == '2015-04-04':
        for q, name in zip(sorted(mark('!', 0xffff)), ['EX-008'] + [f'EX-00{i}' for i in range(1, 8)]):   # southwest to northeast, by the map's leader lines
            point(U(q), 'extraction', f'Groundwater Extraction Well {name}',
                  ['One of eight along the hydraulic wall', f'Shown on {ON.format("2015-03-14")} and on that of 2015-04-04'], MAPS[date][1])
        for q in mark('Æ', 0xff0000):
            point(U(q), 'skimmer', 'Oil Skimmer', [f'Marked "Oil Shark" on {ON.format(date)}'], MAPS[date][1])
        for q in mark('H', 0x0):
            point(U(q), 'boom', 'Containment Boom', [f'Shown on {ON.format(date)}'], MAPS[date][1])
        wall = next(LineString([U(q) for q in d['pts']]) for d in draws if d['col'] == (0.77, 0.0, 1.0) and d['n'] == 1)
        lines.append(dict(kind='wall', title='Hydraulic Wall', source=MAPS[date][1], geometry=wall, why=(
            f'Marked "Hydraulic Wall Completed to Date", 533 feet, on {ON.format(date)}, with eight extraction wells along it '
            f'({wall.length / 0.3048:,.0f} feet as drawn). The map of 2015-02-16 marks the same line, about {planned.length / 0.3048:,.0f} '
            'feet long, as "Hydraulic Containment".')))
        for d in draws:
            if d['col'] == (0, 0, 0) and d['lw'] == 1.44:
                lines.append(dict(kind='pipeline', title='Produced Water Pipeline', source=MAPS[date][1], geometry=LineString([U(q) for q in d['pts']]),
                                  why=f'Marked "Existing Pipeline" on {ON.format(date)}, from the pipeline system the operator supplied.'))
        # the containment cells are printed into the map's picture, hatched in orange
        clip, z = pymupdf.Rect(90, 300, 240, 400), 6
        im = picture(p, clip, z)
        orange = ((im[:, :, 0] > 215) & (im[:, :, 1] > 140) & (im[:, :, 1] < 200) & (im[:, :, 2] < 70)).astype(np.uint8)
        orange = cv2.morphologyEx(orange, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
        for c in cv2.findContours(orange, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            (_, (w, h), _), big = cv2.minAreaRect(c), cv2.contourArea(c) > 1500
            if big and min(w, h) > 0.5 * max(w, h):          # a cell is nearly square; the long orange mark is the trench by the break
                box = cv2.boxPoints(cv2.minAreaRect(c)) / z + np.array([clip.x0, clip.y0])
                areas.append(dict(kind='cell', title='Soil Containment Cell', source=MAPS[date][1], geometry=Polygon([U(q) for q in box]), why=(
                    f'Marked "Containment Cell", beside the soil containment berm, on {ON.format(date)}. The map of 2015-02-16 notes a cell '
                    'under construction, 95% complete, its liner installed.')))

for name, seen in sorted(history.items()):
    first, last = min(seen), max(seen)
    state, xy = seen[last]
    was = [f'{d}: {s}' for d, (s, _) in sorted(seen.items())]
    gone = next((d for d in sorted(seen) if seen[d][0] == 'removed'), None)
    texts = [f'Removed by {gone}' if gone else f'Installed, as of {last}', "On the contractor's control measures maps, " + '; '.join(was),
             'All interceptor trenches had 24-hour pumping, by the maps of 2015-03-14 and 2015-04-04']
    plural = ' and ' in name
    point(xy, 'trench-removed' if gone else 'trench', f'Interceptor Trench{"es" if plural else ""} and Sump{"s" if plural else ""} {name}', texts, MAPS[last][1])
# dams: each place once, with the maps that show it
dams = []
for date, name, xy in at_feb['dams']:
    for d in dams:
        if np.hypot(d['xy'][0] - xy[0], d['xy'][1] - xy[1]) < 15:
            d['dates'].append(date)
            d['name'] = d['name'] or name
            break
    else:
        dams.append(dict(xy=xy, name=name, dates=[date]))
for d in dams:
    point(d['xy'], 'dam', 'Containment Dam' + (f' {d["name"]}' if d['name'] else ''),
          ["Shown on the contractor's control measures map" + ('s of ' if len(d['dates']) > 1 else ' of ') + ', '.join(d['dates']),
           "EPA's removal assessment of April 2015 calls these secondary containment and underflow dams"], MAPS[d['dates'][-1]][1])

# ---- the rupture, with what the record says of depth
old = gpd.read_file(PROJECT / 'Blacktail Creek Spill.gpkg', layer='points', engine='pyogrio')
r = old[old.kind == 'rupture'].iloc[0]
point((r.geometry.x, r.geometry.y), 'rupture', 'The Rupture',
      ['Ruptured about midnight on 2014-08-16 to 17 and leaked until the line was shut in on 2015-01-06',
       'About 700,000 barrels (29.4 million gallons) of produced water, by the court record',
       "About 6 feet below grade and about 300 feet from the creek, by EPA's removal assessment of April 2015; 178 feet from the creek in the court record",
       'The overland brine flow area had been excavated to 12 inches below ground by 2015-01-24',
       'Six test pits were dug on 2015-01-25 to find where oil had moved below ground',
       'Location: North Dakota Department of Health, Incident 20150107160242'], REPORT)

# ---- the consent decree's boundary: the red line of Appendix C
decree = pymupdf.open(SRC / 'Consent Decree.pdf')
fig = decree.extract_image(decree[87].get_images()[0][0])
im = cv2.imdecode(np.frombuffer(fig['image'], np.uint8), cv2.IMREAD_COLOR)
best = None
for naip in ('2016-07-24 NAIP.tif', '2017-10-04 NAIP.tif', '2021-09-28 NAIP.tif'):
    for s in (1.5, 2.0):
        grey = cv2.cvtColor(cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2GRAY)
        to, n, miss = register(grey, naip, factor=4, similar=True)
        if best is None or n > best[1]:
            best = ((lambda x, y, to=to, s=s: to(x * s, y * s)), n, miss, naip)
to, n, miss, naip = best
assert n >= 20 and miss < 20, (n, miss)
print(f'Appendix C: placed on {n} matched points of {naip}, {miss:.0f} m apart on average', flush=True)
red = ((im[:, :, 2] > 170) & (im[:, :, 1] < 90) & (im[:, :, 0] < 90)).astype(np.uint8)
loop = max(cv2.findContours(red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)
inside = np.zeros_like(red)
cv2.drawContours(inside, [loop], -1, 1, -1)
inside = cv2.erode(inside, np.ones((3, 3), np.uint8))                    # to the middle of the line
loop = max(cv2.findContours(inside, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)
boundary = Polygon([to(x, y) for x, y in cv2.approxPolyDP(loop, 1.2, True)[:, 0, :]])
areas.append(dict(kind='boundary', title='Remediation Site Boundary', source=DECREE, geometry=boundary, why=(
    'The Blacktail remediation site as Appendix C of the consent decree draws it, read from that figure and placed against the aerial '
    f'photographs, to within about 20 m. About {boundary.area / 4046.86:,.0f} acres as traced.')))

# ---- the sampled places: every sample taken at each, and the highest
stations = []
taken = old[old.kind.isin(['sample', 'seep'])].sort_values('first')
for title, g in taken.groupby('title', sort=False):
    rows, texts = [], []
    for x in g.itertuples():
        v = float(re.search(r'Chloride ([\d,.]+) mg/L', x.l1).group(1).replace(',', ''))
        dup = next((m.group(1) for l in (x.l2, x.l3, x.l4) if l for m in [re.match(r'Duplicate sample: ([\d,.]+) mg/L', l)] if m), None)
        rows.append((max(v, float(dup.replace(',', ''))) if dup else v, x))                  # a duplicate counts toward the highest
        texts.append(re.sub(r', in water seeping from the bank$', '', x.l1) + (f'; duplicate sample {dup} mg/L' if dup else ''))
    top, last = max(rows, key=lambda v: v[0]), rows[-1]
    if title.startswith('Little Muddy River Gauge'):                                           # the station's long record, as the points layer sums it up
        texts += [last[1].l2, last[1].l3]
    radium = [(float(m.group(2).replace(',', '')), m.group(1), re.search(r'Chloride [\d,.]+ mg/L, (.*?)(, under ice|, in water.*)?$', x.l1).group(1))
              for _, x in rows for l in (x.l2, x.l3, x.l4, x.l5, x.l6) if l for m in [re.search(r'^(.*?) radium-226 ([\d,.]+) Bq/kg', l)] if m]
    if radium and max(g.ring) == 1:
        v, what, when = max(radium)
        texts.append(f'{what} radium-226 as high as {num(v)} Bq/kg, {when}')
    where = next((l for _, x in rows for l in (x.l3, x.l4, x.l5, x.l6, x.l7) if l and 'along the mapped stream' in l), None)
    texts.append(where or '')
    texts.append(last[1].l7 if title.startswith('Little Muddy') else next(l for l in (last[1].l7, last[1].l6, last[1].l5, last[1].l4, last[1].l3, last[1].l2) if l and l.startswith('Measured')))
    stations.append(dict(kind=g.kind.iloc[0], cls=1 + sum(top[0] >= b for b in (25, 250, 1000, 10000)), ring=int(max(g.ring)), title=title,
                         **{f'l{i + 1}': t for i, t in enumerate([t for t in texts if t][:8])}, source=last[1].source, geometry=top[1].geometry))

# ---- write: the project's GeoPackage with the four layers more
CITE_MAPS = ('Stantec Consulting Services Inc., for Meadowlark Midstream Company, LLC, Control Measures, Figure 5, maps of 2015-02-16, 2015-03-14 and '
             '2015-04-04 (1 inch = 500 feet, NAD 1983 StatePlane North Dakota North), in the U.S. Environmental Protection Agency\'s response archive '
             f'for the Blacktail Creek spill, site 9716, https://response.epa.gov/site/doc_list.aspx?site_id=9716 . Pulled {pulled(*(SRC / f for f, _ in MAPS.values()))}.')
CITE_REPORT = ('Weston Solutions, Inc., for U.S. EPA Region 8, Removal Assessment Report, Blacktail Creek Spill, Williams County, North Dakota, '
               f'April 2015, {REPORT} . Pulled {pulled(SRC / "Removal Assessment Report 2015-04.pdf")}.')
CITE_GW = f'Stantec, Final Groundwater Sampling Results, sampling period 2015-01-14 to 2015-02-11, in the same archive, {GW} . Pulled {pulled(SRC / "Stantec Groundwater Detections.xlsx")}.'
CITE_DECREE = ('United States and State of North Dakota v. Summit Midstream Partners, LLC, No. 1:21-cv-00161 (D.N.D.), Consent Decree, lodged '
               f'2021-08-05, Appendix C, Blacktail Remediation Site Map, {DECREE} . Pulled {pulled(SRC / "Consent Decree.pdf")}.')
frame = lambda rows: gpd.GeoDataFrame(rows, geometry='geometry', crs=CRS)
gpkg = OUT / 'Blacktail Creek Spill.gpkg'
shutil.copyfile(PROJECT / 'Blacktail Creek Spill.gpkg', gpkg)
con = sqlite3.connect(gpkg)
cites = dict(con.execute('select table_name, description from gpkg_contents'))
con.close()
layers = {
    'works': (frame(points), 'Remediation works: the contractor\'s control measures maps of February to April 2015, placed against the 2014 aerial photograph\n'
              + '\n'.join([CITE_MAPS, CITE_GW, CITE_REPORT])),
    'works_lines': (frame(lines), 'Hydraulic wall, pipeline and outlines: the contractor\'s control measures maps of February to April 2015\n' + CITE_MAPS),
    'works_areas': (frame(areas), 'Remediation boundary and containment cells: the consent decree\'s Appendix C and the contractor\'s control measures maps\n'
                    + '\n'.join([CITE_DECREE, CITE_MAPS])),
    'stations': (frame(stations), 'Sampled places: the samples of the points layer at each place, compiled by David A. Valerio\n' + cites['points'].split('\n', 1)[1]),
}
for name, (g, cite) in layers.items():
    g.to_file(gpkg, layer=name, driver='GPKG', engine='pyogrio')
    print(f'{name:12} {len(g):4}  ' + ', '.join(f'{k} {v}' for k, v in g.kind.value_counts().items()), flush=True)
con = sqlite3.connect(gpkg)
for name, (_, cite) in layers.items():
    con.execute('update gpkg_contents set description = ? where table_name = ?', (cite, name))
con.commit()
assert con.execute('pragma integrity_check').fetchone()[0] == 'ok'
con.close()
for s in stations:
    print(s['title'], '|', ' // '.join(s[k] for k in s if k.startswith('l') and s[k])[:300])
