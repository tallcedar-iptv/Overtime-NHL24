"""One jersey as a small 3D model for the Suite's Jerseys page: its cut, pants and socks, their colour sheets, and where the
game puts the name and the numbers. Read only, stdlib only.

`Service.get(key)` answers the preview server's jersey-3d/<key>.bin with one block of bytes (see `pack`). The key is the one of
the jersey's small picture. The colour sheets go out as the game holds them, block compressed, only put in reading order: the
page's graphics card unpacks them, so nothing is decoded here and one jersey takes a fraction of a second. One is read at a time,
an asker who left stops the reading, and the last ones read stay in memory up to MEMORY bytes, never on the disk.

Which model a make has follows Kits.cs of Sonku's Hockey Modding Suite, the lettering its KitStamp.cs: the kit's stamp file is a
list of places on the jersey's sheet. NHL 24's older kits have the same list as a hotspots file, without the angles; those are
then the ones nearly every stamp has (`TURNS`).
"""
import array
import hashlib
import json
import math
import re
import struct
import threading
from collections import OrderedDict

from . import suite_bc, suite_gen4b, suite_mesh, suite_texthumb, suite_texture
from .suite_common import Cancelled, OodleMissing, SuiteError

PLAYER = 'content/character/skater/player/'
JERSEY_MODEL = PLAYER + 'jersey/{make}/components/player_jersey_{make}_notuck_large_lod0_mesh'
MODELS = {'pant': PLAYER + 'pant/common/components/player_pant_common_looselong_mesh',
          'sock': PLAYER + 'sock/common/components/player_sock_common_notuck_mesh'}
MAKES = ('nineties', 'rbk', 'adidas')
KEY_NAME = re.compile(r'[0-9a-f]{16}')
SIDE = 1024                    # the longest side of a colour sheet that goes to the page
FORMATS = ('bc1', 'bc3', 'bc7')
MEMORY = 24 * 1024 * 1024      # of the jerseys kept
MAX_FILE = 16 * 1024 * 1024    # stored bytes of one model or list: real ones are far under 1 MB
MAGIC = b'OTJ1'
OFFERED = 64                   # jerseys held for offer()
LETTERS = ('name', 'number_back', 'number_arm_left', 'number_arm_right', 'number_front')
TURNS = {'number_arm_left': 270.0, 'number_arm_right': 90.0}
MSG_NONE = 'This jersey has no 3D view.'
MSG_CHANGED = "The game's files changed. Read the game's jerseys again."
MSG_READ = 'The game files of this jersey could not be read.'


class Busy(Exception):
    """Another jersey is being read."""


def _stop(gone):
    if gone is not None and gone():
        raise Cancelled()


def _read(index, item):
    """The bytes of one resource or data file of the index."""
    loc = item['loc']
    if int(loc['size']) > MAX_FILE:
        raise SuiteError(suite_mesh.DAMAGED, 'mesh_damaged')
    return bytes(suite_gen4b.ChunkBlocks.decode_or_raw(suite_gen4b.read_location(index, loc)))


def _chunk(index, guid, need, name=''):
    """The first copy of a chunk that has all `need` bytes."""
    problem = SuiteError(suite_mesh.DAMAGED, 'mesh_damaged')
    for loc, offset, _size in suite_texthumb._candidates(index, guid, name):
        if offset or int(loc['size']) > MAX_FILE:
            continue
        try:
            data = bytes(suite_gen4b.ChunkBlocks.decode_or_raw(suite_gen4b.read_location(index, loc)))
        except OodleMissing:
            raise
        except SuiteError as exc:
            problem = exc
            continue
        if len(data) >= need:
            return data
    raise problem


def read_model(index, name):
    """The drawn sections of one model's finest level."""
    item = (index.get('res') or {}).get(name)
    if item is None:
        raise SuiteError(MSG_NONE, 'mesh_missing')
    res, meta = _read(index, item), item.get('meta') or b''
    guid = suite_mesh.chunk_guid(res)
    chunk = _chunk(index, guid, suite_mesh.geometry_bytes(res), name) if guid else None
    parts = suite_mesh.read_level(res, chunk=chunk, meta=bytes.fromhex(meta) if isinstance(meta, str) else bytes(meta))
    if not parts:
        raise SuiteError(MSG_NONE, 'mesh_empty')
    return parts


def in_reading_order(data, w, h, block_bytes):
    """A tiled mip's blocks row by row from the top left, as a graphics card takes them."""
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    if len(data) != suite_bc.mip_bytes(w, h, block_bytes):
        raise SuiteError(suite_texthumb.DAMAGED, 'tex_size')
    across = suite_bc.round_up8(bw) * 8
    inner = [bx // 8 * 64 + suite_bc.morton_inner(bx, 0) for bx in range(bw)]
    down = [by // 8 * across + suite_bc.morton_inner(0, by) for by in range(bh)]
    words = array.array('Q', data)
    if block_bytes == 8:
        return array.array('Q', [words[y + x] for y in down for x in inner]).tobytes()
    return array.array('Q', [words[at] for y in down for x in inner for at in (2 * (y + x), 2 * (y + x) + 1)]).tobytes()


def read_sheet(root, index, slot, key, side=SIDE):
    """{'fmt', 'levels': [(w, h, bytes)]}: the colour sheet from the first mip that is at most `side` long, down to 4 pixels."""
    row = suite_texture.slot_row(root, index, slot, key)
    if row['fmt'] not in FORMATS:
        raise SuiteError(suite_texthumb.DAMAGED, 'thumb_format')
    block, sizes = row['block_bytes'], [(max(1, row['w'] >> m), max(1, row['h'] >> m)) for m in range(row['mips'])]
    first = next((m for m, (w, h) in enumerate(sizes) if max(w, h) <= side and not (w % 4 or h % 4)), None)
    if first is None:
        raise SuiteError(suite_texthumb.DAMAGED, 'tex_size')
    last = first
    while last + 1 < len(sizes) and not any(n % 4 for n in sizes[last + 1]):
        last += 1
    lengths = [suite_bc.mip_bytes(w, h, block) * row['slices'] for w, h in sizes]
    data = suite_texthumb._mip_data(root, index, row, sum(lengths[:first]), sum(lengths[first:last + 1]), None)
    levels, at = [], 0
    for m in range(first, last + 1):
        w, h = sizes[m]
        levels.append((w, h, in_reading_order(data[at:at + lengths[m] // row['slices']], w, h, block)))
        at += lengths[m]
    return {'fmt': row['fmt'], 'levels': levels}


# --- the name and the numbers ------------------------------------------------------------------------------------------
def parse_spots(data):
    """[{name, x, y, w, h, turn, fx, fy, dx, dy}] of the lettering that is on, from a stamp or hotspots file. x, y: the middle on
    the sheet, y down from the top; w, h: the box; fx, fy, dx, dy: the text's size and shift in the box."""
    block = re.search(r'<jersey>(.*?)</jersey>', bytes(data).decode('latin-1'), re.S)
    out = []
    for one in re.findall(r'<hotspot\s([^<>]*)/>', block.group(1) if block else '')[:64]:
        a = dict(re.findall(r'(\w+)="([^"]*)"', one))
        name = a.get('name')
        if name not in LETTERS or a.get('type', 'font') != 'font' or any(s['name'] == name for s in out):
            continue

        def num(field, other=0.0):
            try:
                value = float(a.get(field, other))
            except ValueError:
                return other
            return value if math.isfinite(value) else other
        w, h, turn = num('sx'), num('sy'), num('r', TURNS.get(name, 0.0))
        if not num('enable') or not (0 < w <= 1 and 0 < h <= 1):
            continue
        if name == 'number_front' and abs(turn % 360 - 180) > 90:
            turn += 180                         # the chest is the other way up on the sheet, and most kits write 0 all the same
        out.append({'name': name, 'x': num('tx'), 'y': 1 - num('ty'), 'w': w, 'h': h, 'turn': turn % 360,
                    'fx': num('fsx', 1.0) or 1.0, 'fy': num('fsy', 1.0) or 1.0, 'dx': num('ftx'), 'dy': num('fty')})
    return out


# --- one jersey --------------------------------------------------------------------------------------------------------
def pack(head, blobs):
    """MAGIC, u32 length of the JSON head, the head, then every blob from a multiple of 8. In the head a blob is its number in
    `blobs`, a list of [offset, length] counted from the first blob."""
    at, places = 0, []
    for blob in blobs:
        places.append([at, len(blob)])
        at += -(-len(blob) // 8) * 8
    text = json.dumps({**head, 'blobs': places}, separators=(',', ':')).encode()
    text += b' ' * (-len(text) % 8)
    return b''.join([MAGIC, struct.pack('<I', len(text)), text, *(b + bytes(-len(b) % 8) for b in blobs)])


def build(root, index, slot, key, *, models=None, gone=None):
    """The packed model of the jersey whose colour sheet is `slot`. Pants or socks that are not there, or cannot be read, are
    named in `missing`; without the jersey itself there is a SuiteError. models: a dict that keeps the read models."""
    folder, _, leaf = slot.rpartition('/')
    make = folder.split('/')[-2] if folder.count('/') > 1 else ''
    if make not in MAKES or not (leaf.startswith('jersey_') and leaf.endswith('_color')):
        raise SuiteError(MSG_NONE, 'jersey')
    name, res = leaf[len('jersey_'):-len('_color')], index.get('res') or {}
    models = {} if models is None else models
    head, blobs = {'parts': [], 'missing': [], 'letters': None}, []

    def add(blob):
        blobs.append(blob)
        return len(blobs) - 1

    def sheet(of):
        _stop(gone)
        got = read_sheet(root, index, of, key)
        return {'fmt': got['fmt'], 'levels': [[w, h, add(data)] for w, h, data in got['levels']]}

    for piece in ('jersey', 'pant', 'sock'):
        _stop(gone)
        model, colour = MODELS.get(piece) or JERSEY_MODEL.format(make=make), f'{folder}/{piece}_{name}_color'
        try:
            if colour not in res:
                raise SuiteError(MSG_NONE, 'sheet_missing')
            if model not in models:
                models[model] = [{'pos': p['pos'].tobytes(), 'nrm': p['nrm'].tobytes(), 'uv': p['uv'].tobytes(),
                                  'idx': p['idx'].tobytes()} for p in read_model(index, model)]
            picture = sheet(colour)
            head['parts'] += [{'piece': piece, 'sheet': picture, **{k: add(v) for k, v in part.items()}} for part in models[model]]
        except (OodleMissing, Cancelled):
            raise
        except SuiteError:
            if piece == 'jersey':
                raise
            head['missing'].append(piece)
    head['letters'] = _letters(index, folder, name, res, sheet)
    return pack(head, blobs)


def _letters(index, folder, name, res, sheet):
    """{'font': sheet, 'spots'}, or None for a jersey without a font or a list of places: a plain one is still worth showing."""
    font, ebx = f'{folder}/font_{name}_color', index.get('ebx') or {}
    places = next((ebx[n] for n in (f'{folder}/stamp_jersey_{name}', f'{folder}/hotspots_{name}') if n in ebx), None)
    if places is None or font not in res:
        return None
    try:
        spots = parse_spots(_read(index, places))
        return {'font': sheet(font), 'spots': spots} if spots else None
    except (OodleMissing, Cancelled):
        raise
    except SuiteError:
        return None


# --- what the preview server calls -------------------------------------------------------------------------------------
class Service:
    def __init__(self, memory=MEMORY):
        self._memory, self._source = memory, None
        self._one = threading.Lock()            # one jersey is read at a time
        self._lock = threading.Lock()
        self._kept = OrderedDict()              # (index key, slot) -> bytes, the last used at the end
        self._offered = OrderedDict()           # key -> what `lookup` would say, of jerseys that are on no list (offer)
        self._models = (None, {})               # index key -> the read models
        self._waiting = 0

    def set_source(self, lookup):
        """lookup(key) -> (root, index, colour sheet's name, index key) of a jersey the page lists, or None."""
        with self._lock:
            self._source = lookup

    def offer(self, found):
        """A key for a jersey that is on no list (the Roster card): get(key) answers it. `found`: as `lookup` answers."""
        root, _index, slot, index_key = found
        key = hashlib.sha1(f'{root}|{slot}|{index_key}'.encode('utf-8')).hexdigest()[:16]
        with self._lock:
            self._offered[key] = found
            self._offered.move_to_end(key)
            while len(self._offered) > OFFERED:
                self._offered.popitem(last=False)
        return key

    def source_of(self, key):
        """What `lookup` says of a key: (root, index, colour sheet's name, index key), or None."""
        if not KEY_NAME.fullmatch(str(key)):
            return None
        with self._lock:
            source, offered = self._source, self._offered.get(str(key))
        return offered or (source(str(key)) if source is not None else None)

    def clear(self):
        with self._lock:
            self._kept.clear()
            self._models = (None, {})

    def held(self):
        with self._lock:
            return sum(map(len, self._kept.values()))

    def get(self, key, gone=None):
        """The packed bytes. SuiteError with words for the player when there are none, Busy when others wait already, Cancelled
        when the asker left."""
        found = self.source_of(key)
        if not found:
            raise SuiteError(MSG_NONE, 'jersey')
        return self.get_found(found, gone)

    def get_found(self, found, gone=None):
        """get() for a jersey that is not on a list: `found` is what source_of answers."""
        with self._lock:
            if self._waiting >= 4:
                raise Busy()
            self._waiting += 1
        try:
            while not self._one.acquire(timeout=0.1):
                _stop(gone)
            try:
                _stop(gone)
                return self._make(*found, gone)
            finally:
                self._one.release()
        except (OSError, MemoryError, KeyError, TypeError, ValueError, IndexError, struct.error) as exc:
            raise SuiteError(MSG_READ, 'jersey_read') from exc
        finally:
            with self._lock:
                self._waiting -= 1

    def _make(self, root, index, slot, index_key, gone):
        if suite_gen4b.index_key(root) != index_key:
            raise SuiteError(MSG_CHANGED, 'changed')
        with self._lock:
            body = self._kept.get((index_key, slot))
            if body is not None:
                self._kept.move_to_end((index_key, slot))
                return body
            if self._models[0] != index_key:
                self._models = (index_key, {})
            models = self._models[1]
        body = build(root, index, slot, index_key, models=models, gone=gone)
        if suite_gen4b.index_key(root) != index_key:
            self.clear()
            raise SuiteError(MSG_CHANGED, 'changed')          # changed while reading: the pieces could be mixed up
        with self._lock:
            if len(body) <= self._memory:
                self._kept[index_key, slot] = body
                while sum(map(len, self._kept.values())) > self._memory:
                    self._kept.popitem(last=False)
        return body


SERVICE = Service()
set_source = SERVICE.set_source
clear = SERVICE.clear
get = SERVICE.get
