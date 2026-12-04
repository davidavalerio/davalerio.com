# Basin Exploded, step 4: set the render where the page is built from. Writes Render/ in the output folder: the
# render on white (final.png), where it sits and where each sheet, town and mark falls in it (final.json,
# scene.json), and the citation of what it shows (final.png.citation.txt), which the page's credits print.
# <QGIS app>/Contents/MacOS/python finish.py <work_dir> <render.png> <output_dir>
import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CITE_SURFACES, CITE_LINES
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
WORK, RENDER, OUT = sys.argv[1:4]
dest = os.path.join(OUT, 'Render'); os.makedirs(dest, exist_ok=True)
im = Image.open(RENDER).convert('RGBA'); bg = Image.new('RGBA', im.size, 'white'); bg.alpha_composite(im)
bg.convert('RGB').save(os.path.join(dest, 'final.png'))
shutil.copyfile(os.path.splitext(RENDER)[0] + '.json', os.path.join(dest, 'final.json'))
shutil.copyfile(os.path.join(WORK, 'scene.json'), os.path.join(dest, 'scene.json'))
open(os.path.join(dest, 'final.png.citation.txt'), 'w').write(CITE_SURFACES + '\n\n' + CITE_LINES + '\n')
print('render set in', dest, im.size)
