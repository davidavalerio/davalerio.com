# The brief's bowl test: the render on white, in grayscale, small. python gray.py <render.png> <out.png> [width]
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert('RGBA'); bg = Image.new('RGBA', im.size, 'white'); bg.alpha_composite(im)
w = int(sys.argv[3]) if len(sys.argv) > 3 else 500
bg.convert('L').resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS).save(sys.argv[2])
