# /// script
# dependencies = ["pillow", "pillow-heif"]
# ///
"""Make one oriented, web-sized still without the original's metadata."""
import io
import sys
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
with Image.open(io.BytesIO(sys.stdin.buffer.read()), formats=['JPEG', 'PNG', 'WEBP', 'HEIF', 'AVIF']) as source:
    if source.width * source.height > 64_000_000:
        raise ValueError('Picture too large')
    source.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
    picture = ImageOps.exif_transpose(source).convert('RGBA' if source.has_transparency_data else 'RGB')
    picture.info.clear()
    picture.save(sys.stdout.buffer, 'WEBP', quality=88)
