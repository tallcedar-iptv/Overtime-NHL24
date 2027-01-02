"""Small pictures of texture slots for the Textures page grid (read only, pure Python).

`thumb_png(root, index, row)` makes one PNG, longest side 160 (`LARGE` for a key with `-l` behind it), from the smallest mip that is at least that big. It
reads only that mip: the block headers before it are walked and nothing else is unpacked. The row (a `scan_slots`
row) already says the size, format and chunk, and the index already says where the chunk is, so no RES header and no
TOC is read again.

Decoding in Python is slow, so a block is reduced while it is decoded: a big mip gives 1 or 4 averaged samples per
block instead of 16 pixels. A sample is one int with four 32 bit lanes (red, green, blue times alpha, and alpha), so
adding samples adds all lanes at once and transparent pixels never bleed their colour into a logo's edge.

`Service` is what the preview server calls: a key -> row lookup given by the textures page, at most two decodes at a
time, and a size-limited disk cache in a folder per game index key. Until a lookup is set nothing happens.
Stdlib only; headless.
"""
import os
import re
import struct
import threading
import time

from . import paths, suite_bc, suite_gen4b, suite_image
from .suite_common import OodleMissing, SuiteError
from .suite_image import FLAT, is_flat

SIDE = 160
LARGE = 400                    # the Jerseys page's one big picture
TALL = 4                       # a picture more than this many times as high as wide is a strip
DECODE_SLOTS = 2               # decodes at once: Python runs one at a time anyway, and the app must stay quick
MAX_WAITING = 48               # askers waiting for a slot; more than this are answered "not now"
CACHE_LIMIT = 200 * 1024 * 1024
CACHE_FILES = 20_000           # ... and at most this many pictures
CHECK_EVERY = 1.0              # seconds between "did the game folder change" looks
KEY_NAME = re.compile(r'[0-9a-f]{16}(-l)?')
INDEX_KEY = re.compile(r'[0-9a-f]{8,64}')
FORMATS = ('bc1', 'bc3', 'bc4', 'bc5', 'bc7')
_PNG_END = b'IEND\xaeB`\x82'
_LANE = 0xFFFFFFFF
_G, _B, _A = 1 << 32, 1 << 64, 1 << 96
# the shades for the game's colours: layer 1 red, green, blue, then layer 2 ... Neighbours are far apart.
PAINT = (232, 128, 184, 88, 208, 152, 104, 240, 168, 120, 200, 72, 220, 140, 176)
DAMAGED = 'This texture cannot be shown as a small picture.'
# Where alpha means "see through": menu pictures, logos, lettering, ice markings and other decals. On the colour
# sheets of 3D models (mascots, gear, faces) the game keeps other data in it, and using it would leave most of the sheet
# empty.
SEE_THROUGH = re.compile(r'^ui/|logo|font|branding|decal|crest|centerice|hotspot', re.IGNORECASE)


# --- reading one mip ---------------------------------------------------------------------------------------------------
def _range_of(row, side=SIDE):
    """(start, length, mip, width, height): where the thumbnail's mip of layer 0 sits in the chunk. Of a very tall strip
    (scoreboard animations, the center line) only the top is used: all of it would be a line a few pixels wide."""
    fmt = row['fmt']
    if fmt not in FORMATS:
        raise SuiteError(DAMAGED, 'thumb_format')
    w, h, slices, mips = int(row['w']), int(row['h']), int(row['slices']), int(row['mips'])
    if not (1 <= w <= 8192 and 1 <= h <= 8192 and 1 <= slices <= 64 and 1 <= mips <= 15):
        raise SuiteError(DAMAGED, 'tex_header')
    block = suite_bc.BLOCK_BYTES[fmt]
    shown = 2 * w if h > TALL * w else h
    start, mip = 0, 0
    while mip + 1 < mips:
        nw, nh = w >> (mip + 1), h >> (mip + 1)
        if max(nw, shown >> (mip + 1)) < side or min(nw, nh) < 4:
            break
        start += suite_bc.mip_bytes(max(1, w >> mip), max(1, h >> mip), block) * slices
        mip += 1
    mw, mh = max(1, w >> mip), max(1, h >> mip)
    mh = max(1, min(mh, shown >> mip))
    return start, suite_bc.mip_bytes(mw, mh, block), mip, mw, mh       # rows of blocks are stored top to bottom


def _candidates(index, guid, slot=''):
    """[(location, logical_offset, logical_size)] of every copy of a chunk: a whole copy in the texture's own bundle (the
    one the game draws; a mod may change only that one), then the chunk tables', then the other bundles', whole first."""
    own = ((index.get('res') or {}).get(slot) or {}).get('bundle_id')
    bundled = sorted(index.get('chunks', {}).get(guid, []), key=lambda r: r.get('logical_offset', 0) != 0)
    first = [r for r in bundled if own and r.get('bundle_id') == own and not r.get('logical_offset', 0)]

    def spot(ref):
        return ref['loc'], int(ref.get('logical_offset', 0)), int(ref.get('logical_size', 0))
    return [spot(r) for r in first] + [(ref, 0, 0) for ref in index.get('toc_refs', {}).get(guid, [])] \
        + [spot(r) for r in bundled if r not in first]


def _block_head(head):
    raw_size = struct.unpack_from('>I', head)[0] & 0xFFFFFF
    stored = ((head[5] & 0x0F) << 16) | struct.unpack_from('>H', head, 6)[0]
    return raw_size, head[4], stored


def _read_range(read, total, start, length, oodle):
    """Bytes [start, start+length) of one stored chunk copy. Blocks before the range are skipped by their headers."""
    head = read(0, 8)
    if not suite_gen4b.ChunkBlocks.plausible_block_header(head, 0, size=total):
        data = read(start, length) if start + length <= total else b''
        if len(data) != length:
            raise SuiteError(DAMAGED, 'tex_size')
        return data
    out = bytearray()
    pos = raw_at = 0
    end = start + length
    while raw_at < end:
        head = read(pos, 8)
        if len(head) != 8:
            raise SuiteError(DAMAGED, 'tex_size')
        raw_size, typ, stored = _block_head(head)
        if not (1 <= raw_size <= 0xFFFFF) or pos + 8 + stored > total:
            raise SuiteError(DAMAGED, 'block_size')
        if raw_at + raw_size > start:
            payload = read(pos + 8, stored)
            if len(payload) != stored:
                raise SuiteError(DAMAGED, 'tex_size')
            raw = suite_gen4b._decode_block_at(head + payload, 0, oodle)[3]
            out += raw[max(0, start - raw_at):end - raw_at]
        raw_at += raw_size
        pos += 8 + stored
    return bytes(out)


def _copy_start(read, total, logical_offset, logical_size, need):
    """Where a bundle copy with a logical offset begins: 0 for a whole copy, the offset for a tail-only copy."""
    head = read(0, 8)
    if not suite_gen4b.ChunkBlocks.plausible_block_header(head, 0, size=total):
        held = total
    else:
        pos = held = 0
        while pos + 8 <= total:
            raw_size, _typ, stored = _block_head(read(pos, 8))
            held += raw_size
            pos += 8 + stored
    if held >= need:
        return 0
    if held == logical_size and logical_offset + held == need:
        return logical_offset
    raise SuiteError(DAMAGED, 'tex_size')


def _mip_data(root, index, row, start, length, oodle):
    """The mip's bytes from the first copy of the chunk that holds them."""
    need = sum(suite_bc.mip_bytes(max(1, row['w'] >> m), max(1, row['h'] >> m), suite_bc.BLOCK_BYTES[row['fmt']])
               for m in range(row['mips'])) * row['slices']
    problem = SuiteError(DAMAGED, 'tex_missing')
    with suite_gen4b.CasHandles(root) as handles:
        for loc, lo, ls in _candidates(index, row['chunk_guid'], row.get('slot', '')):
            try:
                _rel, path = handles.path_for(loc)
                offset, total = int(loc['offset']), int(loc['size'])

                def read(at, n):
                    return handles.read_path(path, offset + at, min(n, total - at))

                base = _copy_start(read, total, lo, ls, need) if lo else 0
                if start < base:
                    continue
                return _read_range(read, total, start - base, length, oodle)
            except OodleMissing:
                raise
            except SuiteError as exc:
                problem = exc
            except (OSError, ValueError, KeyError, TypeError, struct.error):
                problem = SuiteError(DAMAGED, 'tex_read')
    raise problem


# --- decoding into samples ---------------------------------------------------------------------------------------------
def _colours(block, at, four):
    """The four BC1 colours of the block as lane ints with alpha 1 (0 for the transparent one)."""
    c0, c1 = block[at] | block[at + 1] << 8, block[at + 2] | block[at + 3] << 8
    r0, g0, b0 = suite_bc._expand565(c0)
    r1, g1, b1 = suite_bc._expand565(c1)
    a = r0 + g0 * _G + b0 * _B + _A
    b = r1 + g1 * _G + b1 * _B + _A
    if four or c0 > c1:
        return (a, b,
                (2 * r0 + r1) // 3 + (2 * g0 + g1) // 3 * _G + (2 * b0 + b1) // 3 * _B + _A,
                (r0 + 2 * r1) // 3 + (g0 + 2 * g1) // 3 * _G + (b0 + 2 * b1) // 3 * _B + _A)
    return a, b, (r0 + r1) // 2 + (g0 + g1) // 2 * _G + (b0 + b1) // 2 * _B + _A, 0


def _alphas(block, at):
    """The 16 values of one BC4 style block."""
    pal = suite_bc._alpha_palette(block[at], block[at + 1])
    bits = int.from_bytes(block[at + 2:at + 8], 'little')
    return [pal[bits >> s & 7] for s in range(0, 48, 3)]


def _px_bc1(block, opaque):
    pal = _colours(block, 0, False)
    bits = int.from_bytes(block[4:8], 'little')
    if opaque:
        return [(pal[bits >> s & 3] or _A) * 255 for s in range(0, 32, 2)]
    return [pal[bits >> s & 3] * 255 for s in range(0, 32, 2)]


def _px_bc3(block, opaque):
    pal = _colours(block, 8, True)
    bits = int.from_bytes(block[12:16], 'little')
    if opaque:
        return [pal[bits >> s & 3] * 255 for s in range(0, 32, 2)]
    return [pal[bits >> s & 3] * a for a, s in zip(_alphas(block, 0), range(0, 32, 2))]


def _px_bc4(block, opaque):
    one = 1 + _G + _B
    return [(v * one + _A) * 255 for v in _alphas(block, 0)]


def _px_bc5(block, opaque):
    blue = 255 * _B + _A
    return [(r + g * _G + blue) * 255 for r, g in zip(_alphas(block, 0), _alphas(block, 8))]


def _px_bc7(block, opaque):
    px = suite_bc._decode_bc7_block(block)
    if opaque:
        return [(r + g * _G + b * _B + _A) * 255 for r, g, b, _a in px]
    return [(r + g * _G + b * _B + _A) * a for r, g, b, a in px]


_PIXELS = {'bc1': _px_bc1, 'bc3': _px_bc3, 'bc4': _px_bc4, 'bc5': _px_bc5, 'bc7': _px_bc7}


def _bc7_mode6(block, per_side):
    """Samples of a mode 6 BC7 block (the common one) without the general decoder; None for the other modes."""
    bits = int.from_bytes(block, 'little')
    if bits & 127 != 64:
        return None
    p0, p1 = bits >> 63 & 1, bits >> 64 & 1
    e = [((bits >> s & 127) << 1) | (p1 if i & 1 else p0) for i, s in enumerate(range(7, 63, 7))]
    # pixel 0 has a 3 bit index, the rest 4 bits: shift the tail up by one so every index is 4 bits
    idx = bits >> 65
    idx = (idx & 7) | (idx >> 3 << 4)
    weights = suite_bc.WEIGHTS4
    w = [weights[idx >> s & 15] for s in range(0, 64, 4)]
    if per_side == 1:
        sums, k = [sum(w)], 16
    else:
        sums = [w[0] + w[1] + w[4] + w[5], w[2] + w[3] + w[6] + w[7],
                w[8] + w[9] + w[12] + w[13], w[10] + w[11] + w[14] + w[15]]
        k = 4
    out = []
    for s in sums:
        t = (s + k // 2) // k
        r, g, b, a = (((64 - t) * e[c] + t * e[c + 1] + 32) >> 6 for c in (0, 2, 4, 6))
        out.append((r + g * _G + b * _B + _A) * a * k)
    return tuple(out)


def _samples(fmt, block, per_side, opaque):
    """per_side x per_side samples of one block, each the sum of (4 / per_side) squared pixels."""
    if fmt == 'bc7' and per_side < 4 and not opaque:
        fast = _bc7_mode6(block, per_side)
        if fast is not None:
            return fast
    px = _PIXELS[fmt](block, opaque)
    if per_side == 4:
        return tuple(px)
    if per_side == 1:
        return (sum(px),)
    return (px[0] + px[1] + px[4] + px[5], px[2] + px[3] + px[6] + px[7],
            px[8] + px[9] + px[12] + px[13], px[10] + px[11] + px[14] + px[15])


def _sample_rows(fmt, data, w, h, opaque, side=SIDE):
    """(rows of samples, pixels per sample) for a tiled mip: about `side` to 2 x `side` samples along the long side."""
    block_bytes = suite_bc.BLOCK_BYTES[fmt]
    long_side = max(w, h)
    per_side = 1 if long_side >= 4 * side else 2 if long_side >= 2 * side else 4
    bw, bh = (w + 3) // 4, (h + 3) // 4
    step = max(1, long_side // 4 // side) if per_side == 1 else 1
    across = (suite_bc.round_up8(bw) // 8) * 64
    inner_x = [bx // 8 * 64 + suite_bc.morton_inner(bx, 0) for bx in range(0, bw, step)]
    seen = {}
    rows = []
    wide = max(1, -(-w * per_side // (4 * step)))
    high = max(1, -(-h * per_side // (4 * step)))
    for by in range(0, bh, step):
        row_at = by // 8 * across + suite_bc.morton_inner(0, by)
        got = []
        for x in inner_x:
            at = (row_at + x) * block_bytes
            block = data[at:at + block_bytes]
            found = seen.get(block)
            if found is None:
                if len(block) != block_bytes:
                    raise SuiteError(DAMAGED, 'tex_size')
                found = seen[block] = _samples(fmt, block, per_side, opaque)
            got.append(found)
        for line in range(per_side):
            flat = [s for cell in got for s in cell[line * per_side:(line + 1) * per_side]]
            rows.append(flat[:wide])
    return rows[:high], (4 // per_side) ** 2


def _shrink(rows, weight, side=SIDE):
    """Box-average the sample rows to at most `side` on the long side; returns (rgba, w, h, biggest alpha)."""
    sw, sh = len(rows[0]), len(rows)
    if max(sw, sh) <= side:
        dw, dh = sw, sh
    elif sw >= sh:
        dw, dh = side, max(1, round(sh * side / sw))
    else:
        dw, dh = max(1, round(sw * side / sh)), side
    xs = [(x * sw // dw, max(x * sw // dw + 1, (x + 1) * sw // dw)) for x in range(dw)]
    out = bytearray(dw * dh * 4)
    o = top = 0
    for y in range(dh):
        y0 = y * sh // dh
        y1 = max(y0 + 1, (y + 1) * sh // dh)
        line = rows[y0] if y1 - y0 == 1 else list(map(sum, zip(*rows[y0:y1])))
        for x0, x1 in xs:
            v = line[x0] if x1 - x0 == 1 else sum(line[x0:x1])
            a = v >> 96
            if a:
                alpha = (a + (y1 - y0) * (x1 - x0) * weight // 2) // ((y1 - y0) * (x1 - x0) * weight)
                half = a >> 1
                out[o] = ((v & _LANE) + half) // a
                out[o + 1] = ((v >> 32 & _LANE) + half) // a
                out[o + 2] = ((v >> 64 & _LANE) + half) // a
                out[o + 3] = alpha
                if alpha > top:
                    top = alpha
            o += 4
    return out, dw, dh, top


def _picture(fmt, data, w, h, see_through=True, side=SIDE):
    """(rgba, w, h) of a tiled mip. Without see_through alpha is ignored, unless the picture is one flat colour then
    (a white icon, a tinted mark on the ice). One whose alpha is empty everywhere is shown without it, so it is never a
    blank tile."""
    has_alpha = fmt in ('bc1', 'bc3', 'bc7')
    out, dw, dh, top = _shrink(*_sample_rows(fmt, data, w, h, not see_through, side), side)
    if has_alpha and ((top < 8) if see_through else is_flat(out)):
        other, _w, _h, top = _shrink(*_sample_rows(fmt, data, w, h, see_through, side), side)
        if see_through or (top >= 8 and not is_flat(other)):
            out = other
    return out, dw, dh


def render(fmt, data, w, h, see_through=True):
    """(png, w, h) of a tiled mip: see _picture."""
    out, dw, dh = _picture(fmt, data, w, h, see_through)
    return suite_image.write_png(dw, dh, out), dw, dh


def _painted(size, layers, cut):
    """A picture put together from paint layers: every colour channel of a layer says where one of the game's colours
    goes. Those colours are not in the files, so each gets its own shade of grey. None when the layers are empty."""
    count = size[0] * size[1]
    shade, cover = [0] * count, [0] * count
    greys = iter(PAINT)
    for rgba in layers:
        for c in range(3):
            grey, plane = next(greys, PAINT[-1]), rgba[c::4]
            if max(plane) > FLAT:
                shade = [s + grey * v for s, v in zip(shade, plane)]
                cover = [t + v for t, v in zip(cover, plane)]
    if not any(cover):
        return None
    out = bytearray(b'\xff') * (count * 4)
    out[0::4] = out[1::4] = out[2::4] = bytes(s // max(255, t) for s, t in zip(shade, cover))
    if cut is not None:
        out[3::4] = cut[0::4]
    return None if is_flat(out) else out


def thumb_png(root, index, row, *, parts=None, oodle=None, side=SIDE):
    """The PNG bytes of one slot's thumbnail (layer 0 of an array). Raises SuiteError when it cannot be made.

    parts(row) -> (paint layer rows, cut-out row or None) is asked only for a picture that is one flat colour: the game
    keeps many crests and custom designs as a plain black file and paints them with the layers beside it."""
    def picture(one, see_through):
        start, length, _mip, w, h = _range_of(one, side)
        return _picture(one['fmt'], _mip_data(root, index, one, start, length, oodle), w, h, see_through, side)

    try:
        out, w, h = picture(row, bool(SEE_THROUGH.search(row['slot'])))
        if parts is not None and is_flat(out):
            layer_rows, cut_row = parts(row)
            layers = [picture(one, False) for one in layer_rows]
            if layers:
                size = layers[0][1:]
                cut = picture(cut_row, False) if cut_row is not None else None
                made = _painted(size, [p[0] for p in layers if p[1:] == size], cut[0] if cut and cut[1:] == size else None)
                if made is not None:
                    out, (w, h) = made, size
        return suite_image.write_png(w, h, out)
    except SuiteError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, struct.error) as exc:
        raise SuiteError(DAMAGED, 'thumb_damaged') from exc


# --- disk cache --------------------------------------------------------------------------------------------------------
class DiskCache:
    """<folder>/<index key>/<slot key>.png, the oldest used removed first once over the size or count limit."""

    def __init__(self, folder, limit=CACHE_LIMIT, files=CACHE_FILES):
        self.folder, self.limit, self.files = folder, int(limit), int(files)
        self._lock = threading.Lock()
        self._bytes = self._count = None

    def path(self, index_key, key):
        return os.path.join(self.folder, index_key, key + '.png')

    def get(self, index_key, key):
        path = self.path(index_key, key)
        try:
            with open(path, 'rb') as f:
                body = f.read()
        except OSError:
            return None
        if not (body.startswith(suite_image.PNG_SIG) and body.endswith(_PNG_END)):
            return None
        try:
            os.utime(path)
        except OSError:
            pass
        return body

    def put(self, index_key, key, body):
        path = self.path(index_key, key)
        tmp = f'{path}.{os.getpid()}-{threading.get_ident()}.tmp'
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, 'wb') as f:
                f.write(body)
            os.replace(tmp, path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return
        with self._lock:
            if self._bytes is not None:
                self._bytes += len(body)
                self._count += 1
            if self._bytes is None or self._bytes > self.limit or self._count > self.files:
                self._prune_locked()

    def _prune_locked(self):
        found = []
        try:
            folders = [e for e in os.scandir(self.folder) if e.is_dir(follow_symlinks=False)
                       and INDEX_KEY.fullmatch(e.name)]
        except OSError:
            folders = []
        for folder in folders:
            try:
                for e in os.scandir(folder.path):
                    st = e.stat(follow_symlinks=False)
                    if e.name.endswith('.png'):
                        found.append((st.st_mtime_ns, st.st_size, e.path))
                    elif e.name.endswith('.tmp') and time.time() - st.st_mtime > 60:
                        os.remove(e.path)           # left by an exit in the middle of a write
            except OSError:
                continue
        total, count = sum(f[1] for f in found), len(found)
        if total > self.limit or count > self.files:
            for _mtime, size, path in sorted(found):
                if total <= self.limit * 0.8 and count <= self.files * 0.8:
                    break
                try:
                    os.remove(path)
                except OSError:
                    continue
                total, count = total - size, count - 1
            for folder in folders:
                try:
                    os.rmdir(folder.path)           # only an emptied one goes
                except OSError:
                    pass
        self._bytes, self._count = total, count


# --- what the preview server calls -------------------------------------------------------------------------------------
class Busy(Exception):
    """Too many thumbnails are waiting."""


class Service:
    def __init__(self, cache_dir=None, limit=CACHE_LIMIT, slots=DECODE_SLOTS, waiting=MAX_WAITING):
        self._cache_dir, self._limit = cache_dir, limit
        self._cache = None
        self._source = None
        self._slots = threading.BoundedSemaphore(slots)
        self._lock = threading.Lock()
        self._waiting, self._max_waiting = 0, waiting
        self._failed = set()                  # (index key, key) of textures that cannot be shown
        self._keys = {}                       # root -> (looked at, index key)
        self._check_lock = threading.Lock()

    def set_source(self, lookup):
        """lookup(key) -> (root, index, row, parts) for a slot the page lists, else None (parts: see thumb_png, may be
        left out). None turns thumbnails off."""
        with self._lock:
            self._source = lookup
            self._failed.clear()

    def cache(self):
        with self._lock:
            if self._cache is None:
                folder = self._cache_dir or paths.app_path(paths.CACHE, 'suite', 'thumbs2')    # 'thumbs' (to 0.2.1) holds originals of modded pictures
                self._cache = DiskCache(folder, self._limit)
            return self._cache

    def _game_key(self, root, since):
        """The game folder's index key as seen at `since` or later (else looked at again)."""
        with self._check_lock:
            seen = self._keys.get(root)
            if seen is None or seen[0] < since:
                at = time.monotonic()
                seen = self._keys[root] = (at, suite_gen4b.index_key(root))
            return seen[1]

    def get(self, key, gone=None):
        """PNG bytes for a key, or None when it cannot be made or the asker has left. Raises Busy when full."""
        key = str(key)
        source = self._source
        if source is None or not KEY_NAME.fullmatch(key):
            return None
        try:
            found = source(key[:16])
            if not found:
                return None
            root, index, row, parts = found if len(found) == 4 else (*found, None)
            index_key = str(row['index_key'])
        except Exception:  # noqa: BLE001 (the lookup is the page's state: a change mid-call is a 404)
            return None
        if not INDEX_KEY.fullmatch(index_key):
            return None
        cache = self.cache()
        body = cache.get(index_key, key)
        if body is not None:
            return body
        if (index_key, key) in self._failed or not self._wait_for_slot(gone):
            return None
        try:
            return self._make(cache, key, index_key, root, index, row, parts)
        finally:
            self._slots.release()

    def _wait_for_slot(self, gone):
        if self._slots.acquire(blocking=False):
            return True
        with self._lock:
            if self._waiting >= self._max_waiting:
                raise Busy()
            self._waiting += 1
        try:
            while not (gone and gone()):
                if self._slots.acquire(timeout=0.1):
                    if gone and gone():
                        self._slots.release()
                        return False
                    return True
            return False
        finally:
            with self._lock:
                self._waiting -= 1

    def _make(self, cache, key, index_key, root, index, row, parts):
        body = cache.get(index_key, key)            # another ask may have made it while this one waited
        if body is not None:
            return body
        try:
            if self._game_key(root, time.monotonic() - CHECK_EVERY) != index_key:
                return None                          # the list is from before the game files changed
            body = thumb_png(root, index, row, parts=parts, side=LARGE if key.endswith('-l') else SIDE)
            read_done = time.monotonic()
            if self._game_key(root, read_done) != index_key:
                return None                          # changed while reading: the picture could be mixed up
        except OodleMissing:
            return None                              # the library can turn up later
        except SuiteError as exc:
            if exc.code not in ('tex_read', 'cas_missing', 'oodle_load'):     # not a passing file problem
                with self._lock:
                    if len(self._failed) >= 10_000:
                        self._failed.clear()
                    self._failed.add((index_key, key))
            return None
        except (OSError, MemoryError):
            return None
        cache.put(index_key, key, body)
        return body


SERVICE = Service()
set_source = SERVICE.set_source
get = SERVICE.get
