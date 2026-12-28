"""Byzantine-Rite Catholic Parishes of the United States: the print form of the web map byzantine-parishes. Built by
the print engine in the davalerio.com repo: cd _writing/print && uv run build.py <this folder>
Eight letter pages: the country, with Alaska and Hawaii inset; a closer view from Ohio to New England, with county
lines; and four close-ups where the parishes stand thickest, each with its parish towns and counties named (western
Pennsylvania and eastern Ohio, the anthracite region, New York to Philadelphia, and Chicago beside Detroit); then the
country twice more, divided among the four Ruthenian eparchies and among the four Ukrainian ones.
The web map (_writing/maps/byzantine-parishes.yaml) is the source of truth: its title, credits, legend, layers and
colours are this map's defaults and are followed until print changes them. Everything tunable is declared here with
its default; settings.json beside this file holds what print has changed."""
from printmap import number, color, text, view, labels, legend, web, STONE, INK

NAME = 'Byzantine Catholic Parishes'
PROJECT = 'Byzantine Catholic Parishes'  # its project in the Drive GIS folder: the data it draws, and where its PDF and PNG go
WEB = 'byzantine-parishes'
OUTPUT = 'Byzantine-Rite-Catholic-Parishes-Map'
GPKG = 'Byzantine Catholic Parishes.gpkg'
ALBERS = 'EPSG:5070'                                   # NAD 83, Albers equal-area conic for the lower 48
ALASKA = 'EPSG:3338'
HAWAII = '+proj=aea +lat_1=8 +lat_2=18 +lat_0=13 +lon_0=-157 +x_0=0 +y_0=0 +datum=NAD83 +units=m +no_defs'

RUTHENIAN = 'Ruthenian: Pittsburgh'   # the four Ruthenian eparchies are one group, in one colour, read from the first
GROUPS = [  # a `group` of the layer the web colour is read by, its setting key, its name in the panel, the rows it
    # holds, and its count (the largest are drawn first)
    (RUTHENIAN, 'ruthenian', 'Ruthenian', 'group.str.startswith("Ruthenian")', 237),
    *[(g, k, name, f'group == "{g}"', n) for g, k, name, n in (
        ('Ukrainian', 'ukrainian', 'Ukrainian', 237), ('Melkite', 'melkite', 'Melkite', 61),
        ('Romanian', 'romanian', 'Romanian', 22), ('Other', 'other', 'Italo-Albanian, Russian, Belarusian', 5))]]
CLOSEUPS = [  # the close-up pages: setting key, title, subtitle, centre, width in km
    ('pittsburgh', 'Byzantine-Rite Catholic Parishes of Western Pennsylvania and Eastern Ohio',
     'Pittsburgh and the Monongahela Valley to Youngstown and Cleveland', [-80.35, 40.75], 330.0),
    ('anthracite', 'Byzantine-Rite Catholic Parishes of the Anthracite Region',
     'Scranton and Wilkes-Barre to Hazleton, Shamokin, and Pottsville', [-76.05, 41.07], 175.0),
    ('newyork', 'Byzantine-Rite Catholic Parishes from New York to Philadelphia',
     'New York City, New Jersey, the Lehigh Valley, and Philadelphia', [-74.65, 40.45], 265.0)]
EPARCHIES = [  # a church whose eparchies divide the country: its setting key, its page's title and subtitle, and each
    # eparchy's setting key, name, and where its name is set (offshore where the ground is too crowded for it)
    ('ruthenian', 'Ruthenian Eparchies of the United States', 'Phoenix, Parma, Pittsburgh, and Passaic', (
        ('phoenix', 'Eparchy of Phoenix', (-107.8, 46.3)), ('parma', 'Eparchy of Parma', (-98.7, 44.3)),
        ('pittsburgh', 'Archeparchy of Pittsburgh', (-93.0, 27.8)), ('passaic', 'Eparchy of Passaic', (-72.7, 35.4)))),
    ('ukrainian', 'Ukrainian Eparchies of the United States', 'St. Nicholas in Chicago, St. Josaphat in Parma, Philadelphia, and Stamford', (
        ('chicago', 'Eparchy of St. Nicholas in Chicago', (-108.2, 46.2)), ('josaphat', 'Eparchy of St. Josaphat in Parma', (-76.2, 31.0)),
        ('philadelphia', 'Archeparchy of Philadelphia', (-71.3, 36.6)), ('stamford', 'Eparchy of Stamford', (-67.6, 42.1))))]

SETTINGS = [
    text('title', 'Title, Page 1', 'Text', web.title),
    text('subtitle', 'Subtitle, Page 1', 'Text', '562 Parishes, Missions, and Communities by Church'),
    text('title2', 'Title, Page 2', 'Text', 'Byzantine-Rite Catholic Parishes of the Northeast'),
    text('subtitle2', 'Subtitle, Page 2', 'Text', 'Ohio to New England, Where Most of the Parishes Are'),
    *[s for n, (k, title, sub, _, _) in enumerate(CLOSEUPS, 3) for s in (
        text(f'title{n}', f'Title, Page {n}', 'Text', title), text(f'subtitle{n}', f'Subtitle, Page {n}', 'Text', sub))],
    text('title6', 'Title, Page 6', 'Text', 'Byzantine-Rite Catholic Parishes of Chicago and Detroit'),
    text('subtitle6', 'Subtitle, Page 6', 'Text', 'Chicago and Northwest Indiana, and Detroit, at One Scale'),
    *[s for n, (_, title, sub, _) in enumerate(EPARCHIES, 7) for s in (
        text(f'title{n}', f'Title, Page {n}', 'Text', title), text(f'subtitle{n}', f'Subtitle, Page {n}', 'Text', sub))],
    text('credits', 'Credits', 'Text', web.credits('Albers equal-area conic, NAD 83, Map by David A. Valerio, {date}')),
    legend(value=web.legend),
    view('view', 'Extent, the Country', 'Extents', [-96.0, 38.45], 5000.0),
    view('view.alaska', 'Extent, Alaska', 'Extents', [-151.5, 63.2], 2700.0),
    view('view.hawaii', 'Extent, Hawaii', 'Extents', [-157.3, 20.6], 720.0),
    view('view.northeast', 'Extent, Ohio to New England', 'Extents', [-76.7, 41.45], 1430.0),
    *[view(f'view.{k}', f'Extent, Page {n}', 'Extents', centre, km) for n, (k, _, _, centre, km) in enumerate(CLOSEUPS, 3)],
    view('view.chicago', 'Extent, Chicago', 'Extents', [-87.84, 41.75], 90.0),
    view('view.detroit', 'Extent, Detroit', 'Extents', [-83.22, 42.4], 90.0),
    *[color(f'group.{k}', name, 'Parishes', web.paint('parishes', group)) for group, k, name, _, _ in GROUPS],
    color('parish.edge', 'Dot Edge', 'Parishes', web.paint('parishes', prop='circle-stroke-color')),
    number('parish.size', 'Dot Size', 'Parishes', 2.0, 0.8, 5, 0.1, 'structure'),
    number('parish.closeup', 'Dot Size, Close-Ups', 'Parishes', 2.8, 0.8, 6, 0.1, 'structure'),
    color('state.line', 'State Lines', 'States', web.paint('states')),
    number('state.weight', 'State Line Weight', 'States', 0.5, 0, 2, 0.05),
    color('county.line', 'County Lines', 'Counties', web.paint('counties')),
    number('county.weight', 'County Line Weight', 'Counties', 0.2, 0, 1, 0.05),
    *[color(f'eparchy.{k}', name, 'Eparchies', web.paint(f'eparchies-{church}', name)) if k in ('phoenix', 'pittsburgh', 'chicago', 'philadelphia')
      else color(f'eparchy.{k}', name, 'Eparchies', web.paint(f'eparchies-{church}')) for church, _, _, held in EPARCHIES for k, name, _ in held],
    number('eparchy.weight', 'Boundary Weight', 'Eparchies', 1.2, 0, 3, 0.05),
    number('label.eparchy', 'Eparchy Name Size', 'Labels', 7.5, 3, 12, 0.25, 'structure'),
    number('label.state', 'State Code Size', 'Labels', 5.5, 3, 10, 0.25, 'structure'),
    number('label.city', 'City Name Size', 'Labels', 5.5, 3, 10, 0.25, 'structure'),
    number('label.county', 'County Name Size', 'Labels', 5.5, 3, 10, 0.25, 'structure'),
    labels(),
]


def draw(m, f, codes=True, counties=False, cities=3, names=False, size=None, far=4, church=None):
    """The states and the parishes in one frame, the largest parish groups beneath so the small ones are not hidden; a
    parish a filled dot, and a mission or other community a ring. With `counties`, the county lines; `cities` names
    the cities with at least that many parishes; `names` names the counties that hold a parish; `far` is how many
    steps a hemmed-in city's name may stand off from its dots; `church` names the church whose eparchies are tinted
    beneath, with the lines between them."""
    v = m.var
    states, parishes, missions = m.layer('states'), m.layer('parishes'), m.layer('missions')
    lines = m.layer('counties') and counties
    size = size or m['parish.size']
    f.fill('states', GPKG, 'states', show=states, fill='#ffffff')
    for key, _, _, held in EPARCHIES:
        tinted = m.layer(f'eparchies-{key}')
        if key == church:
            for k, name, _ in held:
                f.fill(f'eparchy-{k}', GPKG, 'eparchies', where=f'church == "{key.title()}" and eparchy == "{name}"', show=tinted, fill=v(f'eparchy.{k}'))
    f.fill('counties', GPKG, 'counties', show=lines, stroke=v('county.line'), weight=v('county.weight'), opacity=0.6)
    f.fill('parish-counties', GPKG, 'counties', where='parishes > 0', show=lines and names, cite=False)
    f.fill('state-lines', GPKG, 'states', show=states, stroke=v('state.line'), weight=v('state.weight'))
    if church:
        f.line('eparchy-lines', GPKG, 'eparchy_lines', where=f'church == "{church.title()}"', show=m.layer(f'eparchy-lines-{church}'),
               stroke=v(f'group.{church}'), weight=v('eparchy.weight'))
    f.data('cities', GPKG, 'cities', where=f'parishes >= {cities}', show=parishes or missions)
    for _, key, _, rows, _ in sorted(GROUPS, key=lambda g: -g[4]):
        f.point(f'missions-{key}', GPKG, 'parishes', where=f'{rows} and status != "Parish"', show=missions,
                radius=size * 0.85, fill='#ffffff', stroke=v(f'group.{key}'), weight=size * 0.34)
    for _, key, _, rows, _ in sorted(GROUPS, key=lambda g: -g[4]):
        f.point(f'parishes-{key}', GPKG, 'parishes', where=f'{rows} and status == "Parish"', show=parishes,
                radius=size, fill=v(f'group.{key}'), stroke=v('parish.edge'), weight=0.45)
    f.label('cities', 'city', 'point', key='key', size=m['label.city'], color=INK, priority=4, gap=size + 1.2,
            reach=(size + 5, size + 10, size + 16, size + 24)[:far])   # the cities with the most parishes first, a hemmed-in one set off from the crowd
    if names:
        f.label('parish-counties', 'NAME', 'area', key='GEOID', size=m['label.county'], color=STONE, priority=6, inside=True)
    if codes:
        f.label('states', 'STUSPS', 'area', show=states, size=m['label.state'], color=STONE, priority=5, inside=True, quiet=True)


def pages(m):
    M = 34

    def page(n, title, subtitle, church=None):
        p = m.page('Letter Landscape', m[title], m[subtitle], m['credits'], keys=(title, subtitle, 'credits'))
        p.place(title=(M, 19), subtitle=(M, 46.5), rule=(M, 68, 724), scale=[('main', M, 540, 90, 'mi', 2)], credits=(232, 540, 500))
        # the key to a church's eparchial boundary stands only on the page that draws it
        items = [{**g, 'items': [it for it in g['items'] if not it.get('layers') or f'eparchy-lines-{church}' in it['layers']]} for g in m['legend']]
        p.legend([g for g in items if g['items']], rect=(632, 80, 126, 300), size=6.5, lead=9)
        return p

    def country(p, church=None):
        """The whole country, Alaska and Hawaii in frames of their own, with one church's eparchies when it is named."""
        f = p.frame(ALBERS, m['view'], rect=(M, 76, 582, 454), border=False)
        draw(m, f, far=2, church=church)
        for key, crs, rect in (('alaska', ALASKA, (M, 404, 118, 86)), ('hawaii', HAWAII, (166, 446, 62, 44))):
            draw(m, p.frame(crs, m[f'view.{key}'], key=key, rect=rect, border=False), cities=99, church=church)
        return f

    # page 1: the country, the legend at its right
    country(page(1, 'title', 'subtitle'))
    # page 2: Ohio to New England, with county lines
    draw(m, page(2, 'title2', 'subtitle2').frame(ALBERS, m['view.northeast'], rect=(M, 76, 582, 454)), counties=True, cities=3)
    # pages 3 to 5: the close-ups, every parish town and parish county named
    for n, (k, _, _, _, _) in enumerate(CLOSEUPS, 3):
        draw(m, page(n, f'title{n}', f'subtitle{n}').frame(ALBERS, m[f'view.{k}'], rect=(M, 76, 582, 454)),
             counties=True, cities=1, names=True, size=m['parish.closeup'])
    # page 6: Chicago and Detroit side by side at one scale, which the one scale bar gives
    q = page(6, 'title6', 'subtitle6')
    for key, x in (('chicago', M), ('detroit', M + 297)):
        draw(m, q.frame(ALBERS, m[f'view.{key}'], key='main' if key == 'chicago' else key, rect=(x, 76, 285, 454)),
             counties=True, cities=1, names=True, size=m['parish.closeup'])
    # pages 7 and 8: the country divided among the Ruthenian eparchies, then among the Ukrainian ones
    for n, (church, _, _, held) in enumerate(EPARCHIES, 7):
        f = country(page(n, f'title{n}', f'subtitle{n}', church), church)
        for _, name, at in held:
            f.note(name.replace(' of ', ' of\n', 1), at, style='sans-semibold', size=m['label.eparchy'], color=INK)
