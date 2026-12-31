"""Draw the start-up splash (Pillow, through make_icon): Alexander's original puck and "OVERTIME" in Archivo,
centred as one group on the app's deep purple. PyInstaller's bootloader shows it while the onefile exe unpacks;
the app closes it once its window shows. The puck and word are never redrawn.

    python packaging/make_splash.py <out.png>
"""
import io
import os
import sys

from PIL import Image, ImageDraw, ImageFont

import make_icon

W, H = 440, 160
LOGO = 80
GAP = 16
WORD = 'OVERTIME'
FONT = os.path.join(make_icon.ROOT, 'overtime_roster', 'web', 'fonts', 'archivo-latin-wdth-normal.woff2')


def main(out):
    img = Image.new('RGB', (W, H), make_icon.BG)
    logo = Image.open(io.BytesIO(make_icon.render(LOGO))).convert('RGBA')
    font = ImageFont.truetype(FONT, 42)
    try:
        font.set_variation_by_axes([900, 125])     # weight 900, width 125%; the font's axes are weight, width
    except (OSError, AttributeError):
        pass
    box = font.getbbox(WORD)
    word_w, word_h = box[2] - box[0], box[3] - box[1]
    left = (W - (LOGO + GAP + word_w)) // 2
    top = (H - LOGO) // 2
    img.paste(logo, (left, top), logo)
    draw = ImageDraw.Draw(img)
    draw.text((left + LOGO + GAP - box[0], (H - word_h) // 2 - box[1]), WORD, font=font, fill=make_icon.WHITE)
    img.save(out, 'PNG', optimize=True)
    print(out)


if __name__ == '__main__':
    main(sys.argv[1])
