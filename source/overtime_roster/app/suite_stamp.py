"""The "stamp" of a jersey: where the game puts the logos, the name and the numbers on the jersey's sheet. Reading only,
stdlib only.

Ported from KitStamp.cs (with the parts of Kits.cs that load the logos and lay out the lettering) of Sonku's Hockey Modding
Suite, https://github.com/sonkumodz/hockeymoddingsuite, used with their permission.

What is known (from that code):
- A kit's `stamp_jersey_...` file holds an XML list of hotspots. `tx`/`ty` is the middle as a fraction of the sheet with `ty`
  counted from the bottom (the picture's rows count from the top), `sx`/`sy` the size as a fraction, `r` the turn in degrees.
- Something is drawn turned by r + 180 (counter-clockwise on the sheet). The chest number and the captain's letter get another
  180: their spots say r=0 like the back's, but the chest lies the other way up on the sheet. Pant logos get another 180 too.
  Turning never mirrors.
- A brand hotspot draws one layer of the kit's branding array: its name when that is a number (`branding2`), else its place
  among the brand hotspots.
- Letters and numbers, names included, all come from the one `font_..._color` picture, at fixed cells that are the same in
  every kit. The cells are given for a 2048 sheet and scaled to the picture's real side. There is no separate letters file.
- `..._color` of a kit is, according to Sonku, `..._base_color` with the switched-on logos painted in. Composed that way on
  the untouched game (Florida, Vegas and Toronto adidas home) every logo lands where `..._color` has it; a few small marks
  (the NHL shield, the maker's marks) are drawn differently in `..._color` itself.
- One thing is not as the Suite does it: a logo picture at least twice as large as its place is halved before it is drawn,
  because small marks come out closer to `..._color` that way. Give pictures of about one and a half times the place's size
  (and at least 128): larger ones only cost time.

What is not proven:
- Nothing here has been checked in the running game.
- `fcurve` (arch) and `fshear` (slant) are read but not drawn, as the Suite does not draw them either: an arched name comes out
  straight.
- The captain's cells and letters outside A to Z have no check against the game's own drawing.
- Older kits have a `hotspots_...` file instead of a stamp; it is not read here (it has no turns).
"""
import math
import re
import unicodedata
from dataclasses import dataclass

from . import suite_gen4b
from .suite_common import SuiteError

MAX_DATA = 4 * 1024 * 1024        # real stamp files are a few KB
MAX_SPOTS = 256
MAX_SIDE = 4096
MSG_PICTURE = 'This picture is not the size it says it is.'
MSG_STAMP = "The game's list of logo places for this jersey could not be read."

_HOTSPOT = re.compile(r'<hotspot\s([^<>]*)/>')
_ATTRIBUTE = re.compile(r'(?<!\w)(\w{1,32})="([^"]{0,200})"')
_BLOCK_TAG = re.compile(r'<(\w{1,64})>\s{0,4096}<hotspot\s')
_GARMENT = re.compile(r'\w{1,32}')


@dataclass(frozen=True)
class Hotspot:
    id: int
    type: str                     # 'brand' or 'font' (others are kept as they are written)
    name: str
    enabled: bool
    r: float                      # turn in degrees
    sx: float                     # size, a fraction of the sheet
    sy: float
    tx: float                     # middle, a fraction of the sheet, ty from the bottom
    ty: float
    fsx: float = 1.0              # lettering: size, shift, arch and slant inside the box
    fsy: float = 1.0
    ftx: float = 0.0
    fty: float = 0.0
    fcurve: float = 0.0
    fshear: float = 0.0


# --- the stamp file ----------------------------------------------------------------------------------------------------
def _number(text):
    try:
        value = float(text)
    except (ValueError, OverflowError):
        return 0.0
    return value if abs(value) <= 1e6 else 0.0          # also throws out NaN and infinity


def _between(text, tag):
    """What lies between the first <tag> and the next </tag>, or None."""
    start = text.find(f'<{tag}>')
    if start < 0:
        return None
    start += len(tag) + 2
    end = text.find(f'</{tag}>', start)
    return None if end < 0 else text[start:end]


def parse(data, garment='jersey'):
    """The hotspots of one garment ('jersey', 'pant') in a stamp file's bytes; an empty list when it has none. A stamp with
    one block only (the pants call theirs <jersey>) gives that one for any garment."""
    if not isinstance(data, (bytes, bytearray, memoryview)) or len(data) > MAX_DATA:
        return []
    if not _GARMENT.fullmatch(str(garment)):
        return []
    text = bytes(data).decode('latin-1')
    block = _between(text, garment)
    if block is None:
        tags = {m.group(1) for m in _BLOCK_TAG.finditer(text)}
        block = _between(text, tags.pop()) if len(tags) == 1 else None
    if block is None:
        return []
    spots = []
    for one in _HOTSPOT.finditer(block):
        a = {}
        for key, value in _ATTRIBUTE.findall(one.group(1)):
            a.setdefault(key, value)
        d = {key: _number(a.get(key, 0)) for key in ('id', 'enable', 'r', 'sx', 'sy', 'tx', 'ty', 'ftx', 'fty', 'fcurve', 'fshear')}
        spots.append(Hotspot(int(d['id']), a.get('type', ''), a.get('name', ''), d['enable'] != 0, d['r'], d['sx'], d['sy'],
                             d['tx'], d['ty'], _number(a.get('fsx', 1)), _number(a.get('fsy', 1)), d['ftx'], d['fty'],
                             d['fcurve'], d['fshear']))
        if len(spots) >= MAX_SPOTS:
            break
    return spots


def brands(spots):
    """[(hotspot, branding layer)] of the brand hotspots, switched off ones too."""
    out = []
    for place, spot in enumerate(s for s in spots if s.type == 'brand'):
        number = spot.name[8:] if spot.name.startswith('branding') else spot.name
        out.append((spot, int(number) if re.fullmatch(r'\s{0,8}[+-]?[0-9]{1,6}\s{0,8}', number) else place))
    return out


def stamp_name(index, slot):
    """The stamp asset of a sheet, e.g. .../home/jersey_adidas_florida_home_color (or _base_color) ->
    .../home/stamp_jersey_adidas_florida_home. None when the kit has none."""
    folder, _, leaf = str(slot or '').rpartition('/')
    garment, _, rest = leaf.partition('_')
    for end in ('_base_color', '_color'):
        if rest.endswith(end):
            name = f'{folder}/stamp_{garment}_{rest[:-len(end)]}'
            return name if name in ((index or {}).get('ebx') or {}) else None
    return None


def read_spots(index, slot, *, oodle=None):
    """The hotspots of a sheet's kit, read from the game now; None when the kit has no stamp. SuiteError when it cannot be
    read."""
    name = stamp_name(index, slot)
    if name is None:
        return None
    try:
        loc = index['ebx'][name]['loc']
        if int(loc['size']) > MAX_DATA:
            raise SuiteError(MSG_STAMP, 'stamp')
        data = bytes(suite_gen4b.ChunkBlocks.decode_or_raw(suite_gen4b.read_location(index, loc), oodle))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise SuiteError(MSG_STAMP, 'stamp') from exc
    return parse(data, str(slot).rpartition('/')[2].partition('_')[0])


# --- the lettering's cells in the font picture ----------------------------------------------------------------------------
def _letters():
    cells = {}
    for y, row in ((0, 'ABCDEFGHI JKL\'M.NO'), (192, 'PQRSTUV_W_XYZ_-')):
        x = 0
        for place, char in enumerate(row):
            narrow = char in "I '.-" if y == 0 else char in '_-'
            width = 64 if narrow else 128
            if char != '_':
                cells[char] = (x, y, width, 192)
            x += width
    return cells


LETTERS = _letters()                                                        # all cells: (x, y, w, h) on a 2048 sheet
BACK_DIGITS = {str(d): (d % 5 * 320, 448 if d < 5 else 960, 320, 512) for d in range(10)}
SMALL_DIGITS = {str(d): (d * 192, 1472, 192, 320) for d in range(10)}       # arms and chest
CAPTAIN = {'C': (1664, 320, 384, 448), 'A': (1664, 768, 384, 448)}
_CELLS = {'name': LETTERS, 'number_back': BACK_DIGITS, 'number_front': SMALL_DIGITS, 'number_arm_left': SMALL_DIGITS,
          'number_arm_right': SMALL_DIGITS, 'captain': CAPTAIN}


def glyphs(spot_name, text, side=1024):
    """[(x, y, w, h)] in a font picture `side` wide of what a font hotspot draws for this text. Characters the font does not
    have are left out (accents are taken off first: É draws E)."""
    cells = _CELLS.get(spot_name)
    if cells is None or not text:
        return []
    plain = ''.join(c for c in unicodedata.normalize('NFKD', str(text)) if not unicodedata.combining(c))
    plain = plain.replace('’', "'").upper()
    if spot_name == 'captain':
        plain = plain[:1]
    k = side / 2048
    return [tuple(v * k for v in cells[c]) for c in plain[:64] if c in cells]


# --- drawing -----------------------------------------------------------------------------------------------------------
def _sample(pic, w, h, fx, fy):
    """Bilinear (r, g, b, a), a from 0 to 255; colours are weighted by alpha so clear pixels do not bleed."""
    x0, y0 = math.floor(fx), math.floor(fy)
    tx, ty = fx - x0, fy - y0
    xa = 0 if x0 < 0 else w - 1 if x0 >= w else x0
    xb = 0 if x0 < -1 else w - 1 if x0 >= w - 1 else x0 + 1
    ya = (0 if y0 < 0 else h - 1 if y0 >= h else y0) * w
    yb = (0 if y0 < -1 else h - 1 if y0 >= h - 1 else y0 + 1) * w
    o0, o1, o2, o3 = (ya + xa) * 4, (ya + xb) * 4, (yb + xa) * 4, (yb + xb) * 4
    a0, a1, a2, a3 = pic[o0 + 3], pic[o1 + 3], pic[o2 + 3], pic[o3 + 3]
    if not (a0 or a1 or a2 or a3):
        return 0.0, 0.0, 0.0, 0.0
    w0 = (1 - tx) * (1 - ty) * a0
    w1 = tx * (1 - ty) * a1
    w2 = (1 - tx) * ty * a2
    w3 = tx * ty * a3
    a = w0 + w1 + w2 + w3
    if a <= 0:
        return 0.0, 0.0, 0.0, 0.0
    return ((pic[o0] * w0 + pic[o1] * w1 + pic[o2] * w2 + pic[o3] * w3) / a,
            (pic[o0 + 1] * w0 + pic[o1 + 1] * w1 + pic[o2 + 1] * w2 + pic[o3 + 1] * w3) / a,
            (pic[o0 + 2] * w0 + pic[o1 + 2] * w1 + pic[o2 + 2] * w2 + pic[o3 + 2] * w3) / a, a)


def _halve(pic, w, h):
    """Half the size, 2x2 averaged by alpha so clear pixels do not darken the edges."""
    out = bytearray(w // 2 * (h // 2) * 4)
    o = 0
    for y in range(h // 2):
        for x in range(w // 2):
            p = (y * 2 * w + x * 2) * 4
            q = p + w * 4
            a0, a1, a2, a3 = pic[p + 3], pic[p + 7], pic[q + 3], pic[q + 7]
            a = a0 + a1 + a2 + a3
            if a:
                for c in range(3):
                    out[o + c] = (pic[p + c] * a0 + pic[p + 4 + c] * a1 + pic[q + c] * a2 + pic[q + 4 + c] * a3 + a // 2) // a
                out[o + 3] = (a + 2) // 4
            o += 4
    return out, w // 2, h // 2


def _range(slope, start):
    """The dx for which 0 <= slope * dx + start < 1, as (low, high)."""
    if not slope:
        return (-math.inf, math.inf) if 0 <= start < 1 else (math.inf, -math.inf)
    a, b = -start / slope, (1 - start) / slope
    return (a, b) if a < b else (b, a)


def _draw(dst, size, spot, turn, pic, pw, ph):
    """The picture onto the sheet at the spot, turned `turn` degrees counter-clockwise. Only RGB of dst changes."""
    lw, lh = spot.sx * size, spot.sy * size
    cx, cy = spot.tx * size, (1 - spot.ty) * size
    angle = math.radians(turn % 360)
    cos, sin = round(math.cos(angle), 12), round(math.sin(angle), 12)
    half = (abs(lw * sin) + abs(lh * cos)) / 2 + 1
    au, av = cos / lw, sin / lh
    for y in range(max(0, int(cy - half)), min(size, int(cy + half) + 1)):
        dy = y + 0.5 - cy
        bu, bv = 0.5 - dy * sin / lw, 0.5 + dy * cos / lh
        u_low, u_high = _range(au, bu)
        v_low, v_high = _range(av, bv)
        low, high = max(u_low, v_low), min(u_high, v_high)
        if low > high:
            continue
        first = int(max(0, math.floor(low + cx - 0.5)))
        last = int(min(size - 1, math.ceil(high + cx - 0.5)))
        row = y * size * 4
        for x in range(first, last + 1):
            dx = x + 0.5 - cx
            u, v = au * dx + bu, av * dx + bv
            if not (0 <= u < 1 and 0 <= v < 1):
                continue
            r, g, b, a = _sample(pic, pw, ph, u * pw - 0.5, v * ph - 0.5)
            if a <= 0:
                continue
            o = row + x * 4
            if a >= 254.999:
                dst[o] = int(r + 0.5)
                dst[o + 1] = int(g + 0.5)
                dst[o + 2] = int(b + 0.5)
            else:
                a /= 255
                rest = 1 - a
                dst[o] = int(r * a + dst[o] * rest + 0.5)
                dst[o + 1] = int(g * a + dst[o + 1] * rest + 0.5)
                dst[o + 2] = int(b * a + dst[o + 2] * rest + 0.5)


def _text(spot, text, font, side, size):
    """(rgba, w, h) of the text as large as the spot's box on the sheet, fitted keeping its shape and then scaled by fsx/fsy.
    None when there is nothing to draw."""
    cells = glyphs(spot.name, text, side)
    if not cells:
        return None
    bw, bh = max(1, math.ceil(spot.sx * size)), max(1, math.ceil(spot.sy * size))
    tw, th = sum(c[2] for c in cells), max(c[3] for c in cells)
    scale = min(bw / tw, bh / th)
    sx, sy = scale * (spot.fsx if spot.fsx > 0 else 1), scale * (spot.fsy if spot.fsy > 0 else 1)
    x = (bw - tw * sx) / 2 + spot.ftx * bw
    top = (bh - th * sy) / 2 + spot.fty * bh
    img = bytearray(bw * bh * 4)
    for gx, gy, gw, gh in cells:
        w, h = gw * sx, gh * sy
        y = top + (th * sy - h) / 2
        for py in range(max(0, int(y)), min(bh, math.ceil(y + h) + 1)):
            v = (py + 0.5 - y) / h
            if not 0 <= v < 1:
                continue
            for px in range(max(0, int(x)), min(bw, math.ceil(x + w) + 1)):
                u = (px + 0.5 - x) / w
                if not 0 <= u < 1:
                    continue
                r, g, b, a = _sample(font, side, side, gx + u * gw - 0.5, gy + v * gh - 0.5)
                o = (py * bw + px) * 4
                alpha = int(a + 0.5)
                if alpha > img[o + 3]:
                    img[o], img[o + 1], img[o + 2], img[o + 3] = int(r + 0.5), int(g + 0.5), int(b + 0.5), alpha
        x += w
    return img, bw, bh


def _drawable(spot):
    return spot.enabled and 0 < spot.sx <= 1 and 0 < spot.sy <= 1


def compose(size, base_rgba, brand_pictures, spots, font_rgba=None, name='', number='', *, captain='', garment='jersey'):
    """A copy of the base sheet with the logos, the numbers and the name on it, as RGBA bytes. The base's alpha is kept.

    size: the sheet's side; base_rgba: size*size*4 bytes. brand_pictures: {branding layer: (rgba, width, height)}, a layer
    that is missing is left out. spots: from parse(). font_rgba: the whole square font picture, or None for logos only.
    Lettering is drawn over the logos."""
    if not (isinstance(size, int) and 0 < size <= MAX_SIDE) or len(base_rgba) != size * size * 4:
        raise SuiteError(MSG_PICTURE, 'picture')
    side = 0
    if font_rgba is not None:
        side = math.isqrt(len(font_rgba) // 4)
        if not 0 < side <= MAX_SIDE or side * side * 4 != len(font_rgba):
            raise SuiteError(MSG_PICTURE, 'picture')
    dst = bytearray(base_rgba)
    for spot, layer in brands(spots):
        picture = (brand_pictures or {}).get(layer)
        if not _drawable(spot) or picture is None:
            continue
        rgba, w, h = picture
        if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE) or len(rgba) != w * h * 4:
            raise SuiteError(MSG_PICTURE, 'picture')
        while w >= 2 and h >= 2 and w >= 2 * spot.sx * size and h >= 2 * spot.sy * size:
            rgba, w, h = _halve(rgba, w, h)
        _draw(dst, size, spot, spot.r + 180 + (180 if garment == 'pant' else 0), rgba, w, h)
    if font_rgba is None:
        return bytes(dst)
    for spot in spots:
        if spot.type != 'font' or not _drawable(spot):
            continue
        value = name if spot.name == 'name' else captain if spot.name == 'captain' else number
        made = _text(spot, value, font_rgba, side, size)
        if made is None:
            continue
        turn = spot.r + 180 + (180 if spot.name in ('captain', 'number_front') else 0)
        _draw(dst, size, spot, turn, *made)
    return bytes(dst)
