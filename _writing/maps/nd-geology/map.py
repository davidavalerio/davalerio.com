"""Geologic Map of North Dakota: the print form of the web map nd-geology, a 36 × 24 inch poster. Built by the print
engine in the davalerio.com repo: cd _writing/print && uv run build.py <this folder>
The web map (_writing/maps/nd-geology.yaml) is the source of truth: its title, credits, legend, layers and
colours (the unit colours and the legend's wording, condensed from the survey's descriptions) are this map's defaults
and are followed until print changes them. Everything tunable is declared here with its default; settings.json beside
this file holds what print has changed."""
from printmap import number, color, text, choice, toggle, view, labels, legend, web, PAGES, INK, STONE

NAME = 'North Dakota Geology'
PROJECT = 'North Dakota Geology'  # its project in the Drive GIS folder: the data it draws, and where its PDF and PNG go
WEB = 'nd-geology'
OUTPUT = 'North-Dakota-Geologic-Map'
GPKG, DEM = 'North Dakota Geology.gpkg', 'Elevation.tif'

UNITS = [  # heading, [(code, colour, wording)]: the codes drawn, in the order of the web map's legend (colours and wording are the web map's)
    ('Oahe Formation · Holocene', [('Qor', '#FBF1B8', 'River sediment: overbank clay and sand over channel sand'), ('Qod', '#F3DC74', 'Windblown sand in dunes'),
                                   ('Qol', '#EBDFB2', 'Windblown silt'), ('Qop', '#DBE8E3', 'Pond sediment in ephemeral ponds'), ('ls', '#D9B79C', 'Landslide deposits')]),
    ('Coleharbor Group · Pleistocene', [('Qccg', '#DBE9C9', 'Collapsed glacial sediment, gently undulating'), ('Qccu', '#C2DCAC', 'Collapsed glacial sediment, undulating'),
                                        ('Qccr', '#A4CB8E', 'Collapsed glacial sediment, rolling'), ('Qcch', '#80B373', 'Collapsed glacial sediment, hilly'),
                                        ('Qcdc', '#D4DEA0', 'Collapsed sediment draped over older topography'), ('Qcdg', '#E5E9BF', 'Draped over older glacial topography'),
                                        ('Qcdn', '#EEF0D8', 'Draped over nonglacial topography'), ('Qcm', '#B3D5C4', 'On subglacially molded ridges and grooves'),
                                        ('Qct', '#8FB9A5', 'On glacial thrust masses'), ('Qcer', '#CDE2DC', 'Eroded by meltwater rivers'),
                                        ('Qces', '#DFE8D2', 'Eroded by slopewash on valley sides'), ('Qcew', '#C4DCE6', 'Eroded by waves'),
                                        ('Qcs', '#CDBB8C', 'Shoreline sediment: beach-ridge complexes'),
                                        ('Qcoh', '#A9C4E0', 'Ice-walled-lake and collapsed lake sediment'), ('Qcof', '#C8D8EE', 'Proglacial-lake sediment'),
                                        ('Qcoe', '#B6BFE0', 'Eroded lake sediment on valley sides'), ('Qcrf', '#F6D48A', 'River sediment of outwash plains and terraces'),
                                        ('Qcrh', '#E9B466', 'Collapsed river sediment')]),
    ('Pliocene to Holocene', [('QTu', '#EADBC1', 'Terrace, fan and pediment sediment, undivided'), ('QTou', '#F2E19C', 'Windblown and older sand, undivided')]),
    ('Tertiary', [('Tm', '#F6D2B8', 'Sandstone and limestone, Oligocene to Pliocene'), ('Tw', '#F0B39B', 'White River Group, Oligocene'),
                  ('Tg', '#E3996B', 'Golden Valley Formation, Paleocene–Eocene'), ('Ts', '#CBB39D', 'Sentinel Butte Formation, Paleocene'),
                  ('Tb', '#F0D79C', 'Bullion Creek Formation, Paleocene'), ('Tp', '#D9A982', 'Slope Formation, Paleocene'),
                  ('Tc', '#AAB7A4', 'Cannonball Formation, Paleocene, marine'), ('Tl', '#C99271', 'Ludlow Formation, Paleocene')]),
    ('Cretaceous', [('Kh', '#A3D0B6', 'Hell Creek Formation'), ('Kf', '#7FBEA6', 'Fox Hills Formation, marine'), ('Kp', '#93AAA2', 'Pierre Formation, marine shale'),
                    ('Kn', '#B5CFC9', 'Niobrara and Carlile Formations, marine shale')]),
]
CODES = [c for _, items in UNITS for c, _, _ in items] + ['water', 'SP']

SETTINGS = [
    choice('page', 'Page', 'Page', 'Display 36 × 24', ['Display 36 × 24', 'Tabloid Landscape']),
    view('view', 'Extent', 'Page', [-100.3413, 47.5166], 604.0),
    text('title', 'Title', 'Text', web.title),
    text('subtitle', 'Subtitle', 'Text', 'Surface Geology after Lee Clayton (1980), 1:500,000'),
    text('credits', 'Credits', 'Text', web.credits('UTM zone 14N, WGS 84  ·  Shaded relief from 100 m elevation  ·  Map by David A. Valerio  ·  {date}')),
    legend(value=web.legend),
    number('relief.exaggeration', 'Exaggeration', 'Relief', 2, 1, 10, 0.5, 'geometry'),
    number('relief.strength', 'Shading Strength', 'Relief', 0.9, 0, 1.5, 0.05, 'geometry'),
    number('units.opacity', 'Unit Colour Strength', 'Units', 1, 0.2, 1, 0.05),
    *[color(f'unit.{c}', c if c != 'water' else 'Water', 'Unit Colours', web.paint('units', c)) for c in CODES],
    color('outside', 'Ground Outside the Map', 'Lines', '#D9DADB'),
    color('county.color', 'County Lines', 'Lines', web.paint('counties')),
    number('county.weight', 'County Line Weight', 'Lines', 0.6, 0, 2, 0.05),
    number('county.opacity', 'County Line Opacity', 'Lines', 0.55, 0, 1, 0.05),
    color('ice.color', 'Ice Margin', 'Lines', web.paint('ice-known')),
    number('ice.weight', 'Ice Margin Weight', 'Lines', 1.0, 0, 3, 0.05),
    color('erratics.color', 'Limit of Erratics', 'Lines', web.paint('erratics')),
    color('esker.color', 'Esker', 'Lines', web.paint('eskers')),
    color('town.fill', 'Towns', 'Towns', web.paint('towns')),
    color('town.edge', 'Town Edge', 'Towns', web.paint('towns', prop='circle-stroke-color')),
    toggle('codes.show', 'Unit Codes on the Map', 'Labels', True),
    number('label.city', 'City Name Size', 'Labels', 10, 6, 20, 0.5, 'structure'),
    number('label.town', 'Town Name Size', 'Labels', 7, 4, 14, 0.25, 'structure'),
    number('label.code', 'Unit Code Size', 'Labels', 4.5, 3, 9, 0.25, 'structure'),
    number('label.water', 'Water Name Size', 'Labels', 8, 5, 16, 0.5, 'structure'),
    labels(),
]


def pages(m):
    v = m.var
    p = m.page(m['page'], m['title'], m['subtitle'], m['credits'])
    W, H = p.W / p.k, p.H / p.k
    M, gap, cw = 28, 22, 240
    fw = W - 2 * M - gap - cw               # the state across the top left, at its own proportions
    fh = round(fw * 376.6 / 604)
    cx = M + fw + gap                       # the legend down the right; the title block and the rest beneath the map
    by = M + fh + 18
    p.place(title=(M, by + 4), title_size=26, subtitle=(M, by + 42), subtitle_size=9.5, rule=(M, by + 62, 420),
            credits=(M, by + 74, 420 - 40),
            scale=[('main', M + fw - 170, by + 8, 160, 'mi', 4), ('main', M + fw - 170, by + 32, 160, 'km', 5)], north=('main', M + fw, by + 64))
    p.legend(m['legend'], rect=(cx, M, cw, H - 2 * M), columns=1, swatch=(20, 10), size=6.4, lead=8.4)
    f = p.frame('EPSG:32614', m['view'], rect=(M, M, fw, fh))

    units = m.layer('units')
    f.relief(DEM, show=m.layer('hillshade'), low=0, high=1, stops=['#ffffff', '#ffffff'], hole='#f4f4f4', exaggeration=m['relief.exaggeration'], strength=m['relief.strength'])
    for code in CODES:
        f.fill(f'unit-{code}', GPKG, 'surface_geology', where=f'Abbreviation == "{code}"', show=units, fill=v(f'unit.{code}'), blend='multiply', opacity=v('units.opacity'))
    f.fill('outside', GPKG, 'study_area', invert=True, fill=v('outside'), blend='multiply')
    f.line('counties', GPKG, 'counties', show=m.layer('counties'), stroke=v('county.color'), weight=v('county.weight'), opacity=v('county.opacity'))
    f.fill('study', GPKG, 'study_area', stroke=INK, weight=1.0, cite=False)
    f.line('eskers', GPKG, 'linear_features', where='FEATURE1 == "Esker"', show=m.layer('eskers'), stroke=v('esker.color'), weight=0.8)
    f.line('erratics', GPKG, 'linear_features', where='FEATURE1 == "Erratic Margin"', show=m.layer('erratics'), stroke=v('erratics.color'), weight=0.9, dash=[0.1, 2.2])
    f.line('ice-uncertain', GPKG, 'linear_features', where='FEATURE1 == "Ice Margin" and FEATURE2 == "Uncertain"', show=m.layer('ice-uncertain'), stroke=v('ice.color'), weight=v('ice.weight'), dash=[3.2, 1.8])
    f.line('ice', GPKG, 'linear_features', where='FEATURE1 == "Ice Margin" and FEATURE2 != "Uncertain"', show=m.layer('ice-known'), stroke=v('ice.color'), weight=v('ice.weight'))
    towns = m.layer('towns')
    f.point('towns', GPKG, 'towns', where='pop2020 <= 20000', show=towns, radius=1.9, fill=v('town.fill'), stroke=v('town.edge'), weight=0.8)
    f.point('cities', GPKG, 'towns', where='pop2020 > 20000', show=towns, radius=2.3, fill=v('town.fill'), stroke=v('town.edge'), weight=0.9)

    lines = ['counties', 'ice', 'ice-uncertain', 'erratics', 'eskers', 'study']
    f.label('cities', 'name', 'point', style='sans-semibold', size=m['label.city'], priority=1, avoid=lines, clear=lines, within='study')
    f.label('towns', 'name', 'point', style='sans', size=m['label.town'], priority=2, avoid=lines, clear=lines, within='study')
    if m['codes.show'] and units:
        for code in [c for c in CODES if c != 'water']:
            f.label(f'unit-{code}', 'Abbreviation', 'area', size=m['label.code'], color='#5A6066', priority=6, per_feature=True, inside=True, quiet=True)

    water = dict(style='sans-italic', size=m['label.water'], color='#2f5f8a')
    f.note('Lake Sakakawea', [-102.05, 47.62], rotate=-26, **water)
    f.note('Lake Oahe', [-100.58, 46.3], rotate=78, **water)
    f.note('Missouri River', [-101.07, 47.12], rotate=64, **water)
    f.note('Little Missouri River', [-103.60, 47.12], rotate=82, **water)
    f.note('Yellowstone River', [-103.74, 47.91], rotate=-18, **water)     # in the state, beside its mouth
    f.note('Red River', [-96.98, 47.65], rotate=88, **water)
    far = dict(size=7, color='#8A8F94', spacing=1.6)
    f.note('Saskatchewan', [-102.6, 49.075], **far)
    f.note('Manitoba', [-98.4, 49.075], **far)
    f.note('Montana', [-104.17, 47.3], rotate=90, **far)
    f.note('Minnesota', [-96.5, 47.3], rotate=90, **far)
    f.note('South Dakota', [-100.3, 45.875], **far)
