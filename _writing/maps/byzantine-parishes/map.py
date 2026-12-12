"""Byzantine-Rite Catholic Parishes of the United States: the print form of the web map byzantine-parishes. Built by
the print engine in the davalerio.com repo: cd _writing/print && uv run build.py <this folder>
Two letter pages: the country, with Alaska and Hawaii inset, and a closer view from Ohio to New England.
The web map (_writing/maps/byzantine-parishes.yaml) is the source of truth: its title, credits, legend, layers and
colours are this map's defaults and are followed until print changes them. Everything tunable is declared here with
its default; settings.json beside this file holds what print has changed."""
from printmap import number, color, text, view, labels, legend, web, STONE

NAME = 'Byzantine Catholic Parishes'
PROJECT = 'Byzantine Catholic Parishes'  # its project in the Drive GIS folder: the data it draws, and where its PDF and PNG go
WEB = 'byzantine-parishes'
OUTPUT = 'Byzantine-Rite-Catholic-Parishes-Map'
GPKG, COAL = 'Byzantine Catholic Parishes.gpkg', 'Coal Fields.gpkg'
ALBERS = 'EPSG:5070'                                   # NAD 83, Albers equal-area conic for the lower 48
ALASKA = 'EPSG:3338'
HAWAII = '+proj=aea +lat_1=8 +lat_2=18 +lat_0=13 +lon_0=-157 +x_0=0 +y_0=0 +datum=NAD83 +units=m +no_defs'

GROUPS = [  # the layer's `group`, its setting key, its name in the panel, and its count (the largest are drawn first)
    ('Ruthenian: Pittsburgh', 'pittsburgh', 'Ruthenian: Pittsburgh', 82), ('Ruthenian: Passaic', 'passaic', 'Ruthenian: Passaic', 91),
    ('Ruthenian: Parma', 'parma', 'Ruthenian: Parma', 35), ('Ruthenian: Phoenix', 'phoenix', 'Ruthenian: Phoenix', 29),
    ('Ukrainian', 'ukrainian', 'Ukrainian', 237), ('Melkite', 'melkite', 'Melkite', 61),
    ('Romanian', 'romanian', 'Romanian', 22), ('Other', 'other', 'Italo-Albanian, Russian, Belarusian', 5)]
RANKS = [  # the coal field ranks as the web map groups them: setting key, name, the ranks in the data
    ('anthracite', 'Anthracite', ['Anthracite']), ('bituminous', 'Bituminous', ['Low Volatile Bituminous', 'Medium and High Volatile Bituminous']),
    ('subbituminous', 'Subbituminous', ['Subbituminous']), ('lignite', 'Lignite', ['Lignite'])]

SETTINGS = [
    text('title', 'Title, Page 1', 'Text', web.title),
    text('subtitle', 'Subtitle, Page 1', 'Text', '562 Parishes, Missions and Communities by Jurisdiction and Eparchy'),
    text('title2', 'Title, Page 2', 'Text', 'Byzantine-Rite Catholic Parishes of the Northeast'),
    text('subtitle2', 'Subtitle, Page 2', 'Text', 'Ohio to New England, Where Most of the Parishes Are'),
    text('credits', 'Credits', 'Text', web.credits('Albers equal-area conic, NAD 83  ·  Map by David A. Valerio  ·  {date}')),
    legend(value=web.legend),
    view('view', 'Extent, the Country', 'Extents', [-96.0, 38.45], 5000.0),
    view('view.alaska', 'Extent, Alaska', 'Extents', [-151.5, 63.2], 2700.0),
    view('view.hawaii', 'Extent, Hawaii', 'Extents', [-157.3, 20.6], 720.0),
    view('view.northeast', 'Extent, Ohio to New England', 'Extents', [-76.7, 41.45], 1430.0),
    *[color(f'group.{k}', name, 'Parishes', web.paint('parishes', group)) for group, k, name, _ in GROUPS],
    color('parish.edge', 'Dot Edge', 'Parishes', web.paint('parishes', prop='circle-stroke-color')),
    number('parish.size', 'Dot Size', 'Parishes', 2.0, 0.8, 5, 0.1, 'structure'),
    *[color(f'coal.{k}', name, 'Coal Fields', web.paint('coal', ranks[0] if k != 'lignite' else None)) for k, name, ranks in RANKS],
    color('state.line', 'State Lines', 'States', web.paint('states')),
    number('state.weight', 'State Line Weight', 'States', 0.5, 0, 2, 0.05),
    number('label.state', 'State Code Size', 'Labels', 5.5, 3, 10, 0.25, 'structure'),
    labels(),
]


def draw(m, f, codes=True):
    """The coal fields, the states and the parishes in one frame: the largest parish groups beneath, so the small ones are not hidden."""
    v = m.var
    states, coal, parishes = m.layer('states'), m.layer('coal'), m.layer('parishes')
    f.fill('states', GPKG, 'states', show=states, fill='#ffffff')
    for k, _, ranks in RANKS:
        f.fill(f'coal-{k}', COAL, 'coal_fields', where=f'rank in {ranks!r}', show=coal, fill=v(f'coal.{k}'))
    f.fill('state-lines', GPKG, 'states', show=states, stroke=v('state.line'), weight=v('state.weight'))
    for group, key, _, _ in sorted(GROUPS, key=lambda g: -g[3]):
        f.point(f'parishes-{key}', GPKG, 'parishes', where=f'group == "{group}"', show=parishes, radius=m['parish.size'],
                fill=v(f'group.{key}'), stroke=v('parish.edge'), weight=0.45)
    if codes:
        f.label('states', 'STUSPS', 'area', show=states, size=m['label.state'], color=STONE, priority=5, inside=True, quiet=True)


def pages(m):
    M = 34
    items = m['legend']
    # page 1: the country, the legend at its right
    p = m.page('Letter Landscape', m['title'], m['subtitle'], m['credits'])
    p.place(title=(M, 19), subtitle=(M, 46.5), rule=(M, 68, 724), scale=[('main', M, 540, 90, 'mi', 2)], credits=(232, 540, 500))
    p.legend(items, rect=(632, 80, 126, 300), size=6.5, lead=9)
    f = p.frame(ALBERS, m['view'], rect=(M, 76, 582, 454), border=False)
    draw(m, f)
    for key, crs, rect in (('alaska', ALASKA, (M, 404, 118, 86)), ('hawaii', HAWAII, (166, 446, 62, 44))):
        draw(m, p.frame(crs, m[f'view.{key}'], key=key, rect=rect, border=False))
    # page 2: Ohio to New England
    q = m.page('Letter Landscape', m['title2'], m['subtitle2'], m['credits'], keys=('title2', 'subtitle2', 'credits'))
    q.place(title=(M, 19), subtitle=(M, 46.5), rule=(M, 68, 724), scale=[('main', M, 540, 90, 'mi', 2)], credits=(232, 540, 500))
    q.legend(items, rect=(632, 80, 126, 300), size=6.5, lead=9)
    draw(m, q.frame(ALBERS, m['view.northeast'], rect=(M, 76, 582, 454)))
