"""The Basin, Exploded: the tabloid page, as a print map. Built by the print engine in the davalerio.com repo:
cd _writing/print && uv run build.py <this folder>
The picture is the Blender render build.sh leaves in the project's Render/ folder (final.png, with final.json and
scene.json, which say where the render sits and where each sheet, town and depth mark falls in it, and its citation). Every name and figure is a label on
the picture, set where the render's own camera puts it and free to be dragged in the workbench. The settings here
(text and label pins) share settings.json with the render's own. It is the print form of the web map basin-exploded
(_writing/maps/basin-exploded.yaml), whose title and credits are its defaults, followed until print changes them."""
import json, math, os
import numpy as np
from shapely.geometry import LineString, Point, Polygon
import text as T
from printmap import text, labels, web, INK, STONE, BuildError

NAME = 'Basin Exploded'
PROJECT = 'Basin Exploded'  # its project in the Drive GIS folder: the data it draws, and where its PDF and PNG go
PNG = True                  # every build draws the PNG: the map's page on the site shows it
WEB = 'basin-exploded'
HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {'ground': ('Ground Surface', None), 'pierre': ('Pierre Shale and Colorado Group', 'Cretaceous, 97–70 Million Years'),
         'bakken': ('Bakken Formation', 'Devonian–Mississippian,\n368–357 Million Years'),
         'redriver': ('Red River Formation', 'Ordovician, 458–445 Million Years'), 'basement': ('Precambrian Basement', 'Over 542 Million Years')}
PIN = {'Williston': 0.88, 'Watford City': 0.62, 'Dickinson': 0.36}       # how far each town's name stands above its dot, inches

SETTINGS = [
    text('print.title', 'Title', 'Print Page', web.title),
    text('print.subtitle', 'Subtitle', 'Print Page', 'Five Surfaces of the Williston Basin, From the Prairie to the Basement'),
    text('print.note', 'Note', 'Print Page', 'Relief exaggerated {ve} times. Layer spacing not to scale.\nDepths at Watford City.'),
    text('print.credits', 'Credits', 'Print Page', web.credits('David A. Valerio, davalerio.com, {date}')),
    labels('print.labels'),
]


def depth_line(s):
    """A sheet's depth at Watford City, read from the grid as released and rounded to 10 ft."""
    if s['key'] == 'ground':
        return 'Elevation {:,} ft'.format(int(math.floor(-s['watford_depth_sl'] / 10.0 + 0.5) * 10))
    return '{:,} ft Deep'.format(int(math.floor(s['watford_below_ground_ft'] / 10.0 + 0.5) * 10))


def pages(m):
    scene = json.load(open(m.path('Render/scene.json')))
    frame = json.load(open(m.path('Render/final.json')))['frame']
    # the camera the render was made with, as prep.py recorded it, so a camera saved since but not yet rendered cannot
    # move the lettering off the picture
    if 'camera' not in scene:
        raise BuildError('Render/scene.json does not record the camera its render was made with: rebuild the render (build.sh)')
    cam = scene['camera']
    az, el = math.radians(cam['azimuth']), math.radians(cam['elevation'])
    R = np.array([math.cos(az), -math.sin(az), 0.0]); U = np.array([math.sin(az) * math.sin(el), math.cos(az) * math.sin(el), math.cos(el)])
    project = lambda p: (float(np.dot(p, R)), float(np.dot(p, U)))          # scene miles to screen miles, right and up
    PW, PH, M, S = 11.0, 17.0, 0.65, scene['page_mi_per_in']
    RULE_Y = PH - M - 1.02
    TOP = M + 0.94                                                           # the top of the block beneath the stack
    bx0, by0, bx1, by1 = scene['screen_bbox']
    needed = (by1 - by0) / S + max(0.0, max((scene['towns_screen'][n][1] - by1) / S + PIN[n] + 0.2 for n in PIN))
    BOTTOM = TOP + 0.35 + max(0.0, (RULE_Y - 0.15 - TOP - 0.35 - needed) / 2)
    ox, oy = M - bx0 / S, BOTTOM - by0 / S
    pg = lambda sxy: (ox + sxy[0] / S, oy + sxy[1] / S)                      # screen miles to page inches, from the bottom left
    X, Y = lambda x: x * 72, lambda y: (PH - y) * 72                         # page inches to points from the top left
    n = lambda x, y: (x / PW, 1 - y / PH)                                    # page inches to the frame's 0-to-1 positions

    p = m.page('Tabloid Portrait', m['print.title'], m['print.subtitle'], m['print.credits'], keys=('print.title', 'print.subtitle', 'print.credits'))
    GUT = 0.4; BW = (PW - 2 * M - GUT) / 2; RX = M + BW + GUT
    p.place(title=(X(M), X(M) - 6), title_size=36, subtitle=(X(M), X(M) + 44), subtitle_size=14, rule=(X(M), Y(RULE_Y), X(PW - 2 * M)),
            credits=(X(RX), Y(TOP + 0.02), X(BW) - 4), credits_size=8, credits_lead=11.2)
    p.note(m['print.note'].replace('{ve}', f'{scene["ve"]:g}'), X(M), Y(TOP - 0.55 - 0.12), size=7.5, lead=9.75, width=X(BW))
    fx0, fy0, fx1, fy1 = frame
    f = p.image('Render/final.png', (0, 0, X(PW), X(PH)), picture=(X(ox + fx0 / S), Y(oy + fy1 / S), X((fx1 - fx0) / S), X((fy1 - fy0) / S)))

    COL = ox + bx1 / S + 0.22                                                # the column of sheet names beside the stack
    xh = T.metrics('sans-semibold', 10)['x'] / 72
    leaders, names, subs, rings = [], [], [], []
    for s in scene['sheets']:
        ax, ay = pg(s['anchor_screen'])
        leaders.append(LineString([n(ax + 0.04, ay), n(COL - 0.06, ay)]))
        name, sub = NAMES[s['key']]
        names.append((Point(n(COL, ay - 0.035 + xh / 2)), s['key'], name))
        subs.append((Point(n(COL, ay - 0.035 - 0.135 - 0.105 + T.metrics('sans', 7.5)['x'] / 144)), s['key'], (sub + '\n' if sub else '') + depth_line(s)))
        if s['key'] != 'ground':
            rings.append((Point(n(*pg(s['watford_screen']))), s['key']))
    f.shapes('leaders', 'line', leaders, stroke=STONE, weight=0.5)
    f.shapes('sheet-names', 'data', [g for g, _, _ in names], rows={'key': [k for _, k, _ in names], 'text': [t for _, _, t in names]})
    f.shapes('sheet-notes', 'data', [g for g, _, _ in subs], rows={'key': [k for _, k, _ in subs], 'text': [t for _, _, t in subs]})
    f.shapes('rings', 'point', [g for g, k in rings if k != 'bakken'], radius=2.6, stroke=INK, weight=0.6)
    f.shapes('ring-bakken', 'point', [g for g, k in rings if k == 'bakken'], radius=2.6, stroke='#B59F86', weight=0.6)
    stems, dots, tops = [], [], []
    for town, q in scene['towns'].items():
        if town in PIN:
            x, y = pg(scene['towns_screen'][town])
            stems.append(LineString([n(x, y), n(x, y + PIN[town])])); dots.append(Point(n(x, y))); tops.append((Point(n(x, y + PIN[town])), town))
    f.shapes('stems', 'line', stems, stroke=INK, weight=0.5)
    f.shapes('town-dots', 'point', dots, radius=2.0, fill=INK)
    f.shapes('towns', 'data', [g for g, _ in tops], rows={'key': [t for _, t in tops], 'text': [t for _, t in tops]})

    # the scale: fifty miles across the page, and true north as it lies on the ground under this camera
    hlen, xb, yb = 50.0 / S, M + 0.03, TOP - 0.20
    f.shapes('scale', 'line', [LineString([n(xb, yb), n(xb + hlen, yb)])] + [LineString([n(xx, yb), n(xx, yb + 0.05)]) for xx in (xb, xb + hlen / 2, xb + hlen)], stroke=INK, weight=0.8)
    lonlat = lambda x, y: list(n(x, y))
    f.note('0', lonlat(xb, yb + 0.13), size=7.5, color=INK)
    f.note('50 Miles', lonlat(xb + hlen, yb + 0.13), size=7.5, color=INK)
    f.note('Across the Page', lonlat(xb + hlen / 2, yb - 0.11), size=7, color=STONE)
    tn = np.array(scene['true_north'] + [0.0]); nsx, nsy = project(tn); L = 0.62 / math.hypot(nsx, nsy) * 0.5
    x0, y0 = xb + hlen + 0.65, yb - 0.12
    tip = np.array([x0 + nsx * L, y0 + nsy * L]); base = np.array([x0, y0]); head = tip - (tip - base) * 0.30
    east = np.array(project(np.array([tn[1], -tn[0], 0.0]))) * 0.055
    f.shapes('north-stem', 'line', [LineString([n(*base), n(*head)])], stroke=INK, weight=0.8)
    f.shapes('north-head', 'fill', [Polygon([n(*tip), n(*(head + east)), n(*(head - east))])], fill=INK)
    f.note('N', lonlat(tip[0] - 0.03, tip[1] + 0.11), style='sans-semibold', size=8, color=INK)

    f.label('sheet-names', 'text', 'point', key='key', style='sans-semibold', size=10, priority=1, positions=('E',), gap=0)
    f.label('sheet-notes', 'text', 'point', key='key', style='sans', size=7.5, color=STONE, priority=2, positions=('E',), gap=0, lead=1.3)
    f.label('towns', 'text', 'point', key='key', style='sans-semibold', size=8, priority=1, positions=('N',), gap=3)
