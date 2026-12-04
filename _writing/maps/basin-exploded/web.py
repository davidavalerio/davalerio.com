# Basin Exploded, step 5: the web copy for the turnable model on davalerio.com (/maps/basin-exploded/).
# <QGIS app>/Contents/MacOS/python web.py <work_dir> <web_work_dir> <out_dir>
# Takes the print's sheet colours from <work_dir> and the sheets prep.py wrote at web resolution into <web_work_dir>
# (prep.py <downloads> <web_work_dir> notex 290), and writes to <out_dir> model.json and, per sheet,
# a .jpg of its colours and a .bin: its quad mask (N x N bytes, row 0 south, padded to a multiple of 4), then its top
# vertices as float32 x, y, z in miles (z without the sheet's level), numbered as prep.py numbers them. The page
# rebuilds the faces and the cut edge from the mask and lifts each sheet to its level. Sheets below the ground also get a
# -field.png (red: rim to bowl, green: contour line) that the workbench colours live; the site leaves those out.
import sys, os, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from PIL import Image
Image.MAX_IMAGE_PIXELS = None

WORK, WEB, OUT = sys.argv[1:4]
TEX = 2048
os.makedirs(OUT, exist_ok=True)
scene = json.load(open(os.path.join(WEB, 'scene.json')))
VE = scene['ve']
dref_ground = scene['sheets'][0]['dref']
hexc = lambda c: '#%02X%02X%02X' % tuple(round(v * 255) for v in c)

model = {'side': scene['side'], 've': VE, 'thick': scene['thick'], 'sheets': [],
         'settings': SETTINGS,   # shape, light, colours and camera as built; the page lights and frames the sheets from these
         'towns': {t: [round(v, 3) for v in p] for t, p in scene['towns'].items()},
         'watford': [round(v, 3) for v in scene['sheets'][0]['watford_xyz'][:2]]}
for s in scene['sheets']:
    k = s['key']
    d = np.load(os.path.join(WEB, k + '.npz'))
    Q, ntop = d['Q'].astype(np.uint8), int(d['ntop'])
    top = d['verts'][:ntop].astype(np.float32).copy(); top[:, 2] -= s['level']
    mask = Q.tobytes(); mask += b'\0' * (-len(mask) % 4)
    open(os.path.join(OUT, k + '.bin'), 'wb').write(mask + top.tobytes())
    Image.open(os.path.join(WORK, k + '.png')).convert('RGB').resize((TEX, TEX), Image.LANCZOS) \
        .save(os.path.join(OUT, k + '.jpg'), quality=88, optimize=True)
    if os.path.exists(os.path.join(WORK, k + '_field.png')):   # for the workbench only: recolouring without a rebuild
        Image.open(os.path.join(WORK, k + '_field.png')).convert('RGB').resize((TEX, TEX), Image.LANCZOS).save(os.path.join(OUT, k + '-field.png'))
    name, sub = NAMES[k]
    model['sheets'].append({'key': k, 'name': name, 'lines': (sub.replace(',\n', '\n').split('\n') if sub else []) + [depth_line(s)[1]],
                            'n': int(Q.shape[0]), 'verts': ntop, 'exploded': s['level'],
                            'true': round(-(s['dref'] - dref_ground) / FT_PER_MI * VE, 4) + 0.0,
                            'wall': hexc(s['wall_colour']), 'watford_z': round(s['watford_xyz'][2] - s['level'], 4)})
    print(k, 'verts', ntop, 'mask', Q.shape, model['sheets'][-1]['lines'])
# the town pins stand on the ground sheet, whose level is 0
json.dump(model, open(os.path.join(OUT, 'model.json'), 'w'), indent=1, ensure_ascii=False)
