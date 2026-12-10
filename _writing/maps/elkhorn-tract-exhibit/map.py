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
         'USGS National Hydrography Dataset, 2023-12-17; North Dakota GIS Hub NG911 roads, pulled 2026-11-20.\n• ' + NOT + '\n• UTM zone 13N  ·  Map by David Valerio  ·  {date}'),
    text('credits2', 'Credits, Page 2', 'Text', '• Source: USDA Forest Service, Enterprise Data Warehouse, land status layers (surface ownership, mineral rights, rights of way) and range allotments, '
         'pulled 2026-11-22; sections from the North Dakota Department of Mineral Resources grid.\n• ' + NOT + '\n• Compiled by David Valerio  ·  {date}'),
    text('note2', 'Schedule Note', 'Text', 'Acres by GIS are measured from the Forest Service’s mapped outlines and differ from the acres of record, which the land status record gives '
         'only for each purchase. A section marked (pt) is held in part. Minerals are as the Forest Service’s mineral rights layer states them; it describes the reservation '
         'in each acquisition deed, not who holds the minerals today. A road right of way is drawn and listed as the record maps it; its width is in its instrument, not here.'),
    legend(value=KEY),
    number('label.tract', 'Tract Number Size', 'Labels', 10, 5, 18, 0.5, 'structure'),
    number('label.section', 'Section Number Size', 'Labels', 4.6, 3, 9, 0.2, 'structure'),
    number('label.road', 'Road Name Size', 'Labels', 4.8, 3, 9, 0.2, 'structure'),
    number('table.size', 'Schedule Type Size', 'Schedule', 6.6, 5, 7.6, 0.1, 'structure'),      # larger, and the schedule would run into the credits
    labels(),
]

COLS = [('Tract', 30), ('Purchase', 56), ('Sections', 112), ('Acres by GIS', 46), ('Surface Owner', 96), ('Minerals of Record', 158), ('Encumbrances of Record', 136), ('Source Record', 90)]


def pages(m):
    p = m.page('Letter Landscape', m['title'], m['subtitle'], m['credits'])
    p.legend(m['legend'], width=132)
    f = p.frame('EPSG:32613', m['view'])
    f.fill('river', GPKG, 'river', fill=PALE)
    f.line('sections', GPKG, 'sections', stroke=GREY, weight=0.25)
    f.line('townships', GPKG, 'townships', stroke=GREY, weight=0.6)
    f.fill('rights-of-way', GPKG, 'rights_of_way', fill=GREY)
    f.line('roads-county', GPKG, 'roads_county', stroke=INK, weight=0.6)
    f.fill('park', GPKG, 'park', stroke=INK, weight=0.5, dash=[2.2, 1.4])
    f.line('hatch', GPKG, 'hatch', where='phase != "gravel"', stroke=INK, weight=0.22)
    f.fill('tracts', GPKG, 'tracts', stroke=INK, weight=1.1)
    lines = ['tracts', 'townships', 'roads-county']
    f.label('tracts', 'label', 'area', key='tract', style='sans-semibold', size=m['label.tract'], priority=1, clear=['hatch', 'sections'], avoid=['tracts'])
    f.label('roads-county', 'name', 'line', size=m['label.road'], priority=3, repeat=260, avoid=['tracts', 'townships'], clear=['hatch'])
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
        q.note(f'{r[1]}, {r[2]}:  {float(r[4]):,.1f} acres by GIS  ·  {r[5].replace("Record acres", "").strip()} acres of record  ·  {r[8]}', X, y, style='sans-semibold', size=size, color=INK)
        y += lead + 2
    y += 8
    q.note(m['note2'], X, y, style='sans', size=size, color=STONE, lead=lead, width=full)
    cy = 612 - 30 - 3 * 9.5
    q.place(title=(X, 19), subtitle=(X, 46.5), rule=(X, 68, full), credits=(X, cy, full - 120))
