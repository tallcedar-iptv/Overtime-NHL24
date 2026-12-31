"""Draw overtime_roster/assets/app.ico from Alexander's original puck art in web/brand/puck.png, in
16/24/32/48/64/128/256 px frames (needs Pillow; the build environment has it). The puck is cropped close and
centred on a square canvas so it fills the width at 16 to 32 px; the artwork is never redrawn.

    python packaging/make_icon.py
"""
import io
import os

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MASTER = os.path.join(ROOT, 'overtime_roster', 'web', 'brand', 'puck.png')
OUT = os.path.join(ROOT, 'overtime_roster', 'assets', 'app.ico')
SIZES = (16, 24, 32, 48, 64, 128, 256)
BG, WHITE = (0x1f, 0x15, 0x48), (0xff, 0xff, 0xff)      # the splash ground and the wordmark


def _master():
    im = Image.open(MASTER).convert('RGBA')
    box = im.getchannel('A').getbbox() or (0, 0, im.width, im.height)
    puck = im.crop(box)
    pad = 2
    side = max(puck.size) + pad * 2
    canvas = Image.new('RGBA', (side, side), (0, 0, 0, 0))
    canvas.paste(puck, ((side - puck.width) // 2, (side - puck.height) // 2), puck)
    return canvas


def render(size):
    """The cropped master drawing at size x size, as the bytes of an RGBA PNG."""
    buf = io.BytesIO()
    _master().resize((size, size), Image.LANCZOS).save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    _master().save(OUT, format='ICO', sizes=[(s, s) for s in SIZES])
    print(OUT)


if __name__ == '__main__':
    main()
