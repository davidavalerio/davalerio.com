"""Elkhorn Ranchlands, Tract Exhibit: a black-and-white exhibit packet of two letter pages, made from the same data as
the wall map (elkhorn-ranchlands). Built by the print engine: cd _writing/print && uv run build.py elkhorn-tract-exhibit
Page 1 is the map: each tract of the acquisition numbered, the two purchases hatched in opposite directions so they hold
in a photocopy, over the section grid. Page 2 is the tract schedule, read from Tract Schedule.csv in the project, which
data.py in the wall map's folder writes. It follows no web map: its wording and weights are its own."""
import csv
from pathlib import Path

from printmap import number, text, view, labels, legend, INK, STONE

NAME = 'Elkhorn Ranchlands Tract Exhibit'
PROJECT = 'Elkhorn Ranchlands'
OUTPUT = 'Elkhorn-Ranchlands-Tract-Exhibit'
GPKG = 'Elkhorn Ranchlands.gpkg'
GREY, PALE = '#8A8F94', '#D5D7D9'
KEY = [
    {'heading': 'The Acquisition', 'items': [
        {'shape': 'hatch', 'angle': 45, 'color': INK, 'label': 'Phase I, purchased 2006'},
        {'shape': 'hatch', 'angle': 135, 'color': INK, 'label': 'Phase II, purchased 2007'},
        {'shape': 'line', 'weight': 1.3, 'color': INK, 'label': 'Tract, with its number in the schedule'}]},
    {'heading': 'Of Record', 'items': [
        {'color': GREY, 'label': 'Road or trail right of way'},
        {'shape': 'line', 'weight': 0.7, 'color': INK, 'label': 'Named county road'}]},
    {'heading': 'Reference', 'items': [
        {'shape': 'line', 'weight': 0.6, 'color': GREY, 'label': 'Township line'},
        {'shape': 'line', 'weight': 0.3, 'color': GREY, 'label': 'Section line, with its number'},
        {'color': PALE, 'label': 'Little Missouri River'},
        {'shape': 'line', 'dash': 'dashed', 'color': INK, 'label': 'Elkhorn Ranch Unit, Theodore Roosevelt National Park'}]},
]
NOT = 'Compiled from public records for reference. Not a survey: no line here locates a boundary on the ground. Not a title opinion: it states what the cited records state, as of the dates given.'

SETTINGS = [
    view('view', 'Extent', 'Page', [-103.5375, 47.2262], 19.2),
    text('title', 'Title, Page 1', 'Text', 'Elkhorn Ranchlands: Tracts of the 2006 and 2007 Acquisition'),
    text('subtitle', 'Subtitle, Page 1', 'Text', 'Exhibit Map  ·  Billings County, North Dakota  ·  Portfolio Example, Prepared for No Proceeding'),
    text('title2', 'Title, Page 2', 'Text', 'Elkhorn Ranchlands: Tract Schedule'),
    text('subtitle2', 'Subtitle, Page 2', 'Text', 'What the Public Records State of Each Tract  ·  Portfolio Example, Prepared for No Proceeding'),
    text('credits', 'Credits', 'Text', '• Sources: USDA Forest Service land status records, pulled 2026-11-22; North Dakota Department of Mineral Resources section grid, file of 2026-12-09; '
         'USGS National Hydrography Dataset, 2023-12-17; North Dakota GIS Hub NG911 roads, pulled 2026-11-20.\n• ' + NOT + '\n• NAD 83, UTM zone 13N  ·  Map by David A. Valerio  ·  {date}'),
    text('credits2', 'Credits, Page 2', 'Text', '• Source: USDA Forest Service, Enterprise Data Warehouse, land status layers (surface ownership, mineral rights, rights of way) and range allotments, '
         'pulled 2026-11-22; sections from the North Dakota Department of Mineral Resources grid.\n• ' + NOT + '\n• Compiled by David A. Valerio  ·  {date}'),
    text('note2', 'Schedule Note', 'Text', 'Acres by GIS, the mineral acres among them, are measured from the Forest Service’s mapped outlines and differ from the acres of record, which the land status '
         'record gives only for each purchase. Sections are named whole or in part (pt); the public layer carries no aliquot descriptions, which are in the deeds. Minerals are as the Forest '
         'Service’s mineral rights layer states them, each with its case; it describes the reservation in each acquisition deed, not who holds the minerals today. A right of way is listed '
         'with its case where the record maps it on the tract; its width is in its instrument, not here.'),
    legend(value=KEY),
    number('label.tract', 'Tract Number Size', 'Labels', 10, 5, 18, 0.5, 'structure'),
    number('label.section', 'Section Number Size', 'Labels', 4.6, 3, 9, 0.2, 'structure'),
    number('label.road', 'Road Name Size', 'Labels', 4.8, 3, 9, 0.2, 'structure'),
    number('table.size', 'Schedule Type Size', 'Schedule', 6.6, 5, 7.6, 0.1, 'structure'),      # larger, and the schedule would run into the credits
    labels(),
]

COLS = [('Tract', 28), ('Purchase', 54), ('Sections', 104), ('Acres by GIS', 44), ('Surface Owner', 92), ('Minerals of Record', 166), ('Encumbrances of Record', 150), ('Surface Record', 86)]


def pages(m):
    p = m.page('Letter Landscape', m['title'], m['subtitle'], m['credits'])
    p.legend(m['legend'], width=132)
    f = p.frame('EPSG:26913', m['view'])
    f.fill('river', GPKG, 'river', fill=PALE)
    f.line('sections', GPKG, 'sections', stroke=GREY, weight=0.25)
    f.line('townships', GPKG, 'townships', stroke=GREY, weight=0.6)
    f.fill('rights-of-way', GPKG, 'rights_of_way', fill=GREY)
    f.line('roads-county', GPKG, 'roads_county', stroke=INK, weight=0.6)
    f.data('roads-named', GPKG, 'roads_county', where='name != ""')          # a road drawn without a name takes no label
    f.fill('park', GPKG, 'park', stroke=INK, weight=0.5, dash=[2.2, 1.4])
    f.line('hatch', GPKG, 'hatch', where='phase != "gravel"', stroke=INK, weight=0.22)
    f.fill('tracts', GPKG, 'tracts', stroke=INK, weight=1.1)
    f.data('tracts-large', GPKG, 'tracts', where='gis_acres >= 20')
    f.data('tracts-small', GPKG, 'tracts', where='gis_acres < 20')          # numbered beside it, not over it
    f.data('little-missouri', GPKG, 'streams', where='kind == "river"')
    lines = ['tracts', 'townships', 'roads-county']
    f.label('tracts-large', 'label', 'area', key='tract', style='sans-semibold', size=m['label.tract'], priority=1, clear=['hatch', 'sections'], avoid=['tracts', 'roads-county'])
    f.label('tracts-small', 'label', 'point', key='tract', style='sans-semibold', size=m['label.tract'], priority=1, gap=5, positions=('W', 'NW', 'SW', 'E'), clear=['sections'], avoid=['tracts'])
    f.label('little-missouri', 'name', 'line', style='sans-italic', size=m['label.road'] * 1.2, color=STONE, priority=2, repeat=420, avoid=['tracts'], clear=['sections'])
    f.label('park', lambda r: 'Elkhorn Ranch Unit', 'point', key='name', style='sans-italic', size=m['label.road'], color=INK, priority=2, positions=('W', 'SW', 'NW', 'S'), gap=8, clear=['sections'])
    f.label('roads-named', 'name', 'line', size=m['label.road'], priority=3, repeat=260, avoid=['tracts', 'townships'], clear=['hatch'])
    f.label('sections', lambda r: f'{r.section:.0f}', 'area', key='trs', size=m['label.section'], color=STONE, priority=5, inside=True, quiet=True, avoid=lines, clear=['hatch'])
    f.label('townships', 'name', 'area', size=m['label.section'] * 1.3, color=STONE, priority=6, inside=True, quiet=True, avoid=lines, clear=['hatch'])

    # ---- page 2: the schedule, a row to a tract
    q = m.page('Letter Landscape', m['title2'], m['subtitle2'], m['credits2'], keys=('title2', 'subtitle2', 'credits2'))
    X, full = 34, 724
    size = m['table.size']
    lead = size * 1.3
    rows = list(csv.reader(open(Path(m.project) / 'Tract Schedule.csv', encoding='utf-8')))[1:]
    tracts = [r for r in rows if r[0]]
    totals = [r for r in rows if not r[0]]
    y = 84
    x = X
    for name, w in COLS:
        q.note(name, x, y, style='sans-semibold', size=size, color=INK)
        x += w
    y += lead + 3
    q.hairline(X, y, full, INK, 0.6)
    y += 4
    for r in tracts:
        cells = [r[0], f'{r[1]}, {r[2]}', r[3].replace('; ', '\n'), f'{float(r[4]):,.1f}', r[5].replace(' (', '\n('), r[6].replace('; ', '\n'), r[7].replace('; ', '\n'), r[8].replace('status case', 'status\ncase')]
        x, h = X, 0
        for (name, w), c in zip(COLS, cells):
            wrapped = q._wrap(c, 'sans', size, w - 8)
            q.note('\n'.join(wrapped), x, y, style='sans-semibold' if name == 'Tract' else 'sans', size=size, color=INK, lead=lead)
            h = max(h, len(wrapped) * lead)
            x += w
        y += h + 4
        q.hairline(X, y, full)
        y += 4
    for r in totals:
        q.note(f'{r[1]}{", " + r[2] if r[2] else ""}:  {float(r[4]):,.1f} acres by GIS  ·  {r[5].replace("Record acres", "").strip()} acres of record' + (f'  ·  {r[8]}' if r[8] else ''), X, y, style='sans-semibold', size=size, color=INK)
        y += lead + 2
    y += 8
    q.note(m['note2'], X, y, style='sans', size=size, color=STONE, lead=lead, width=full)
    cy = 612 - 30 - 3 * 9.5
    q.place(title=(X, 19), subtitle=(X, 46.5), rule=(X, 68, full), credits=(X, cy, full - 120))
