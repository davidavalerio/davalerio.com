"""Data Centers of North Dakota: the print form of the web map nd-data-centers, a 36 × 24 inch poster. Built by the
print engine in the davalerio.com repo: cd _writing/print && uv run build.py <this folder>
The web map (_writing/maps/nd-data-centers.yaml) is the source of truth for the title, credits, legend and colours;
everything tunable is declared here with its default, and settings.json beside this file holds what print has changed.
The state fills the top left, three insets stand beside it (Williston, Bismarck to Underwood, Fargo), and beneath them
are the title block, the list of sites known to exist that cannot be placed, and at the right the legend."""
import csv
import math
from pathlib import Path

import text as T
from printmap import number, color, text, choice, toggle, view, labels, legend, web, INK, STONE

NAME = 'North Dakota Data Centers'
PROJECT = 'North Dakota Data Centers'  # its project in the Drive GIS folder: the data it draws, and where its PDF and PNG go
WEB = 'nd-data-centers'
OUTPUT = 'North-Dakota-Data-Centers-Map'
GPKG = 'North Dakota Data Centers.gpkg'
INSETS = [('williston', 'Williston and Tioga'), ('bismarck', 'Bismarck, Mandan and Center'), ('grandforks', 'Grand Forks'), ('fargo', 'Fargo and Harwood')]

SETTINGS = [
    choice('page', 'Page', 'Page', 'Display 36 × 24', ['Display 36 × 24', 'Tabloid Landscape']),
    view('view', 'State Extent', 'Page', [-100.45, 47.47], 600.0),
    view('inset.williston', 'Williston Inset', 'Page', [-103.36, 48.235], 150.0),
    view('inset.bismarck', 'Bismarck Inset', 'Page', [-101.06, 46.95], 165.0),
    view('inset.grandforks', 'Grand Forks Inset', 'Page', [-97.25, 47.92], 45.0),
    view('inset.fargo', 'Fargo Inset', 'Page', [-96.86, 46.895], 88.0),
    text('title', 'Title', 'Text', web.title),
    text('subtitle', 'Subtitle', 'Text', 'Publicly Documented Sites, Historical, Current and Proposed, as of 2026-12-01'),
    text('credits', 'Credits', 'Text', web.credits('UTM zone 14N, WGS 84  ·  Map by David A. Valerio  ·  {date}')),
    text('unplaced.title', 'Not Located Heading', 'Text', 'Known Sites Not Located'),
    legend(value=web.legend),
    color('site', 'Data Centers', 'Data Centers', web.token('--map-site')),
    color('site.pale', 'Approved Fill', 'Data Centers', web.token('--map-site-pale')),
    color('site.faint', 'Unconfirmed', 'Data Centers', web.token('--map-site-faint')),
    color('site.ended', 'Closed and Cancelled', 'Data Centers', web.token('--map-site-ended')),
    number('site.radius', 'Symbol Size', 'Data Centers', 3.4, 1, 8, 0.1),
    number('site.weight', 'Ring Weight', 'Data Centers', 1.3, 0.3, 3, 0.05),
    color('moratorium', 'Moratorium Counties', 'Context', web.token('--map-moratorium')),
    color('road', 'Highways', 'Context', web.token('--map-road')),
    number('road.weight', 'Highway Weight', 'Context', 0.7, 0, 3, 0.05),
    color('reservation', 'Reservation Lines', 'Context', web.token('--map-contour')),
    color('county', 'County Lines', 'Context', web.token('--map-city-line')),
    number('county.opacity', 'County Line Opacity', 'Context', 0.4, 0, 1, 0.05),
    number('label.site', 'Site Name Size', 'Labels', 6.4, 4, 14, 0.2, 'structure'),
    number('label.city', 'City Name Size', 'Labels', 8, 5, 16, 0.5, 'structure'),
    number('label.town', 'Town Name Size', 'Labels', 5.6, 4, 12, 0.2, 'structure'),
    number('label.county', 'County Name Size', 'Labels', 5.2, 3, 10, 0.2, 'structure'),
    labels(),
]

STATUS = [  # status, fill, stroke: dots are filled, rings white with a coloured edge
    ('operating', 'site', None), ('construction', None, 'site'), ('approved', 'site.pale', 'site'), ('proposed', None, 'site'),
    ('unconfirmed', None, 'site.faint'), ('closed', 'site.ended', None), ('cancelled', None, 'site.ended')]


def draw(m, f, inset=False, boxes=()):
    v = m.var
    f.fill('moratorium', GPKG, 'counties', where='moratorium != ""', show=m.layer('moratorium'), fill=v('moratorium'), blend='multiply')
    f.fill('outside', GPKG, 'study_area', invert=True, fill='#E4E4E2', blend='multiply', cite=False)
    f.line('counties', GPKG, 'counties', show=m.layer('counties'), stroke=v('county'), weight=0.45, opacity=v('county.opacity'))
    f.line('reservations', GPKG, 'reservations', show=m.layer('reservations'), stroke=v('reservation'), weight=0.7, dash=[2.4, 1.4])
    f.line('highways', GPKG, 'highways', show=m.layer('highways'), stroke=v('road'), weight=v('road.weight'))
    f.fill('study', GPKG, 'study_area', show=m.layer('state'), stroke=INK, weight=0.9, cite=False)
    towns, action = m.layer('towns'), m.layer('town-action')
    for kind, where in (('cities', 'pop2020 > 20000'), ('towns', 'pop2020 <= 20000')):      # the ring round a town with its own action, named from the ring
        f.point(f'ring-{kind}', GPKG, 'towns', where=f'{where} and moratorium != ""', show=action, radius=3.6, fill='#ffffff', stroke=INK, weight=0.7)
    f.point('towns', GPKG, 'towns', where='pop2020 <= 20000 and moratorium == ""', show=towns, radius=1.3, fill=INK, stroke='#ffffff', weight=0.5)
    f.point('cities', GPKG, 'towns', where='pop2020 > 20000 and moratorium == ""', show=towns, radius=1.9, fill=INK, stroke='#ffffff', weight=0.6)
    f.point('action-towns', GPKG, 'towns', where='pop2020 <= 20000 and moratorium != ""', show=towns, radius=1.3, fill=INK, stroke='#ffffff', weight=0.5)
    f.point('action-cities', GPKG, 'towns', where='pop2020 > 20000 and moratorium != ""', show=towns, radius=1.9, fill=INK, stroke='#ffffff', weight=0.6)
    sites = m.layer('sites')
    r = m['site.radius'] * (1.15 if inset else 1)
    # on the state map, the sites inside an inset's ground are drawn but named only in the inset
    inside = ' or '.join(f'({x0} <= lon <= {x1} and {y0} <= lat <= {y1})' for x0, y0, x1, y1 in boxes) or 'False'
    for status, fill, stroke in STATUS:
        style = dict(show=sites, radius=r, fill=v(fill) if fill else '#ffffff', stroke=v(stroke) if stroke else '#ffffff', weight=v('site.weight') if stroke else 0.6)
        f.point(f'site-{status}', GPKG, 'data_centers', where=f'status == "{status}" and not ({inside})', **style)
        if boxes:
            f.point(f'site-{status}-inset', GPKG, 'data_centers', where=f'status == "{status}" and ({inside})', **style)
    f.point('site-core', GPKG, 'data_centers', where='status == "construction"', show=m.layer('sites-core'), radius=r * 0.38, fill=v('site'))

    lines = ['counties', 'highways', 'reservations', 'study']
    for status, _, _ in STATUS:
        f.label(f'site-{status}', 'label', 'point', key='name', style='sans-semibold', size=m['label.site'] * (1.1 if inset else 1),
                color=INK if status not in ('closed', 'cancelled') else STONE, priority=1, avoid=lines)
    for layer, big in (('cities', True), ('towns', False), ('ring-cities' if action else 'action-cities', True), ('ring-towns' if action else 'action-towns', False)):
        f.label(layer, 'name', 'point', style='sans-semibold' if big else 'sans', size=m['label.city' if big else 'label.town'], color=INK if big else STONE,
                priority=0.5 if big else 3, gap=5 if big else 1.4, avoid=lines, clear=lines, **({} if big else {'within': 'study'}))
    if not inset:
        f.label('counties', 'name', 'area', size=m['label.county'], color='#9A9EA3', priority=7, inside=True, quiet=True)


def pages(m):
    p = m.page(m['page'], m['title'], m['subtitle'], m['credits'])
    W, H = p.W / p.k, p.H / p.k
    M, gap = 28, 18
    fw = 760
    fh = round(fw * 0.623)                          # the state at its own proportions
    ix, iw = M + fw + gap, W - 2 * M - fw - gap     # the insets in a column beside it
    ih = (fh - len(INSETS) * 14 - (len(INSETS) - 1) * 8) / len(INSETS)
    by = M + fh + gap                               # beneath: title block, legend, the sites not located
    p.place(title=(M, by + 4), title_size=26, subtitle=(M, by + 40), subtitle_size=9.5, rule=(M, by + 60, 400),
            credits=(M, by + 72, 360),
            scale=[('main', M, by + 192, 150, 'mi', 4), ('main', M, by + 216, 150, 'km', 5)], north=('main', M + 178, by + 190))
    p.legend(m['legend'], rect=(ix, by, iw, H - M - by), columns=2, swatch=(16, 9), size=6.4, lead=8.4)   # the key at the right
    boxes = []
    for key, _ in INSETS:                         # each inset's ground, as a longitude and latitude box
        c, w = m[f'inset.{key}']['center'], m[f'inset.{key}']['width_km']
        h = w * ih / iw
        dx, dy = w / 2 / (111.32 * math.cos(math.radians(c[1]))), h / 2 / 110.57
        boxes.append((c[0] - dx, c[1] - dy, c[0] + dx, c[1] + dy))
    f = p.frame('EPSG:32614', m['view'], rect=(M, M, fw, fh))
    draw(m, f, boxes=boxes)
    y = M
    for key, title in INSETS:
        p.note(title, ix, y, style='sans-semibold', size=7.5, color=INK)
        g = p.frame('EPSG:32614', m[f'inset.{key}'], key=key, rect=(ix, y + 14, iw, ih))
        draw(m, g, inset=True)
        y += 14 + ih + 8
    # the sites known to exist with no published location
    rows = list(csv.DictReader(open(Path(m.project) / 'Data Centers.csv')))
    gone = [r for r in rows if r['precision'] == 'unplaced' or not r['lat']]
    ux, uw = M + 420, fw - 420                    # beside the title block, under the state
    p.note(m['unplaced.title'], ux, by, style='sans-semibold', size=7.5, color=INK)
    yy = by + 16
    for r in gone:
        mw = r['mw_announced'] or r['mw_energized']
        line = '• ' + ' · '.join(x for x in (r['name'], r['operator'] if r['operator'] != r['name'] else '', f'{float(mw):,.0f} MW' if mw and float(mw) >= 10 else (f'{float(mw):g} MW' if mw else ''),
                                      {'operating': 'operating', 'closed': 'closed', 'cancelled': 'cancelled', 'proposed': 'proposed',
                                       'construction': 'under construction', 'approved': 'approved', 'unconfirmed': 'status unconfirmed'}[r['status']],
                                      ', '.join(x for x in (r['town'], r['county'] + ' County' if r['county'] else '') if x) or 'North Dakota') if x)
        p.note(line, ux, yy, size=6.2, color=INK, width=uw)
        yy += 8.4 * math.ceil(T.width(line, 'sans', 6.2) / uw) + 2.4
