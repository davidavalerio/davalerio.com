"""Elkhorn Ranchlands: the print form of the web map elkhorn-ranchlands, a 36 x 24 inch wall map at 1:24,000. Built
by the print engine in the davalerio.com repo: cd _writing/print && uv run build.py elkhorn-ranchlands
The web map (_writing/maps/elkhorn-ranchlands.yaml) is the source of truth for the title, credits, legend and colours;
everything tunable is declared here with its default, and settings.json beside this file holds what print has changed.
The map fills the sheet's left; the title, a note on the acquisition, the legend, the scale and the credits stand in a
column at its right. The wall map is the surface: the web map's mineral, well, spacing unit and gravel layers are
switched off here (each can be switched on), and its tract exhibits are the map folders elkhorn-tract-exhibit and
elkhorn-gravel-exhibit."""
from printmap import number, color, text, toggle, view, labels, legend, web, INK, STONE

NAME = 'Elkhorn Ranchlands'
PROJECT = 'Elkhorn Ranchlands'  # its project in the Drive GIS folder: the data it draws, and where its PDF and PNG go
WEB = 'elkhorn-ranchlands'
OUTPUT = 'Elkhorn-Ranchlands-Map'
GPKG, DEM = 'Elkhorn Ranchlands.gpkg', 'Elevation 2m.tif'
OWNERS = [('forest', 'National Forest System'), ('park', 'National Park Service'), ('state', 'State of North Dakota'), ('private', 'Private'), ('water', 'Water')]
MINERALS = [('reserved', 'reserved_all'), ('coal', 'reserved_less_coal'), ('federal', 'united_states')]
OFF = ['minerals-reserved', 'minerals-coal', 'minerals-federal', 'spacing-units', 'laterals', 'wells', 'gravel']     # the web layers the wall map leaves to the web and the exhibits

SETTINGS = [
    view('view', 'Extent', 'Page', [-103.5375, 47.2262], 15.96),      # 1:24,000 on the 36 x 24 sheet
    text('title', 'Title', 'Text', web.title),
    text('subtitle', 'Subtitle', 'Text', 'Billings County, North Dakota  ·  1:24,000'),
    text('note', 'Note', 'Text', 'The Forest Service bought this ranch in two purchases, 1,915.72 acres of record in 2006 and 3,233.98 in 2007, across the Little '
         'Missouri from the cabin site of Theodore Roosevelt’s Elkhorn Ranch. The acquisition deeds reserved minerals, so most of the ground is federal surface '
         'over minerals in other hands. To offset the purchase, Congress directed the sale of between 5,195 and 5,205 acres of national grassland elsewhere in '
         'Billings County (Public Law 110-161, sec. 424).'),
    text('credits', 'Credits', 'Text', web.credits('Compiled from public records; not a survey or a title opinion.\nUTM zone 13N  ·  Map by David Valerio  ·  {date}')),
    legend(value=web.legend),
    *[toggle(f'layer.{k}', k.replace('-', ' ').title(), 'Layers', False) for k in OFF],

    number('relief.exaggeration', 'Exaggeration', 'Relief', 1.6, 0.5, 6, 0.1, 'geometry'),
    number('relief.strength', 'Shading Strength', 'Relief', 0.75, 0, 1.5, 0.05, 'geometry'),
    number('relief.azimuth', 'Light From (Degrees)', 'Relief', 315, 0, 360, 5, 'geometry'),
    number('relief.altitude', 'Light Height (Degrees)', 'Relief', 45, 10, 80, 1, 'geometry'),

    *[color(f'owner.{k}', name, 'Surface Owner', web.paint(f'owner-{k}')) for k, name in OWNERS],
    number('owner.opacity', 'Tint Opacity', 'Surface Owner', 0.9, 0, 1, 0.05),
    color('ranch', 'Ranchlands Outline', 'Ranchlands', web.paint('ranchlands')),
    number('ranch.weight', 'Outline Weight', 'Ranchlands', 1.5, 0.3, 4, 0.05),
    number('ranch.tint', 'Tract Tint', 'Ranchlands', 0.07, 0, 0.5, 0.01),
    *[color(f'mineral.{k}', k.title(), 'Minerals', web.paint(f'minerals-{k}')) for k, _ in MINERALS],
    color('pasture', 'Allotments and Pastures', 'Range', web.paint('pastures')),
    number('allotment.weight', 'Allotment Weight', 'Range', 0.8, 0, 3, 0.05),
    number('pasture.weight', 'Pasture Weight', 'Range', 0.4, 0, 3, 0.05),
    color('road', 'Roads', 'Roads', web.paint('roads-county')),
    number('road.county', 'County Road Weight', 'Roads', 0.8, 0, 3, 0.05),
    number('road.forest', 'Forest Road Weight', 'Roads', 0.4, 0, 3, 0.05),
    color('row', 'Road Right of Way', 'Roads', web.paint('rights-of-way')),
    color('trail', 'Trail Right of Way', 'Roads', web.paint('trail-right-of-way')),
    number('row.opacity', 'Right of Way Opacity', 'Roads', 0.55, 0, 1, 0.05),
    color('water', 'Water', 'Water', web.paint('river')),
    number('stream.weight', 'Stream Weight', 'Water', 0.5, 0, 2, 0.05),
    color('section', 'Section Lines', 'Survey Grid', web.paint('sections')),
    number('section.weight', 'Section Line Weight', 'Survey Grid', 0.25, 0, 1.5, 0.05),
    color('well', 'Wells and Pads', 'Oil and Gas', web.paint('pads')),
    color('unit', 'Spacing Units', 'Oil and Gas', web.paint('spacing-units')),
    color('gravel', 'Gravel Proposal', 'Oil and Gas', web.paint('gravel')),

    number('label.tract', 'Tract Label Size', 'Labels', 6.2, 3, 14, 0.2, 'structure'),
    number('label.water', 'River Name Size', 'Labels', 8, 4, 16, 0.5, 'structure'),
    number('label.stream', 'Stream Name Size', 'Labels', 5.4, 3, 12, 0.2, 'structure'),
    number('label.road', 'Road Name Size', 'Labels', 4.6, 3, 10, 0.2, 'structure'),
    number('label.pasture', 'Pasture Name Size', 'Labels', 4.2, 3, 10, 0.2, 'structure'),
    number('label.section', 'Section Number Size', 'Labels', 4.2, 3, 10, 0.2, 'structure'),
    number('label.park', 'Park Name Size', 'Labels', 5.4, 3, 12, 0.2, 'structure'),
    labels(),
]


def pages(m):
    v = m.var
    p = m.page('Display 36 × 24', m['title'], m['subtitle'], m['credits'])
    W, H = p.W / p.k, p.H / p.k
    M, gap, cw = 28, 18, 250
    fw, fh = W - 2 * M - gap - cw, H - 2 * M
    cx = M + fw + gap                                    # the column at the right
    note_lines = len(p._wrap(m['note'], 'serif', 7, cw))
    ny = M + 78
    ly = ny + note_lines * 9.8 + 16                      # the legend, beneath the note
    cy = H - M - 206                                     # the credits, at the column's foot
    p.place(title=(cx, M - 4), title_size=24, subtitle=(cx, M + 32), subtitle_size=9, rule=(cx, M + 62, cw),
            credits=(cx, cy, cw), scale=[('main', cx, cy - 58, 150, 'mi', 4), ('main', cx, cy - 34, 150, 'km', 4)], north=('main', cx + cw, cy - 56))
    p.note(m['note'], cx, ny, style='serif', size=7, color=INK, lead=9.8, width=cw)
    p.legend(m['legend'], rect=(cx, ly, cw, cy - 70 - ly), columns=2, swatch=(13, 7.5), size=6, lead=7.8)
    f = p.frame('EPSG:32613', m['view'], rect=(M, M, fw, fh))

    f.relief(DEM, show=m.layer('hillshade'), low=0, high=1, stops=['#ffffff', '#ffffff'], exaggeration=m['relief.exaggeration'],
             strength=m['relief.strength'], azimuth=m['relief.azimuth'], altitude=m['relief.altitude'])
    for k, name in OWNERS:
        f.fill(f'owner-{k}', GPKG, 'owner_class', where=f'owner == "{name}"', show=m.layer(f'owner-{k}'), fill=v(f'owner.{k}'), blend='multiply', opacity=v('owner.opacity'))
    for k, kind in MINERALS:
        f.fill(f'minerals-{k}', GPKG, 'minerals', where=f'kind == "{kind}"', show=m.layer(f'minerals-{k}'), fill=v(f'mineral.{k}'), blend='multiply')
    f.line('sections', GPKG, 'sections', show=m.layer('sections'), stroke=v('section'), weight=v('section.weight'))
    f.line('townships', GPKG, 'townships', show=m.layer('sections'), stroke=v('section'), weight=0.6)
    f.line('spacing-units', GPKG, 'spacing_units', show=m.layer('spacing-units'), stroke=v('unit'), weight=0.5, dash=[3, 2])
    f.line('laterals', GPKG, 'laterals', show=m.layer('laterals'), stroke=v('well'), weight=0.4, opacity=0.75)
    f.fill('river', GPKG, 'river', show=m.layer('river'), fill=v('water'))
    f.fill('ponds', GPKG, 'waterbodies', show=m.layer('ponds'), fill=v('water'))
    streams = m.layer('streams')
    f.line('streams', GPKG, 'streams', where='kind == "named"', show=streams, stroke=v('water'), weight=v('stream.weight'))
    f.data('little-missouri', GPKG, 'streams', where='kind == "river"', show=streams)
    f.fill('rights-of-way', GPKG, 'rights_of_way', where='kind == "road"', show=m.layer('rights-of-way'), fill=v('row'), opacity=v('row.opacity'))
    f.fill('trail-right-of-way', GPKG, 'rights_of_way', where='kind == "trail"', show=m.layer('trail-right-of-way'), fill=v('trail'), opacity=v('row.opacity'))
    f.line('allotments', GPKG, 'allotments', show=m.layer('allotments'), stroke=v('pasture'), weight=v('allotment.weight'))
    f.fill('pastures', GPKG, 'pastures', show=m.layer('pastures'), stroke=v('pasture'), weight=v('pasture.weight'), dash=[2.4, 1.6])
    f.line('roads-well', GPKG, 'roads_fs', where='kind == "well"', show=m.layer('roads-well'), stroke=v('road'), weight=v('road.forest'), dash=[1.6, 1.2])
    f.line('roads-forest', GPKG, 'roads_fs', where='kind != "well"', show=m.layer('roads-forest'), stroke=v('road'), weight=v('road.forest'))
    f.line('roads-county', GPKG, 'roads_county', show=m.layer('roads-county'), stroke=v('road'), weight=v('road.county'))
    f.fill('gravel', GPKG, 'gravel_quarter', show=m.layer('gravel'), stroke=v('gravel'), weight=1.2)
    f.fill('tracts', GPKG, 'tracts', show=m.layer('tracts'), fill=v('ranch'), opacity=v('ranch.tint'))
    ranch = m.layer('ranchlands')
    f.fill('ranch-casing', GPKG, 'ranchlands', show=ranch, stroke='#ffffff', weight=3.0, opacity=0.7)
    f.fill('ranchlands', GPKG, 'ranchlands', show=ranch, stroke=v('ranch'), weight=v('ranch.weight'))
    f.fill('park', GPKG, 'park', show=m.layer('owner-park'), stroke='#5F7F52', weight=0.5)
    wells = m.layer('wells')
    f.point('wells-former', GPKG, 'wells', where='state == "former"', show=wells, radius=1.3, fill='#ffffff', stroke=v('well'), weight=0.5)
    f.point('wells-idle', GPKG, 'wells', where='state == "idle"', show=wells, radius=1.3, fill=v('section'), stroke=v('well'), weight=0.5)
    f.point('wells-active', GPKG, 'wells', where='state == "active"', show=wells, radius=1.3, fill=v('well'), stroke='#ffffff', weight=0.4)
    f.point('pads', GPKG, 'pads', where='state == "active"', show=m.layer('pads'), radius=1.5, fill=v('well'), stroke='#ffffff', weight=0.5)

    lines = ['ranchlands', 'roads-county', 'roads-forest', 'streams', 'allotments', 'townships']
    f.label('tracts', lambda r: f'{r.phase}, {r.year:.0f}  ·  {r.gis_acres:,.0f} acres', 'area', key='tract', style='sans-semibold', size=m['label.tract'],
            color=v('ranch'), priority=1, inside=True, avoid=lines, show=ranch)
    f.label('park', lambda r: 'Elkhorn Ranch Unit', 'area', key='name', style='sans-semibold', size=m['label.park'], color='#3F5F35', priority=1, avoid=lines)
    f.label('little-missouri', 'name', 'line', style='sans-italic', size=m['label.water'], color='#ffffff', priority=2, on_line=True, spread=True,
            max_spacing=0.5, spread_fraction=0.25, smooth=3, max_dev=40, repeat=420)
    f.label('streams', 'name', 'line', style='sans-italic', size=m['label.stream'], color='#3F6078', priority=3, repeat=300, avoid=lines)
    f.label('roads-county', 'name', 'line', size=m['label.road'], color=INK, priority=4, repeat=320, avoid=['ranchlands', 'streams', 'allotments'])
    f.label('roads-forest', 'name', 'line', size=m['label.road'] * 0.9, color=STONE, priority=7, repeat=400, avoid=lines, max_clutter=1.5)
    f.label('pastures', 'pasture', 'area', size=m['label.pasture'], color='#4F6F44', priority=6, per_feature=True, inside=True, quiet=True, avoid=lines)
    f.label('sections', lambda r: f'{r.section:.0f}', 'area', key='trs', size=m['label.section'], color='#8A8F94', priority=8, inside=True, quiet=True, avoid=lines)
    f.label('townships', 'name', 'area', size=m['label.section'] * 1.25, color='#8A8F94', priority=9, inside=True, quiet=True, avoid=lines)
