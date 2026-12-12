"""Elkhorn Ranchlands, Gravel Proposal Exhibit: one black-and-white letter page on a single question, made from the same
data as the wall map (elkhorn-ranchlands). Built by the print engine: cd _writing/print && uv run build.py elkhorn-gravel-exhibit
The map locates the quarter section the Forest Service's 2014 notice names and the roads of record around it; the
column at its right states what each cited document says. It is a location map: the notice gives no outline of the
24.6 acres and does not name the haul route's road segments, so neither is drawn. It follows no web map."""
from printmap import number, text, view, labels, legend, INK, STONE

NAME = 'Elkhorn Ranchlands Gravel Exhibit'
PROJECT = 'Elkhorn Ranchlands'
OUTPUT = 'Elkhorn-Ranchlands-Gravel-Exhibit'
GPKG = 'Elkhorn Ranchlands.gpkg'
GREY, PALE = '#8A8F94', '#D5D7D9'
KEY = [
    {'items': [
        {'shape': 'hatch', 'angle': 45, 'color': INK, 'label': 'NW¼ of Section 34, T144N R102W: the quarter section the notice names'},
        {'shape': 'line', 'dash': 'dashed', 'weight': 1.5, 'color': INK, 'label': 'Elkhorn Ranchlands, acquired 2006 and 2007'},
        {'shape': 'line', 'weight': 0.8, 'color': INK, 'label': 'Named county road'},
        {'shape': 'line', 'weight': 0.4, 'color': INK, 'label': 'Forest Service road, with its number'},
        {'shape': 'line', 'dash': 'dashed', 'weight': 0.4, 'color': INK, 'label': 'Forest Service road to a well'},
        {'color': GREY, 'label': 'Road or trail right of way of record'},
        {'shape': 'line', 'weight': 0.3, 'color': GREY, 'label': 'Section line, with its number'},
        {'color': PALE, 'label': 'Little Missouri River'},
        {'shape': 'line', 'dash': 'dashed', 'weight': 0.7, 'color': GREY, 'label': 'Elkhorn Ranch Unit, Theodore Roosevelt National Park'}]},
]
FACTS = [
    ('1  The Proposal', 'An operating plan to develop a gravel pit within the NW¼ of Section 34, T144N, R102W: about 24.6 acres on National Forest System land, about 19.4 to be '
     'mined and about 5.2 of buffer. The notice gives no outline, so the whole quarter section is hatched.', 'USDA Forest Service legal notice, Bismarck Tribune, 2014-04-29.'),
    ('2  The Haul Route', 'About 3.41 miles over four existing National Forest System road segments, some 2,904 feet of it to be rebuilt. The notice does not name the '
     'segments, so no route is marked; the Forest Service’s roads of record are drawn.', 'The same notice.'),
    ('3  The Minerals', 'The 2007 purchase of the surface was subject to all valid, existing mineral rights, held by about forty owners of surface minerals, subsurface '
     'minerals, or both; the proposal developed privately held gravel rights under federal surface.', 'National Parks Conservation Association v. U.S. Forest Service, '
     'No. 15-cv-01582 (D.D.C. 2016-03-31), p. 7.'),
    ('4  The Decision', 'Environmental assessment and decision notice issued 2015-01-06; road and surface permits issued 2015-05-29; notice to proceed with the first of four '
     'mining phases, each of about five acres, 2015-12-14. On 2016-03-31 the court granted summary judgment to the Forest Service and the operator, leaving the approval in place.',
     'The same opinion, pp. 7–8 and 49.'),
]

SETTINGS = [
    view('view', 'Extent', 'Page', [-103.591, 47.2445], 7.6),
    text('title', 'Title', 'Text', 'Elkhorn Gravel Pit Proposal, 2014'),
    text('subtitle', 'Subtitle', 'Text', 'Location and Roads of Record  ·  Billings County, North Dakota  ·  Portfolio Example, Prepared for No Proceeding'),
    text('credits', 'Credits', 'Text', '• Sources: the documents cited at right; USDA Forest Service land status and road records, pulled 2026-11-22; North Dakota Department of Mineral Resources '
         'section grid, file of 2026-12-09; USGS National Hydrography Dataset, 2023-12-17; North Dakota GIS Hub NG911 roads, pulled 2026-11-20.\n'
         '• Compiled from public records for reference. Not a survey: no line here locates a boundary on the ground; the quarter section is drawn by halving the sides of the '
         'section in the state grid. Not a title opinion.\n• NAD 83, UTM zone 13N  ·  Map by David A. Valerio  ·  {date}'),
    *[text(f'fact.{i + 1}', f'Fact {i + 1}', 'Text', body) for i, (_, body, _) in enumerate(FACTS)],
    legend(value=KEY),
    number('label.section', 'Section Number Size', 'Labels', 6, 3, 12, 0.2, 'structure'),
    number('label.road', 'Road Name Size', 'Labels', 5.2, 3, 10, 0.2, 'structure'),
    labels(),
]


def pages(m):
    p = m.page('Letter Landscape', m['title'], m['subtitle'], m['credits'])
    X, top, cw, gap = 34, 76.5, 214, 16
    fw, fh = 724 - cw - gap, 612 - 76.5 - 78
    cx = X + fw + gap
    cy = top + fh + 10
    p.place(title=(X, 19), subtitle=(X, 46.5), rule=(X, 68, 724), credits=(X + 190, cy, 724 - 190), scale=[('main', X, cy, 120, 'mi', 4)], north=('main', X + 168, cy))
    y = top
    for i, (head, _, source) in enumerate(FACTS):
        p.note(head, cx, y, style='sans-semibold', size=7.4, color=INK)
        y += 11
        body = p._wrap(m[f'fact.{i + 1}'], 'sans', 6.8, cw)
        p.note('\n'.join(body), cx, y, style='sans', size=6.8, color=INK, lead=8.9)
        y += len(body) * 8.9 + 2
        src = p._wrap(source, 'sans-italic', 6.2, cw)
        p.note('\n'.join(src), cx, y, style='sans-italic', size=6.2, color=STONE, lead=8)
        y += len(src) * 8 + 9
    p.legend(m['legend'], rect=(cx, y + 4, cw, top + fh - y - 4), swatch=(13, 7.5), size=6.2, lead=8)
    f = p.frame('EPSG:26913', m['view'], rect=(X, top, fw, fh))
    f.fill('river', GPKG, 'river', fill=PALE)
    f.line('sections', GPKG, 'sections', stroke=GREY, weight=0.3)
    f.line('townships', GPKG, 'townships', stroke=GREY, weight=0.7)
    f.fill('rights-of-way', GPKG, 'rights_of_way', fill=GREY, opacity=0.8)
    f.line('roads-well', GPKG, 'roads_fs', where='kind == "well"', stroke=INK, weight=0.4, dash=[1.8, 1.3])
    f.line('roads-forest', GPKG, 'roads_fs', where='kind != "well"', stroke=INK, weight=0.4)
    f.line('roads-county', GPKG, 'roads_county', stroke=INK, weight=0.8)
    f.data('roads-named', GPKG, 'roads_county', where='name != ""')          # a road drawn without a name takes no label
    f.fill('park', GPKG, 'park', stroke=GREY, weight=0.7, dash=[2.4, 1.5])
    f.fill('ranchlands', GPKG, 'ranchlands', stroke=INK, weight=1.5, dash=[5, 2])          # dashed, so it is never taken for a road
    f.data('little-missouri', GPKG, 'streams', where='kind == "river"')
    f.line('hatch', GPKG, 'hatch', where='phase == "gravel"', stroke=INK, weight=0.3)
    f.fill('quarter', GPKG, 'gravel_quarter', stroke=INK, weight=0.9)
    lines = ['ranchlands', 'roads-county', 'roads-forest', 'townships', 'quarter']
    f.label('park', lambda r: 'Elkhorn Ranch Unit, Theodore Roosevelt National Park', 'point', key='name', style='sans-italic', size=m['label.road'] * 1.05, color=INK, priority=1,
            positions=('E', 'NE', 'SE', 'N', 'S'), gap=6, clear=['hatch', 'sections'])
    f.label('little-missouri', 'name', 'line', style='sans-italic', size=m['label.road'] * 1.2, color=STONE, priority=2, repeat=420, avoid=['ranchlands'], clear=['sections'])
    f.label('roads-named', 'name', 'line', size=m['label.road'] * 1.1, style='sans-semibold', priority=2, repeat=260, avoid=['ranchlands', 'quarter'], clear=['hatch', 'sections'])
    f.label('roads-forest', 'name', 'line', size=m['label.road'], priority=3, repeat=300, avoid=['ranchlands', 'quarter', 'roads-county'], clear=['hatch', 'sections'])
    f.label('roads-well', 'name', 'line', size=m['label.road'] * 0.9, color=STONE, priority=6, repeat=300, avoid=lines, clear=['hatch', 'sections'])
    f.label('sections', lambda r: f'{r.section:.0f}', 'area', key='trs', size=m['label.section'], color=STONE, priority=5, inside=True, quiet=True, avoid=lines, clear=['hatch'])
    f.label('townships', 'name', 'area', size=m['label.section'] * 1.1, color=STONE, priority=7, inside=True, quiet=True, avoid=lines, clear=['hatch'])
