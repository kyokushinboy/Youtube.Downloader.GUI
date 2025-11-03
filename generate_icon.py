"""Generate a simple app icon (PNG + ICO) into assets/ using Pillow.

Run this script from the project root: python scripts/generate_icon.py
If Pillow is not installed, the script will print an instruction.
"""
import os
try:
    from PIL import Image, ImageDraw
except Exception as e:
    print("Pillow not installed. Install it with: pip install Pillow")
    raise SystemExit(2)

HERE = os.path.dirname(os.path.dirname(__file__))
ASSETS = os.path.join(HERE, 'assets')
os.makedirs(ASSETS, exist_ok=True)

# Base design parameters
BASE_SIZE = 256
BG = (0xFF, 0x00, 0x00, 255)  # YouTube-like red
FG = (255, 255, 255, 255)

def _draw_icon(size: int) -> Image.Image:
    img = Image.new('RGBA', (size, size), BG)
    draw = ImageDraw.Draw(img)
    margin = int(size * 0.09)
    radius = int(size * 0.125)
    try:
        draw.rounded_rectangle([margin, margin, size - margin, size - margin], radius=radius, fill=BG)
    except Exception:
        draw.rectangle([margin, margin, size - margin, size - margin], fill=BG)

    # draw a white download arrow scaled to size
    stem_w = max(2, size // 12)
    stem_h = max(8, size // 3)
    stem_x = size // 2 - stem_w // 2
    stem_y = size // 3 - stem_h // 6
    draw.rectangle([stem_x, stem_y, stem_x + stem_w, stem_y + stem_h], fill=FG)

    tri_h = max(6, size // 7)
    tri = [(size // 2 - tri_h, stem_y + stem_h), (size // 2 + tri_h, stem_y + stem_h), (size // 2, stem_y + stem_h + tri_h)]
    draw.polygon(tri, fill=FG)

    base_y = stem_y + stem_h + tri_h + max(4, size // 64)
    draw.rectangle([size // 4, base_y, 3 * size // 4, base_y + max(4, size // 64)], fill=FG)
    return img


png_path = os.path.join(ASSETS, 'icon.png')
ico_path = os.path.join(ASSETS, 'icon.ico')

# sizes to include in ICO and to export as PNGs
SIZES = [16, 32, 48, 64, 128, 256]

png_files = []
for s in SIZES:
    img = _draw_icon(s)
    p = os.path.join(ASSETS, f'icon_{s}.png')
    img.save(p, format='PNG')
    png_files.append(p)

# Save a primary PNG (largest) for app use
_draw_icon(BASE_SIZE).save(png_path, format='PNG')

# Save ICO containing multiple sizes
ico_img = _draw_icon(BASE_SIZE)
try:
    ico_img.save(ico_path, format='ICO', sizes=[(s, s) for s in SIZES])
except Exception:
    # fallback: save single-size icon
    ico_img.save(ico_path, format='ICO', sizes=[(BASE_SIZE, BASE_SIZE)])

print('Wrote:')
for p in png_files:
    print('  ' + p)
print('  ' + png_path)
print('  ' + ico_path)
