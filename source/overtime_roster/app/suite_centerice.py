"""Center Ice engine for the Suite tab (headless, stdlib only).

Reads the stock BC7 center-logo texture, turns a rink picture or transparent decal into the slot's layout
(CenterIceImage.ToSlot / CutRedLine / Strengthen, re-derived from the formats spec), validates the result against the
CenterLogo_Template.psd guides (CenterIceTemplate.Validate), and writes the slot through the reversible Suite write
transaction (write gate, backup, readback, undo). File import accepts PNG/JPG/JPEG/BMP/TGA/DDS. The network fetch lives
in centerice_net.py and runs only when the player clicks Fetch.

No Controller/Part/shell/window imports. See formats-and-engine.md section 8.
"""
import math
import random
import os
from dataclasses import dataclass

from . import centerice_net, suite_bc, suite_common, suite_gen4b, suite_image, suite_texture
from .suite_common import Cancelled, SuiteError
from .suite_texture import TextureRes, format_of, texture_offset

FOLDER = 'content/worlds/rink/textures/centerlogo/'
NAME_PREFIX = FOLDER + 'ice_centerlogo_'
NAME_SUFFIX = '_color'
SLOTS = tuple(range(34))
DEFAULT_SLOT = 22
TEAM_SLOTS = tuple(range(0, 30)) + (32, 33)
REFERENCE_SIZE = 1024.0
RINK_CIRCLE = 0.3631                    # the circle's radius in a rink picture, as a part of its width
PREVIEW_MAX_SIDE = 512
PREVIEW_NOTE = 'Rough Overtime preview (downscaled).'

MSG_BAD_SLOT = 'Pick a center ice slot from 0 to 33.'
MSG_NO_SLOT = 'No center-ice slot {slot} in this game.'
MSG_NOT_BC7 = 'This slot is not a BC7 texture, so this tool will not change it.'
MSG_SLICES = 'Slot {slot} is not a single-slice center ice texture.'
MSG_NO_CIRCLE = 'No blue center circle found in the image.'
MSG_NO_RESULT = 'Build a center ice result first.'
MSG_NO_GAME = 'No game folder was found. Set the game in Settings first.'
MSG_STOCK_NEEDED = "The slot's stock texture could not be read, so this needs a readable stock slot first."

CREDIT = centerice_net.CREDIT
FETCH_LABEL = centerice_net.FETCH_LABEL
LINK_PLACEHOLDER = centerice_net.LINK_PLACEHOLDER
MSG_EMPTY_LINK = centerice_net.MSG_EMPTY_LINK
MSG_BAD_HOST = centerice_net.MSG_BAD_HOST
SLOT_NOTE = (
    'Slot = the arena id: Utah is 22 (NHL 27 art is 30), All-Star logos are 30 and 31, Vegas 32, Seattle 33. '
    'Center logo keeps the blue circle and cuts the red-line strip; every result is checked against the '
    'Centerlogo_Template.psd guides.'
)
FILE_FILTER = ('Images (*.png;*.jpg;*.jpeg;*.dds;*.tga;*.bmp)', 'All files (*.*)')

# Arena id -> label. 0..29 are the 30 original clubs in NHL 24 team order (Utah uses Arizona's slot 22);
# 30 and 31 are the All-Star logos; Vegas and Seattle use 32 and 33.
SLOT_LABELS = {
    0: 'Anaheim Ducks', 1: 'Winnipeg Jets', 2: 'Boston Bruins', 3: 'Buffalo Sabres',
    4: 'Calgary Flames', 5: 'Carolina Hurricanes', 6: 'Chicago Blackhawks', 7: 'Colorado Avalanche',
    8: 'Columbus Blue Jackets', 9: 'Dallas Stars', 10: 'Detroit Red Wings', 11: 'Edmonton Oilers',
    12: 'Florida Panthers', 13: 'Los Angeles Kings', 14: 'Minnesota Wild', 15: 'Montreal Canadiens',
    16: 'Nashville Predators', 17: 'New Jersey Devils', 18: 'New York Islanders', 19: 'New York Rangers',
    20: 'Ottawa Senators', 21: 'Philadelphia Flyers', 22: 'Utah Mammoth', 23: 'Pittsburgh Penguins',
    24: 'St. Louis Blues', 25: 'San Jose Sharks', 26: 'Tampa Bay Lightning', 27: 'Toronto Maple Leafs',
    28: 'Vancouver Canucks', 29: 'Washington Capitals', 30: 'All-Star logos (30)',
    31: 'All-Star logos (31)', 32: 'Vegas Golden Knights', 33: 'Seattle Kraken',
}


@dataclass
class Circle:
    x: float
    y: float
    r: float


def normalize_slot(value):
    if isinstance(value, bool):
        raise SuiteError(MSG_BAD_SLOT, 'slot')
    try:
        slot = int(str(value).strip()) if not isinstance(value, int) else value
    except (TypeError, ValueError):
        raise SuiteError(MSG_BAD_SLOT, 'slot')
    if slot < 0 or slot >= len(SLOTS):
        raise SuiteError(MSG_BAD_SLOT, 'slot')
    return slot


def slot_name(slot):
    slot = normalize_slot(slot)
    return f'{NAME_PREFIX}{slot}{NAME_SUFFIX}'


def slot_label(slot):
    slot = normalize_slot(slot)
    return SLOT_LABELS.get(slot, f'Slot {slot}')


def nhl27_slot(slot):
    slot = normalize_slot(slot)
    return 30 if slot == 22 else slot


def slot_list():
    out = []
    for n in SLOTS:
        label = SLOT_LABELS.get(n, f'Slot {n}')
        out.append({'slot': n, 'name': label, 'label': f'{n} — {label}',
                    'texture': slot_name(n), 'nhl27': nhl27_slot(n)})
    return out


def _progress(progress, text, done=None, total=None):
    if progress is not None:
        try:
            progress(text, done, total)
        except TypeError:
            progress(text)


def _check_cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


# --- stock slot -------------------------------------------------------------------------------------------------------
def _read_slot_res(root, index, slot, *, oodle=None):
    slot = normalize_slot(slot)
    name = slot_name(slot)
    item = (index.get('res') or {}).get(name)
    if not item:
        raise SuiteError(MSG_NO_SLOT.format(slot=slot), 'slot_missing')
    stored = suite_gen4b.read_location(index, item['loc'])
    raw = suite_gen4b.ChunkBlocks.decode_or_raw(stored, oodle)
    res = TextureRes.parse(raw[:132], slot=name)
    if res.format_byte != 67:
        raise SuiteError(MSG_NOT_BC7, 'not_bc7')
    if res.slices != 1:
        raise SuiteError(MSG_SLICES.format(slot=slot), 'tex_header')
    return res, raw, name


def _read_slot_bytes(root, index, res, name, *, oodle=None):
    need = res.payload_size * res.slices
    entries = suite_gen4b.read_chunk_all(root, index, res.chunk_guid, oodle=oodle)
    return suite_texture._select_chunk(entries, need, name, index['res'][name].get('bundle_id'))


def stock_header(root, index, slot, *, oodle=None):
    res, _raw, name = _read_slot_res(root, index, slot, oodle=oodle)
    return {'slot': normalize_slot(slot), 'name': name, 'res': res, 'fmt': 'bc7',
            'w': res.width, 'h': res.height, 'mips': res.mips, 'bytes': res.payload_size}


def read_stock(root, index, slot, *, oodle=None, progress=None, cancelled=None):
    """Read and decode slice 0 mip 0 of a center-ice slot (must be BC7)."""
    _check_cancel(cancelled)
    slot = normalize_slot(slot)
    res, raw, name = _read_slot_res(root, index, slot, oodle=oodle)
    _progress(progress, 'Decoding the stock slot…', 0, 1)
    chunk = _read_slot_bytes(root, index, res, name, oodle=oodle)
    mip0 = chunk[0:res.mip_sizes[0]]
    rgba = suite_bc.decode_image('bc7', mip0, res.width, res.height)
    _progress(progress, 'Decoding the stock slot…', 1, 1)
    return {'slot': slot, 'name': name, 'res': res, 'fmt': 'bc7',
            'w': res.width, 'h': res.height, 'mips': res.mips, 'bytes': res.payload_size,
            'image': {'w': res.width, 'h': res.height, 'rgba': rgba}}


def preview_data(image, *, max_side=PREVIEW_MAX_SIDE, note=PREVIEW_NOTE):
    """Downscaled PNG data URL for the UI preview."""
    w, h = int(image['w']), int(image['h'])
    rgba = bytes(image['rgba'])
    scaled, pw, ph = suite_image.schematic_scale(rgba, w, h, max_side)
    png = suite_image.write_png(pw, ph, scaled)
    return {'url': suite_image.png_data_url(png), 'w': pw, 'h': ph, 'note': note, 'png': png}


def image_png(image):
    return suite_image.write_png(int(image['w']), int(image['h']), bytes(image['rgba']))


# --- CenterIceImage conversion (faithful to the decompiled algorithm) --------------------------------------------------
def sample_premultiplied(img, x, y, w, h):
    x = max(0.0, min(float(x), float(w) - 1.001)) if w > 1 else 0.0
    y = max(0.0, min(float(y), float(h) - 1.001)) if h > 1 else 0.0
    x0 = int(x)
    y0 = int(y)
    x1 = min(x0 + 1, w - 1)
    y1 = min(y0 + 1, h - 1)
    fx = x - x0
    fy = y - y0
    out = [0.0, 0.0, 0.0, 0.0]

    def p(xx, yy, c):
        return img[(yy * w + xx) * 4 + c]

    for c in range(4):
        out[c] = (p(x0, y0, c) * (1.0 - fx) * (1.0 - fy)
                  + p(x1, y0, c) * fx * (1.0 - fy)
                  + p(x0, y1, c) * (1.0 - fx) * fy
                  + p(x1, y1, c) * fx * fy)
    return out


def _sample3(rgba, w, h, x, y):
    x = max(0.0, min(float(x), float(w) - 1.001)) if w > 1 else 0.0
    y = max(0.0, min(float(y), float(h) - 1.001)) if h > 1 else 0.0
    x0 = int(x)
    y0 = int(y)
    x1 = min(x0 + 1, w - 1)
    y1 = min(y0 + 1, h - 1)
    fx = x - x0
    fy = y - y0
    out = [0.0, 0.0, 0.0]
    for c in range(3):
        p00 = rgba[(y0 * w + x0) * 4 + c]
        p10 = rgba[(y0 * w + x1) * 4 + c]
        p01 = rgba[(y1 * w + x0) * 4 + c]
        p11 = rgba[(y1 * w + x1) * 4 + c]
        out[c] = (p00 * (1.0 - fx) * (1.0 - fy) + p10 * fx * (1.0 - fy)
                  + p01 * (1.0 - fx) * fy + p11 * fx * fy)
    return out


def sample_ice(rgba, w, h, c):
    samples = []
    for i in range(720):
        angle = i * math.pi / 360.0
        radius = c.r * (0.6 + 0.35 * ((i * 7) % 10) / 10.0)
        px = _sample3(rgba, w, h, c.x + math.cos(angle) * radius, c.y + math.sin(angle) * radius)
        if min(px) > 170.0 and max(px) - min(px) < 40.0:
            samples.append(px)
    if len(samples) < 20:
        return [235.0, 240.0, 245.0]
    return [sorted(s[k] for s in samples)[len(samples) // 2] for k in range(3)]


def _is_blue(r, g, b):
    return b > 110 and b > r + 50 and b > g + 25


def _find_ring(points, w, h):
    """The circle most of whose outline is a thin blue line, or None.  Blue logos and lettering do not pull it: circles
    through three points of thin blue are tried, the one with the most thin blue along its outline wins and is fitted."""
    side = min(w, h)
    if len(points) < 60 or side < 200:
        return None
    blue = bytearray(w * h)
    for x, y in points:
        blue[y * w + x] = 1
    gap = max(4, int(round(side * 9 / 1024.0)))

    def is_blue(x, y):
        px, py = int(x + 0.5), int(y + 0.5)
        return 0 <= px < w and 0 <= py < h and bool(blue[py * w + px])

    thin = []                               # blue with none just nearer to and just farther from the picture's centre
    for x, y in points:
        dx, dy = x - w / 2.0, y - h / 2.0
        far = math.hypot(dx, dy)
        if far > 0.2 * side:
            dx, dy = dx * gap / far, dy * gap / far
            if not is_blue(x - dx, y - dy) and not is_blue(x + dx, y + dy):
                thin.append((x, y))
    if len(thin) < 60:
        return None
    turns = [(math.cos(2 * math.pi * i / 180), math.sin(2 * math.pi * i / 180)) for i in range(180)]
    turns = [t for t in turns if abs(t[0]) > 0.07]          # not where the red line cuts the ring

    def covered(x, y, r):
        hits = 0
        for c, s in turns:
            if (any(is_blue(x + (r + d) * c, y + (r + d) * s) for d in (0.0, -1.5, 1.5))
                    and not is_blue(x + (r - gap) * c, y + (r - gap) * s)
                    and not is_blue(x + (r + gap) * c, y + (r + gap) * s)):
                hits += 1
        return hits

    pick = random.Random(24)                # the same picture always gives the same circle
    tried = []
    for _ in range(4000):
        (ax, ay), (bx, by), (cx, cy) = pick.sample(thin, 3)
        d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if abs(d) < side:
            continue
        a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
        x = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
        y = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
        r = math.hypot(ax - x, ay - y)
        if not 0.2 * side < r < 0.55 * side or max(abs(x - w / 2.0), abs(y - h / 2.0)) > 0.15 * side:
            continue
        tried.append((covered(x, y, r), x, y, r))
    best, found = 0, None
    if tried:
        best, *found = max(tried)
        # a crest may have a whole ring of its own: the face-off circle is the outermost good one
        while outer := [t for t in tried if t[3] > found[2] * 1.05 and t[0] >= 0.6 * best and t[0] >= 63]:
            found = max(outer)[1:]
    if found is None or best < 63:          # under 35% of the outline (a logo may cover the rest): no ring
        return None
    x, y, r = found
    for _ in range(4):                      # least squares over the ring's own pixels
        ring = [(px - x, py - y) for px, py in thin if abs(math.hypot(px - x, py - y) - r) < max(3.0, r * 0.012)]
        if len(ring) < 30:
            break
        n = float(len(ring))
        sx, sy = sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n
        uu = vv = uv = us = vs = 0.0
        for px, py in ring:
            u, v = px - sx, py - sy
            q = u * u + v * v
            uu, vv, uv, us, vs = uu + u * u, vv + v * v, uv + u * v, us + u * q, vs + v * q
        det = 2.0 * (uu * vv - uv * uv)
        if not det:
            break
        u, v = (us * vv - vs * uv) / det, (vs * uu - us * uv) / det
        x, y, r = x + sx + u, y + sy + v, math.sqrt(u * u + v * v + (uu + vv) / n)
    return Circle(x, y, r)


def find_circle(rgba, w, h, use_alpha=False):
    """The blue centre circle.  Pictures without a clear ring fall back to the mean of the blue pixels."""
    rgba = bytes(rgba)
    side = min(w, h)
    x0 = (w - side) // 2
    y0 = (h - side) // 2
    points = []
    for y in range(y0, y0 + side):
        base = y * w
        for x in range(x0, x0 + side):
            o = (base + x) * 4
            if (not use_alpha or rgba[o + 3] >= 128) and _is_blue(rgba[o], rgba[o + 1], rgba[o + 2]):
                points.append((x, y))
    if len(points) < 50:
        raise SuiteError(MSG_NO_CIRCLE, 'no_circle')
    ring = _find_ring(points, w, h)
    if ring is not None:
        return ring
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    r = 0.0
    for _ in range(6):
        dists = [math.hypot(p[0] - cx, p[1] - cy) for p in points]
        ordered = sorted(dists)
        r = ordered[int(len(ordered) * 0.8)]
        ring = [points[i] for i, d in enumerate(dists) if abs(d - r) < r * 0.04]
        if len(ring) < 30:
            break
        cx = (min(p[0] for p in ring) + max(p[0] for p in ring)) / 2.0
        cy = (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2.0
    return Circle(cx, cy, r)


def _has_spot(rgba, w, h):
    """The small blue face-off spot in the exact middle of a square rink picture, with no more blue right around it."""
    if w != h or w < 200:
        return False
    mid, reach = (w - 1) / 2.0, int(w * 0.03) + 1
    inside = blue_in = around = blue_around = 0
    for y in range(int(mid) - reach, int(mid) + reach + 1):
        for x in range(int(mid) - reach, int(mid) + reach + 1):
            far = math.hypot(x - mid, y - mid) / w
            o = (y * w + x) * 4
            if far < 0.008:
                inside += 1
                blue_in += _is_blue(rgba[o], rgba[o + 1], rgba[o + 2])
            elif 0.016 < far < 0.03:
                around += 1
                blue_around += _is_blue(rgba[o], rgba[o + 1], rgba[o + 2])
    return blue_in > 0.8 * inside and blue_around < 0.1 * around


def rink_circle(rgba, w, h, fetched=False):
    """(circle, True when its blue line was measured) of a full rink picture.  Many teams' circle is not blue.  The rink
    pictures with a face-off spot in the middle all share one layout (measured on nine teams), so it is taken from there.
    In a player's own picture a blue ring that is found counts first: its framing may differ."""
    known = Circle((w - 1) / 2.0, (h - 1) / 2.0, w * RINK_CIRCLE) if _has_spot(rgba, w, h) else None
    if known is None:
        return find_circle(rgba, w, h), True
    points = [(i % w, i // w) for i in range(w * h) if _is_blue(rgba[i * 4], rgba[i * 4 + 1], rgba[i * 4 + 2])]
    ring = _find_ring(points, w, h)
    if ring is not None and not fetched:
        return ring, True
    if ring is not None and abs(ring.r - known.r) < known.r * 0.03 and math.hypot(ring.x - known.x, ring.y - known.y) < w * 0.012:
        return ring, True
    return known, False


def stock_extent(rgba, w, h, c):
    extent = c.r
    for y in range(0, h, 2):
        base = y * w
        for x in range(0, w, 2):
            if rgba[(base + x) * 4 + 3] > 16:
                d = math.hypot(x - c.x, y - c.y)
                if d > extent:
                    extent = d
    return extent + 4.0


def key_ice(rgba, w, h, ice):
    """Key the ice out with a soft 5x5 local-max alpha; RGB is stored premultiplied."""
    rgba = bytes(rgba)
    n = w * h
    dist = [0.0] * n
    for i in range(n):
        o = i * 4
        dr = rgba[o] - ice[0]
        dg = rgba[o + 1] - ice[1]
        db = rgba[o + 2] - ice[2]
        dist[i] = math.sqrt(dr * dr + dg * dg + db * db)
    out = [0.0] * (n * 4)
    for y in range(h):
        ymin = max(0, y - 2)
        ymax = min(h - 1, y + 2)
        for x in range(w):
            idx = y * w + x
            d = dist[idx]
            if d <= 22.0:
                continue
            xmin = max(0, x - 2)
            xmax = min(w - 1, x + 2)
            best = idx
            best_d = d
            for yy in range(ymin, ymax + 1):
                row = yy * w
                for xx in range(xmin, xmax + 1):
                    v = dist[row + xx]
                    if v > best_d:
                        best_d = v
                        best = row + xx
            alpha = max(0.0, min(1.0, (d - 22.0) / max(best_d - 22.0, 40.0)))
            o = idx * 4
            if alpha > 0.02:
                for ch in range(3):
                    value = (rgba[o + ch] - (1.0 - alpha) * ice[ch]) / alpha
                    out[o + ch] = max(0.0, min(255.0, value)) * alpha
            else:
                bo = best * 4
                for ch in range(3):
                    out[o + ch] = max(0.0, min(255.0, float(rgba[bo + ch]))) * alpha
            out[o + 3] = alpha
    return out


def cut_red_line(rgba, w, h):
    """Zero all four bytes in the stock centre-line gap columns (inclusive)."""
    w, h = int(w), int(h)
    data = bytearray(rgba)
    x0 = int(round(494 * w / 1024.0))
    x1 = int(round(529 * w / 1024.0))
    if x0 < 0:
        x0 = 0
    if x1 >= w:
        x1 = w - 1
    for y in range(h):
        base = y * w
        for x in range(x0, x1 + 1):
            o = (base + x) * 4
            data[o:o + 4] = b'\x00\x00\x00\x00'
    return bytes(data)


def strengthen(rgba, w, h):
    data = bytearray(rgba)
    for o in range(0, len(data) - 3, 4):
        alpha = min(255, int(data[o + 3] * 2.0))
        data[o + 3] = alpha
        if alpha != 0:
            r, g, b = float(data[o]), float(data[o + 1]), float(data[o + 2])
            hi = max(r, g, b)
            lo = min(r, g, b)
            mean = (r + g + b) / 3.0
            nr = mean + (r - mean) * 1.8
            ng = mean + (g - mean) * 1.8
            nb = mean + (b - mean) * 1.8
            if hi - lo < 40.0:
                nr *= 0.55
                ng *= 0.55
                nb *= 0.55
            data[o] = int(max(0.0, min(255.0, nr)))
            data[o + 1] = int(max(0.0, min(255.0, ng)))
            data[o + 2] = int(max(0.0, min(255.0, nb)))
    return bytes(data)


def stock_circle(rgba, w, h):
    """The circle of a stock slot.  All the game's slots share one place for it, so a slot whose own ring is covered by
    the logo or is not blue takes that place."""
    points = [(i % w, i // w) for i in range(w * h)
              if rgba[i * 4 + 3] >= 128 and _is_blue(rgba[i * 4], rgba[i * 4 + 1], rgba[i * 4 + 2])]
    ring = _find_ring(points, w, h)
    if ring is not None:
        return ring
    if min(w, h) < 200:                     # too small to tell a ring from a logo
        return find_circle(rgba, w, h, use_alpha=True)
    ref = reference_circle(w, h)
    return Circle(ref.x, ref.y, ref.r * 380.8 / 382.5)


def to_slot(rink_rgba, rw, rh, stock_rgba, sw, sh, *, src=None, progress=None, cancelled=None):
    """CenterIceImage.ToSlot: relayout a rink picture into the stock slot decal."""
    _check_cancel(cancelled)
    rink_rgba = bytes(rink_rgba)
    stock_rgba = bytes(stock_rgba)
    src = src or rink_circle(rink_rgba, rw, rh)[0]
    dst = stock_circle(stock_rgba, sw, sh)
    scale = src.r / dst.r if dst.r else 1.0
    ice = sample_ice(rink_rgba, rw, rh, src)
    keep = stock_extent(stock_rgba, sw, sh, dst) / dst.r if dst.r else 1.0
    keyed = key_ice(rink_rgba, rw, rh, ice)
    px = bytearray(sw * sh * 4)
    limit = keep * dst.r
    for y in range(sh):
        _check_cancel(cancelled)
        dy = y - dst.y
        for x in range(sw):
            dx = x - dst.x
            if math.hypot(dx, dy) > limit:
                continue
            sample = sample_premultiplied(keyed, src.x + dx * scale, src.y + dy * scale, rw, rh)
            if sample[3] <= 0.004:
                continue
            o = (y * sw + x) * 4
            for ch in range(3):
                value = sample[ch] / sample[3]
                px[o + ch] = max(0, min(255, int(round(value))))
            px[o + 3] = int(round(sample[3] * 255.0))
    _progress(progress, 'Laying out the center logo…', 1, 1)
    return strengthen(cut_red_line(bytes(px), sw, sh), sw, sh)


def from_rink(rink_rgba, rw, rh, stock_rgba, sw, sh, **kw):
    """Low-level alias for to_slot returning RGBA bytes."""
    return to_slot(rink_rgba, rw, rh, stock_rgba, sw, sh, **kw)


def from_decal(decal_rgba, dw, dh, sw, sh):
    """Low-level transparent-decal path: smooth resize to the slot and cut the red-line gap."""
    if (dw, dh) != (sw, sh):
        decal_rgba = suite_image.resize_smooth(decal_rgba, dw, dh, sw, sh)
    return cut_red_line(decal_rgba, sw, sh)


def is_decal(rgba):
    """True when any pixel has alpha < 250 (a transparent decal, not a full rink picture)."""
    alphas = rgba[3::4]
    return any(a < 250 for a in alphas)


def _image_of(value):
    if isinstance(value, dict) and 'rgba' in value and 'w' in value:
        return value
    if isinstance(value, dict) and isinstance(value.get('image'), dict):
        return value['image']
    raise SuiteError('The stock slot picture is missing.', 'no_stock')


def convert_file(image, stock, *, progress=None, cancelled=None):
    """From-file conversion: transparent decal as-is, otherwise rink picture laid out into the slot."""
    _check_cancel(cancelled)
    stock = _image_of(stock)
    sw, sh = int(stock['w']), int(stock['h'])
    stock_rgba = bytes(stock['rgba'])
    rgba = bytes(image['rgba'])
    w, h = int(image['w']), int(image['h'])
    if is_decal(rgba):
        result_rgba = from_decal(rgba, w, h, sw, sh)
        kind = 'decal'
        mode_text = 'transparent decal, used as it is'
        measured = True
    else:
        src, measured = rink_circle(rgba, w, h)
        result_rgba = to_slot(rgba, w, h, stock_rgba, sw, sh, src=src, progress=progress, cancelled=cancelled)
        kind = 'rink'
        mode_text = 'rink picture, ice keyed out and relaid out'
    out = {'w': sw, 'h': sh, 'rgba': result_rgba}
    report = validate_template(result_rgba, sw, sh, placed=not measured)
    return {'image': out, 'kind': kind, 'mode_text': mode_text, 'template': report}


def convert_fetch(image, stock, *, progress=None, cancelled=None):
    """Fetched rink pictures are keyed and laid out into the slot."""
    _check_cancel(cancelled)
    stock = _image_of(stock)
    sw, sh = int(stock['w']), int(stock['h'])
    rgba, w, h = bytes(image['rgba']), int(image['w']), int(image['h'])
    src, measured = rink_circle(rgba, w, h, fetched=True)
    result_rgba = to_slot(rgba, w, h, bytes(stock['rgba']), sw, sh, src=src, progress=progress, cancelled=cancelled)
    out = {'w': sw, 'h': sh, 'rgba': result_rgba}
    report = validate_template(result_rgba, sw, sh, placed=not measured)
    return {'image': out, 'kind': 'rink', 'mode_text': 'rink picture, ice keyed out and relaid out',
            'template': report}


# --- CenterIceTemplate validation -------------------------------------------------------------------------------------
def reference_circle(width, height):
    return Circle(511.5 * width / REFERENCE_SIZE, 511.5 * height / REFERENCE_SIZE,
                  382.5 * width / REFERENCE_SIZE)


def red_line_columns(width):
    return (int(round(491 * width / 1024.0)), int(round(532 * width / 1024.0)))


def stock_cut_columns(width):
    return (int(round(494 * width / 1024.0)), int(round(529 * width / 1024.0)))


def _find_outer_circle(rgba, w, h):
    points = []
    for y in range(h):
        base = y * w
        for x in range(w):
            o = (base + x) * 4
            if rgba[o + 3] >= 128 and _is_blue(rgba[o], rgba[o + 1], rgba[o + 2]):
                points.append((x, y))
    blue_pixels = len(points)
    if blue_pixels < 50:
        return None, blue_pixels
    ring = _find_ring(points, w, h)
    if ring is not None:                    # its outer edge, which is what the template measures
        edge = {}
        for x, y in points:
            dist = math.hypot(x - ring.x, y - ring.y)
            if abs(dist - ring.r) < max(4.0, ring.r * 0.02):
                turn = int((math.atan2(y - ring.y, x - ring.x) + math.pi) / (math.pi * 2.0) * 720.0) % 720
                edge[turn] = max(edge.get(turn, 0.0), dist)
        return Circle(ring.x, ring.y, sorted(edge.values())[len(edge) // 2]), blue_pixels
    ref = reference_circle(w, h)
    cx, cy = ref.x, ref.y
    radius = 0.0
    bins = [-1.0] * 720
    for _ in range(4):
        bins[:] = [-1.0] * 720
        for x, y in points:
            dx = x - cx
            dy = y - cy
            dist = math.sqrt(dx * dx + dy * dy)
            idx = int((math.atan2(dy, dx) + math.pi) / (math.pi * 2.0) * 720.0) % 720
            if dist > bins[idx]:
                bins[idx] = dist
        positive = sorted(d for d in bins if d > 0.0)
        if len(positive) < 240:
            return None, blue_pixels
        radius = positive[len(positive) // 2]
        ring = [(x, y) for x, y in points if abs(math.hypot(x - cx, y - cy) - radius) < max(4.0, radius * 0.02)]
        if len(ring) < 60:
            return None, blue_pixels
        ncx = (min(p[0] for p in ring) + max(p[0] for p in ring)) / 2.0
        ncy = (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2.0
        if abs(ncx - cx) < 0.5 and abs(ncy - cy) < 0.5:
            cx, cy = ncx, ncy
            break
        cx, cy = ncx, ncy
    return Circle(cx, cy, radius), blue_pixels


def _fmt_signed(value, digits=1):
    if value == 0:
        return f'{0.0:.{digits}f}'
    return f'{value:+.{digits}f}'


def validate_template(rgba, w, h, center_tolerance_px=12.0, radius_tolerance_pct=4.0, placed=False):
    """CenterIceTemplate.Validate: blue circle fit and red-line gap check."""
    rgba = bytes(rgba)
    w, h = int(w), int(h)
    ref = reference_circle(w, h)
    issues = []
    # `placed`: the circle is not blue and was put in its place from the picture's layout, so other blue ink is no measure
    circle, blue_pixels = (None, 0) if placed else _find_outer_circle(rgba, w, h)
    center_error = float('nan')
    radius_pct = float('nan')
    circle_checked = False
    if circle is not None:
        circle_checked = True
        center_error = math.hypot(circle.x - ref.x, circle.y - ref.y)
        radius_pct = 100.0 * (circle.r - ref.r) / ref.r
        tol = center_tolerance_px * w / 1024.0
        if center_error > tol:
            issues.append(f'Off-centre: the blue circle is {center_error:.1f}px from the template centre '
                          f'(allowed {tol:.1f}).')
        if abs(radius_pct) > radius_tolerance_pct:
            issues.append(f'Wrong size: the blue circle radius is {circle.r:.1f}px, template {ref.r:.1f}px '
                          f'({_fmt_signed(radius_pct)}%, allowed ±{radius_tolerance_pct:.1f}%).')
    elif blue_pixels >= 50:
        issues.append("Circle not measurable: blue ink is present but no outer blue ring was found; "
                      "review this team's art on the sheet.")
    x0, x1 = stock_cut_columns(w)
    x0 = max(0, x0)
    x1 = min(w - 1, x1)
    covered = 0
    for y in range(h):
        base = y * w
        for x in range(x0, x1 + 1):
            if rgba[(base + x) * 4 + 3] > 16:
                covered += 1
    if covered > 0:
        issues.append(f'Red line covered: {covered} pixel(s) inside the stock centre-line gap are not transparent.')
    ok = not issues
    if not ok:
        summary = ' '.join(issues)
    elif placed:
        summary = "circle placed by the picture's face-off spot (this art has no blue circle), red-line gap clear"
    elif not circle_checked:
        summary = "no blue circle in this team's art; circle check skipped, red-line gap clear"
    else:
        summary = (f'template check passed (circle centre off by {center_error:.1f}px, '
                   f'radius {_fmt_signed(radius_pct)}%, red-line gap clear)')
    return {'ok': ok, 'summary': summary, 'issues': issues, 'circle_checked': circle_checked,
            'circle': Circle(circle.x, circle.y, circle.r) if circle is not None else None,
            'center_error_px': center_error, 'radius_error_pct': radius_pct,
            'red_line_opaque_pixels': covered, 'blue_pixels': blue_pixels}


validate = validate_template
read = read_stock


def on_ice(decal_rgba, w, h):
    data = bytearray(len(decal_rgba))
    for o in range(0, len(data), 4):
        alpha = decal_rgba[o + 3] / 255.0
        data[o] = int(round(decal_rgba[o] * alpha + 232.0 * (1.0 - alpha)))
        data[o + 1] = int(round(decal_rgba[o + 1] * alpha + 238.0 * (1.0 - alpha)))
        data[o + 2] = int(round(decal_rgba[o + 2] * alpha + 244.0 * (1.0 - alpha)))
        data[o + 3] = 255
    return bytes(data)


def overlay_guides(rgba, w, h, guide_alpha=0.45):
    data = bytearray(rgba)
    x0, x1 = red_line_columns(w)
    for y in range(h):
        for x in range(max(0, x0), min(w, x1 + 1)):
            o = (y * w + x) * 4
            a = guide_alpha * 0.7
            data[o] = int(round(data[o] * (1.0 - a) + 210.0 * a))
            data[o + 1] = int(round(data[o + 1] * (1.0 - a) + 30.0 * a))
            data[o + 2] = int(round(data[o + 2] * (1.0 - a) + 30.0 * a))
    circle = reference_circle(w, h)
    for k in range(3600):
        angle = k * math.pi / 1800.0
        for delta in (-0.5, 0.5):
            x = int(round(circle.x + math.cos(angle) * (circle.r + delta)))
            y = int(round(circle.y + math.sin(angle) * (circle.r + delta)))
            if 0 <= x < w and 0 <= y < h:
                o = (y * w + x) * 4
                a = guide_alpha
                data[o] = int(round(data[o] * (1.0 - a) + 20.0 * a))
                data[o + 1] = int(round(data[o + 1] * (1.0 - a) + 60.0 * a))
                data[o + 2] = int(round(data[o + 2] * (1.0 - a) + 220.0 * a))
    return bytes(data)


def verification_cell(decal_rgba, w, h):
    return overlay_guides(on_ice(decal_rgba, w, h), w, h)


# --- building and applying --------------------------------------------------------------------------------------------
def build_chunk(res, image_rgba, w, h, *, slot='', progress=None, cancelled=None):
    """Build the slot TextureRes payload: resize, cut the red line, encode BC7 mips and halve."""
    _check_cancel(cancelled)
    if int(res.slices) != 1:
        raise SuiteError(MSG_SLICES.format(slot=slot or '?'), 'tex_header')
    w, h = int(w), int(h)
    rgba = bytes(image_rgba)
    if (w, h) != (int(res.width), int(res.height)):
        rgba = suite_image.resize_smooth(rgba, w, h, int(res.width), int(res.height))
    rgba = cut_red_line(rgba, int(res.width), int(res.height))
    mip_rgba = rgba
    mw, mh = int(res.width), int(res.height)
    parts = []
    total = int(res.mips)
    for i in range(total):
        _check_cancel(cancelled)
        encoded = suite_bc.encode_image('bc7', mip_rgba, mw, mh)
        if len(encoded) != int(res.mip_sizes[i]):
            raise SuiteError(suite_texture.TEX_HEADER_MESSAGE.format(slot=slot or '?'), 'tex_header')
        parts.append(encoded)
        _progress(progress, 'Encoding center ice…', i + 1, total)
        if i + 1 < total:
            mip_rgba, mw, mh = suite_image.halve(mip_rgba, mw, mh)
    chunk = b''.join(parts)
    if len(chunk) != int(res.payload_size):
        raise SuiteError(suite_texture.TEX_HEADER_MESSAGE.format(slot=slot or '?'), 'tex_header')
    return chunk


def build(res, rgba, w=None, h=None, *, slot='', progress=None, cancelled=None):
    """Flexible build(res, rgba) wrapper: rgba may be RGBA bytes or {'w','h','rgba'}."""
    if isinstance(rgba, dict):
        image = rgba
        w, h, rgba = int(image['w']), int(image['h']), image['rgba']
    if w is None or h is None:
        w, h = int(res.width), int(res.height)
    return build_chunk(res, rgba, int(w), int(h), slot=slot, progress=progress, cancelled=cancelled)


def plan_centerice(root, index, slot, image, *, oodle=None, progress=None, cancelled=None):
    """Pure planner: build the slot chunk and plan its chunk replacement (no writes)."""
    _check_cancel(cancelled)
    slot = normalize_slot(slot)
    res, _raw, name = _read_slot_res(root, index, slot, oodle=oodle)
    chunk = build_chunk(res, image['rgba'], image['w'], image['h'], slot=slot,
                        progress=progress, cancelled=cancelled)
    return suite_gen4b.plan_chunks(root, index, [(res.chunk_guid, chunk)], oodle=oodle,
                                   progress=progress, cancelled=cancelled)


def apply_centerice(root, backups_dir, slot, image, *, index=None, oodle=None, progress=None,
                    cancelled=None, **tx):
    """Apply one center-ice result through the reversible Suite write transaction (backup/readback/undo)."""
    from . import paths, suite_engine
    slot = normalize_slot(slot)
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    kind = tx.pop('kind', 'centerice')
    note = tx.pop('note', f'Center ice slot {slot}')

    def planner(ctx):
        return plan_centerice(root, ctx.get('index', index), slot, image, oodle=oodle,
                              progress=progress, cancelled=cancelled)

    return suite_engine.write_transaction(root, backups_dir, kind, note, planner, oodle=oodle,
                                          progress=progress, cancelled=cancelled, **tx)


apply = apply_centerice
build_slot = build_chunk


def undo_centerice(root, backups_dir=None, **kw):
    from . import paths, suite_engine
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    return suite_engine.undo_last(root, backups_dir, **kw)


def restore_centerice(root, backups_dir=None, **kw):
    from . import paths, suite_engine
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    return suite_engine.restore_stock(root, backups_dir, **kw)


def export_png(image, slot, folder):
    """Write the result PNG (full resolution) into an existing folder and return the path."""
    if not folder or not os.path.isdir(str(folder)):
        raise SuiteError('That folder is not there.', 'folder_missing')
    slot = normalize_slot(slot)
    path = os.path.join(str(folder), f'ice_centerlogo_{slot}_centerice.png')
    suite_common.write_atomic(path, image_png(image))
    return path


# --- importing pictures ------------------------------------------------------------------------------------------------
def load_image_file(path):
    """Load a picture chosen by the user (PNG/JPG/JPEG/BMP/TGA/DDS)."""
    path = os.fspath(path)
    if not os.path.isfile(path):
        raise SuiteError(f'The picture is not there: {path}.', 'missing')
    return suite_image.read_image_any(path)


def load_image_bytes(data):
    return suite_image.read_image_any(bytes(data))


def default_cache_dir():
    return centerice_net.cache_dir()


def fetch_image(link, *, cache_dir=None, cancelled=None):
    """Explicit Fetch action: download (or reuse the cache) and decode the fetched picture."""
    fetched = (centerice_net.fetch_link(link, cache_dir=cache_dir) if cancelled is None
               else centerice_net.fetch_link(link, cache_dir=cache_dir, cancelled=cancelled))
    try:
        image = suite_image.read_image_any(fetched['path'])
    except SuiteError:
        raise
    return {'image': image, 'path': fetched['path'], 'url': fetched['url'], 'source': fetched['source'],
            'cached': bool(fetched.get('cached')), 'credit': fetched.get('credit', CREDIT),
            'name': os.path.basename(fetched['path'])}


def verify_all(root, index, *, slots=None, oodle=None, progress=None, cancelled=None):
    """Read-only template check of the game's center-logo slots (stock decals)."""
    chosen = list(TEAM_SLOTS if slots is None else slots)
    items = []
    passed = 0
    _progress(progress, 'Checking center ice slots…', 0, len(chosen))
    for i, slot in enumerate(chosen):
        _check_cancel(cancelled)
        entry = {'slot': slot, 'label': slot_label(slot), 'ok': False, 'checked': False,
                 'summary': '', 'issues': [], 'problem': ''}
        try:
            stock = read_stock(root, index, slot, oodle=oodle)
            report = validate_template(stock['image']['rgba'], stock['image']['w'], stock['image']['h'])
            entry.update({'ok': bool(report['ok']), 'checked': True, 'summary': report['summary'],
                          'issues': list(report['issues'])})
            if report['ok']:
                passed += 1
        except Cancelled:
            raise
        except SuiteError as err:
            entry['problem'] = str(err)
            entry['summary'] = f'slot {slot}: {err}'
        items.append(entry)
        _progress(progress, 'Checking center ice slots…', i + 1, len(chosen))
    total = len(chosen)
    message = (f'{passed}/{total} slots match the template circle. The rest are only flagged for a look — teams '
               f'whose art has no blue circle are skipped, not failed. Nothing was written to the game.')
    return {'items': items, 'passed': passed, 'checked': sum(1 for x in items if x['checked']),
            'total': total, 'ok': passed == total and total > 0, 'message': message}
