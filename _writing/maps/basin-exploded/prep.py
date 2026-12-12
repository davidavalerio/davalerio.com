# Basin Exploded, step 2: read the USGS horizon grids, crop, trim, and write what Blender and the page need.
# uv run --project ../../print python prep.py <downloads_dir> <work_dir> [notex|tex] [mesh_intervals]
# Runs in the print engine's Python: the grids are read with rioxarray into one xarray Dataset.
# Exaggeration, spacing, slab thickness and the sheets' colours come from settings.json.
# Writes per sheet a mesh (.npz) and a texture (.png), and scene.json (positions, depths, trims, checks).
import sys, os, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from scipy import ndimage as ndi
import geopandas as gpd
import shapely
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection

DL, WORK = sys.argv[1], sys.argv[2]
VE, GAP = float(SETTINGS['ve']), float(SETTINGS['gap'])
NOTEX = len(sys.argv) > 3 and sys.argv[3] == 'notex'
N = int(sys.argv[4]) if len(sys.argv) > 4 else 1160   # mesh intervals across the crop (1160: about 0.17 mile each; the web copy uses 290)
H = SIDE_MI / N
THICK = float(SETTINGS['thick'])   # slab thickness in miles
TEX = 6000                    # texture pixels across the crop
TOWNS = {'Williston': (-103.618, 48.147), 'Watford City': (-103.283, 47.802), 'Dickinson': (-102.789, 46.879)}

SHEETS = [  # key, grid, rim colour, bowl colour, contour colour, contour interval (ft)
    ('ground',   'HRZ000_Topography',         '#E9E4D4', '#E9E4D4', None,      None),
    ('pierre',   'HRZ070_Pierre',             None, None, None, 250),
    ('bakken',   'HRZ357_Bakken_upper',       None, None, None, 500),
    ('redriver', 'HRZ445_RedRiver_uppermost', None, None, None, 500),
    ('basement', 'HRZ542_Basement',           None, None, None, 500),
]
SHEETS = [(k, n, *(tuple(SETTINGS['color.%s.%s' % (k, part)] for part in ('rim', 'bowl', 'contour')) if r is None else (r, b, c)), i)
          for k, n, r, b, c, i in SHEETS]   # the colours below the ground come from the settings
def rgb(h): return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0

fwd = transformer()
ds = horizons({**{k: n for k, n, *_ in SHEETS}, 'threeforks': 'HRZ368_ThreeForks',
               'rr_below': 'HRZ447_RedRiver_anhydrite'})   # rr_below: the horizon next below the Red River top
g = {k: ds[k].values for k in ds.data_vars}
valid = ds.ground.notnull().values
gx, gy = ds.x.values, ds.y.values
NROWS, NCOLS = ds.sizes['y'], ds.sizes['x']
_t = ds.rio.transform(); CELL, XLL, YTOP = _t.a, _t.c, _t.f   # cell size and the grid's west and north edges, US survey feet
assert _t.e == -CELL and _t.b == _t.d == 0, 'the grids are square and north up'

# --- Crop: a circle cut like a core, SIDE_MI across in the release's Albers: of the circles that lie wholly inside the
# model area (every horizon present), the one centred nearest the deepest point of the upper Bakken (McKenzie County).
# The model stops at the Canadian border, so the circle's north edge meets it.
bk = np.where(valid, g['bakken'], -np.inf); lowrc = np.unravel_index(np.argmax(bk), bk.shape)
low_lon, low_lat = transformer(True).transform(gx[lowrc[1]], gy[lowrc[0]])
allv = ds[['ground', 'pierre', 'bakken', 'redriver', 'basement', 'threeforks']].to_dataarray('horizon').notnull().all('horizon').values
room = ndi.distance_transform_edt(allv) * CELL / FT_PER_MI - 0.5 * CELL / FT_PER_MI   # miles from each cell centre to the model's edge
rr0, cc0 = np.mgrid[0:NROWS, 0:NCOLS]
off = np.hypot(gx[cc0] - gx[lowrc[1]], gy[rr0] - gy[lowrc[0]])
fits = room >= SIDE_MI / 2 + 0.5
assert fits.any(), 'no circle of that size fits inside the model area'
k_ = np.argmin(np.where(fits, off, np.inf)); cy, cx = gy[k_ // NCOLS], gx[k_ % NCOLS]

def to_scene(lon, lat):
    X, Y = fwd.transform(lon, lat)
    return (np.asarray(X) - cx) / FT_PER_MI, (np.asarray(Y) - cy) / FT_PER_MI
def to_rc(x, y):   # scene miles -> fractional row, col of the source grid
    col = (cx + np.asarray(x) * FT_PER_MI - XLL) / CELL - 0.5
    row = (YTOP - (cy + np.asarray(y) * FT_PER_MI)) / CELL - 0.5
    return row, col

def filled(a):     # nearest-neighbour fill outside the model area, so interpolation near its edge is clean
    idx = ndi.distance_transform_edt(~np.isfinite(a), return_distances=False, return_indices=True)
    return a[tuple(idx)]
def sdist(mask):   # signed distance to the mask edge in cells, positive inside, zero midway between cells
    return np.where(mask, ndi.distance_transform_edt(mask) - 0.5, -(ndi.distance_transform_edt(~mask) - 0.5))
def drop_islands(mask, min_cells):
    lab, n = ndi.label(mask)
    if n == 0: return mask
    sizes = ndi.sum(mask, lab, np.arange(1, n + 1))
    return np.isin(lab, 1 + np.flatnonzero(sizes >= min_cells))
def sample(a, x, y, order=1):
    r, c = to_rc(x, y)
    out = ndi.map_coordinates(a, [np.atleast_1d(r), np.atleast_1d(c)], order=order, mode='nearest')
    return out if np.ndim(r) else out[0]

# --- Fields that say where each sheet is drawn (positive inside), in source cells
CELL_MI = CELL / FT_PER_MI
f_model = ndi.gaussian_filter(sdist(valid), 1.0) - 0.5          # edge runs through the outermost cells with data
bk_thick = (ds.threeforks - ds.bakken).values
bk_present = drop_islands(valid & (bk_thick > 5.0), 40)
pi_cover = (ds.pierre - ds.ground).values
pi_present = valid & (pi_cover > 0.0)
rr_thick = (ds.rr_below - ds.redriver).values
rr_present = valid & (rr_thick > 5.0)
trim = {'bakken': ndi.gaussian_filter(sdist(bk_present), 1.5) - 0.5,   # smoothed, and half a cell inside the 5 ft line
        'pierre': ndi.gaussian_filter(sdist(pi_present), 0.6)}

# crop statistics on source cells
rr_, cc_ = np.mgrid[0:NROWS, 0:NCOLS]
sxc = (gx[cc_] - cx) / FT_PER_MI; syc = (gy[rr_] - cy) / FT_PER_MI
incircle = np.hypot(sxc, syc) <= SIDE_MI / 2
incrop = valid & incircle
stats = {'crop_cells_with_data': int(incrop.sum()),
         'crop_cells_total': int(incircle.sum()),
         'bakken_absent_cells': int((incrop & ~(bk_thick > 5.0)).sum()),
         'pierre_at_ground_cells': int((incrop & ~pi_present).sum()),
         'redriver_thin_cells': int((incrop & ~rr_present).sum())}
stats['redriver_missing_pct'] = 100.0 * stats['redriver_thin_cells'] / stats['crop_cells_with_data']
stats['bakken_present_pct'] = 100.0 * (1 - stats['bakken_absent_cells'] / stats['crop_cells_with_data'])
if stats['redriver_missing_pct'] >= 5.0:
    trim['redriver'] = ndi.gaussian_filter(sdist(rr_present), 1.5) - 0.5
stats['redriver_trimmed'] = 'redriver' in trim

# --- Mesh grid
u = -SIDE_MI / 2 + np.arange(N + 1) * H
X0, Y0 = np.meshgrid(u, u)                # [j (north), i (east)]
levels = {k: -i * GAP for i, (k, *_ ) in enumerate(SHEETS)}
scene = {'page_mi_per_in': PAGE_MI_PER_IN, 've': VE, 'gap': GAP, 'thick': THICK, 'side': SIDE_MI, 'stats': stats, 'sheets': [], 'towns': {},
         'crop_centre_lonlat': [float(v) for v in transformer(True).transform(cx, cy)],
         'low_lonlat': [float(low_lon), float(low_lat)]}
lon0, lat0 = scene['crop_centre_lonlat']
n0 = np.array(to_scene(lon0, lat0)); n1 = np.array(to_scene(lon0, lat0 + 0.2)); tn = (n1 - n0) / np.linalg.norm(n1 - n0)
scene['true_north'] = [float(tn[0]), float(tn[1])]

wx, wy = [float(v) for v in to_scene(*TOWNS['Watford City'])]
zbuf_px = 0.5
allpts = []

for key, name, c_rim, c_bowl, c_line, interval in SHEETS:
    depth_raw = filled(g[key])
    depth_f = ndi.gaussian_filter(depth_raw, 0.7) if key != 'ground' else depth_raw   # soften the stair-steps of faults on the 0.76-mile grid
    def F(x, y):
        f = np.minimum(sample(f_model, x, y), (SIDE_MI / 2 - np.hypot(x, y)) / CELL_MI)   # the core's round edge
        if key in trim: f = np.minimum(f, sample(trim[key], x, y))
        return f
    Fv = F(X0, Y0)
    ok = Fv >= 0
    Q = ok[:-1, :-1] & ok[1:, :-1] & ok[:-1, 1:] & ok[1:, 1:]
    Q = drop_islands(Q, 400)
    cnt = np.zeros((N + 1, N + 1), int)
    for dj in (0, 1):
        for di in (0, 1):
            cnt[dj:N + dj, di:N + di] += Q
    used = cnt > 0
    X, Y = X0.copy(), Y0.copy()
    # snap the stair-stepped rim onto the smooth zero line of the field
    bj, bi = np.nonzero(used & (cnt < 4))
    onx = (bi == 0) | (bi == N); ony = (bj == 0) | (bj == N)
    px, py = X[bj, bi], Y[bj, bi]
    for _ in range(3):
        f = F(px, py); e = H / 2
        gxn = (F(px + e, py) - F(px - e, py)) / (2 * e); gyn = (F(px, py + e) - F(px, py - e)) / (2 * e)
        g2 = np.maximum(gxn ** 2 + gyn ** 2, 1e-6)
        dx, dy = -f * gxn / g2, -f * gyn / g2
        dx[onx] = 0; dy[ony] = 0
        m = np.hypot(dx, dy); s = np.minimum(1.0, 0.9 * H / np.maximum(m, 1e-9))
        px = np.clip(px + dx * s, -SIDE_MI / 2, SIDE_MI / 2); py = np.clip(py + dy * s, -SIDE_MI / 2, SIDE_MI / 2)
    X[bj, bi], Y[bj, bi] = px, py
    D = sample(depth_f, X, Y, order=3)                      # depth, ft relative to sea level, positive down
    dmin, dmax, dref = float(D[used].min()), float(D[used].max()), float(D[used].mean())
    zfun = lambda d: levels[key] + (dref - d) / FT_PER_MI * VE
    Z = zfun(D)
    # vertices: top, then bottom, then wall copies
    vid = -np.ones((N + 1, N + 1), np.int64); nv = int(used.sum()); vid[used] = np.arange(nv)
    top = np.column_stack([X[used], Y[used], Z[used]])
    qj, qi = np.nonzero(Q)
    a, b, c, d = vid[qj, qi], vid[qj, qi + 1], vid[qj + 1, qi + 1], vid[qj + 1, qi]
    quads_top = np.column_stack([a, b, c, d])
    quads_bot = np.column_stack([a, d, c, b]) + nv
    Qp = np.pad(Q, 1)
    walls = []
    for (dj, di), (e0, e1) in {(-1, 0): (a, b), (0, 1): (b, c), (1, 0): (c, d), (0, -1): (d, a)}.items():
        edge = ~Qp[qj + 1 + dj, qi + 1 + di]
        walls.append(np.column_stack([e0[edge], e1[edge]]))
    walls = np.vstack(walls)
    ne = len(walls)
    wv = np.vstack([top[walls[:, 0]], top[walls[:, 1]], top[walls[:, 1]] - [0, 0, THICK], top[walls[:, 0]] - [0, 0, THICK]])
    base = 2 * nv
    quads_wall = np.column_stack([base + np.arange(ne), base + ne + np.arange(ne), base + 2 * ne + np.arange(ne), base + 3 * ne + np.arange(ne)])
    verts = np.vstack([top, top - [0, 0, THICK], wv]).astype(np.float32)
    quads = np.vstack([quads_top, quads_bot, quads_wall]).astype(np.int32)
    mat = np.concatenate([np.zeros(len(quads_top), np.int32), np.ones(len(quads_bot) + ne, np.int32)])
    uv = ((verts[:, :2] + SIDE_MI / 2) / SIDE_MI).astype(np.float32)
    np.savez(os.path.join(WORK, key + '.npz'), verts=verts, quads=quads, mat=mat, uv=uv, ntop=nv, Q=Q)
    allpts.append((key, top, walls))

    # Watford City, deepest point, label anchor
    wd = float(sample(depth_raw, wx, wy, order=1))            # label depths come from the grid as released
    wpresent = bool(F(wx, wy) >= 0)
    k = np.argmax(np.where(used, D, -np.inf)); dj_, di_ = np.unravel_index(k, D.shape)
    info = {'key': key, 'grid': name, 'level': levels[key], 'dmin': dmin, 'dmax': dmax, 'dref': dref,
            'area_pct_of_crop_data': 100.0 * float(Q.sum()) * H * H / (stats['crop_cells_with_data'] * (CELL / FT_PER_MI) ** 2),
            'watford_depth_sl': wd, 'watford_present': wpresent, 'watford_xyz': [wx, wy, float(zfun(float(sample(depth_f, wx, wy, order=3))))],
            'deep_xyz': [float(X[dj_, di_]), float(Y[dj_, di_]), float(Z[dj_, di_])], 'deep_depth_sl': float(D[dj_, di_]),
            'wall_colour': [float(v) for v in (rgb(c_rim) + rgb(c_bowl)) / 2 * 0.72], 'verts': int(len(verts)), 'quads': int(len(quads))}
    scene['sheets'].append(info)

    if not NOTEX and interval:
        # colour ramp from rim to bowl, with structure contours drawn at a constant width from the depth and its gradient
        ut = -SIDE_MI / 2 + (np.arange(TEX) + 0.5) * SIDE_MI / TEX
        XT, YT = np.meshgrid(ut, ut[::-1])
        Dg = sample(depth_f, XT, YT, order=3)
        t = np.clip((Dg - dmin) / max(dmax - dmin, 1), 0, 1)[..., None]
        img = rgb(c_rim) * (1 - t) + rgb(c_bowl) * t
        gy_, gx_ = np.gradient(Dg); slope = np.maximum(np.hypot(gx_, gy_), 1e-3)          # ft per texture pixel
        dist = np.abs(Dg - np.round(Dg / interval) * interval) / slope                      # pixels to the nearest contour
        wpx = 0.5 / 72 * PAGE_MI_PER_IN * TEX / SIDE_MI                                     # 0.5 pt on the sheet at page scale
        crowd = np.clip((interval / slope / wpx - 1.5) / 1.5, 0, 1)                         # fade where a fault scarp stacks the lines
        alpha = (np.clip(wpx / 2 + 0.5 - dist, 0, 1) * crowd)[..., None]
        img = img * (1 - alpha) + rgb(c_line) * alpha
        from PIL import Image
        field = np.zeros((TEX, TEX, 3), np.uint8); field[..., 0] = (t[..., 0] * 255 + 0.5).astype(np.uint8); field[..., 1] = (alpha[..., 0] * 255 + 0.5).astype(np.uint8)
        Image.fromarray(field).save(os.path.join(WORK, key + '_field.png'))   # red: rim to bowl, green: contour line
        Image.fromarray((img * 255 + 0.5).astype(np.uint8)).save(os.path.join(WORK, key + '.png'))
        info['contour_levels'] = [float(np.ceil(dmin / interval) * interval), float(np.floor(dmax / interval) * interval)]
    elif not NOTEX:
        fig = plt.figure(figsize=(TEX / 300, TEX / 300), dpi=300); ax = fig.add_axes([0, 0, 1, 1]); ax.axis('off')
        ax.set_xlim(-SIDE_MI / 2, SIDE_MI / 2); ax.set_ylim(-SIDE_MI / 2, SIDE_MI / 2)
        ax.add_patch(plt.Rectangle((-SIDE_MI, -SIDE_MI), 2 * SIDE_MI, 2 * SIDE_MI, color=c_rim))
        pt = lambda page_pt: page_pt * PAGE_MI_PER_IN / SIDE_MI * (TEX / 300)      # page points -> texture points
        if True:
            def feats(fn):   # each feature's attributes and its lines (a polygon's rings), in scene miles
                gdf = gpd.read_file(os.path.join(DL, fn), engine='pyogrio').rename(columns=str.lower)
                gdf = gdf[gdf.geometry.notna()]
                for props, gm in zip(gdf.drop(columns='geometry').to_dict('records'), gdf.geometry):
                    parts = shapely.get_rings(shapely.get_parts(gm)) if 'Polygon' in gm.geom_type else shapely.get_parts(gm)
                    yield props, [np.column_stack(to_scene(*shapely.get_coordinates(r).T)) for r in parts]
            cnty = list(feats('counties.geojson'))
            ax.add_collection(LineCollection([r for _, rs in cnty for r in rs], colors='#B8BCBF', linewidths=pt(0.4), zorder=1))
            ax.add_collection(PolyCollection([r for _, rs in feats('lake.geojson') for r in rs], facecolors='#5C7D94', edgecolors='#5C7D94', linewidths=pt(0.3), zorder=2))
            ax.add_collection(LineCollection([r for _, rs in feats('rivers.geojson') for r in rs], colors='#5C7D94', linewidths=pt(0.9), capstyle='round', zorder=3))
            ax.add_collection(LineCollection([r for _, rs in feats('states.geojson') for r in rs], colors='#6B7075', linewidths=pt(0.8), zorder=4))
            ax.add_collection(LineCollection([r for p_, rs in cnty for r in rs if p_.get('name') == 'McKenzie County' or (p_.get('name') == 'McKenzie' and str(p_.get('state')) == '38')], colors='#22282B', linewidths=pt(1.0), zorder=5))
        fig.savefig(os.path.join(WORK, key + '.png'), dpi=300); plt.close(fig)
    if key == 'ground':
        for tname, (lo, la) in TOWNS.items():
            tx, ty = [float(v) for v in to_scene(lo, la)]
            scene['towns'][tname] = [tx, ty, float(zfun(float(sample(depth_f, tx, ty))))]
    print(key, 'verts', len(verts), 'depth %.0f..%.0f' % (dmin, dmax), 'watford %.1f' % wd, flush=True)

# --- Visibility: a z-buffer of every sheet's top in screen space
P = np.vstack([t for _, t, _ in allpts]); sx, sy = project(P); dep = P @ CAM_D
x0, y0 = sx.min() - 1, sy.min() - 1; nxp = int((sx.max() - x0) / zbuf_px) + 3; nyp = int((sy.max() - y0) / zbuf_px) + 3
zb = np.full(nxp * nyp, np.inf)
np.minimum.at(zb, ((sy - y0) / zbuf_px).astype(int) * nxp + ((sx - x0) / zbuf_px).astype(int), dep)
zb = zb.reshape(nyp, nxp)
def visible(p, tol=2.0):
    a, b = project(p); i, j = int((a - x0) / zbuf_px), int((b - y0) / zbuf_px)
    return bool(np.dot(p, CAM_D) <= zb[j - 1:j + 2, i - 1:i + 2].max() + tol) and bool(np.dot(p, CAM_D) <= zb[j, i] + tol)
ground_w = scene['sheets'][0]['watford_depth_sl']
for info, (key, top, walls) in zip(scene['sheets'], allpts):
    info['deep_visible'] = visible(np.array(info['deep_xyz']))
    info['watford_visible'] = visible(np.array(info['watford_xyz']))
    info['watford_below_ground_ft'] = info['watford_depth_sl'] - ground_w
    info['watford_screen'] = [float(v) for v in project(info['watford_xyz'])]
    rim = top[np.unique(walls)]; rsx, rsy = project(rim)
    order = np.argsort(-rsx)
    for o in order[:20000:20]:
        if visible(rim[o]):
            info['anchor_screen'] = [float(rsx[o]), float(rsy[o])]; break
    tsx, tsy = project(top); bsx, bsy = project(top - [0, 0, THICK])
    if key == 'bakken':   # where the plumb line crosses in front of the dark sheet, so it can be drawn light there
        wsx, wsy = info['watford_screen']; near = np.abs(tsx - wsx) < 0.3
        scene['plumb_light_z'] = [info['watford_xyz'][2], info['watford_xyz'][2] + float(tsy[near].max() - wsy) / float(np.cos(EL))]
    info['screen_bbox'] = [float(min(tsx.min(), bsx.min())), float(min(tsy.min(), bsy.min())), float(max(tsx.max(), bsx.max())), float(max(tsy.max(), bsy.max()))]
bb = np.array([s['screen_bbox'] for s in scene['sheets']])
scene['screen_bbox'] = [float(bb[:, 0].min()), float(bb[:, 1].min()), float(bb[:, 2].max()), float(bb[:, 3].max())]
scene['towns_screen'] = {k: [float(v) for v in project(p)] for k, p in scene['towns'].items()}
scene['camera'] = SETTINGS['camera']     # the camera this render was made with, which the page's lettering follows
json.dump(scene, open(os.path.join(WORK, 'scene.json'), 'w'), indent=1)
print(json.dumps(stats, indent=1))
for s in scene['sheets']:
    print(s['key'], 'area %.1f%%' % s['area_pct_of_crop_data'], 'watford below ground %.1f ft' % s['watford_below_ground_ft'], 'present', s['watford_present'],
          'deep visible', s['deep_visible'], 'watford visible', s['watford_visible'], 'anchor', s.get('anchor_screen'))
print('screen bbox (mi)', scene['screen_bbox'], 'true north', scene['true_north'], 'centre', scene['crop_centre_lonlat'])
