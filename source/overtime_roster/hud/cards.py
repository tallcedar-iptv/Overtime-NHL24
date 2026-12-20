"""What the overlay's panels are drawn with: the colours, the fonts and text that fits. Sizes are in 1080p design pixels,
scaled by `s`. Drawing goes through a `native.Gfx`."""
from .native import hexcolor

ORANGE = hexcolor('#ff8a1f')
PANEL = hexcolor('#101015', 236)
WHITE = hexcolor('#ffffff')
DIM = hexcolor('#a8a8b3')
GREEN = hexcolor('#2fb457')
AMBER = hexcolor('#f2b233')
RED = hexcolor('#d24545')
TONE = {'good': GREEN, 'caution': AMBER, 'bad': RED}
HEAD = 'Bahnschrift'
BODY = 'Segoe UI Semibold'


def fit(gfx, text, font, width):
    """`text` cut with an ellipsis so it is at most `width` pixels wide."""
    if gfx.measure(text, font)[0] <= width:
        return text
    while len(text) > 1 and gfx.measure(text + '…', font)[0] > width:
        text = text[:-1]
    return text + '…'
