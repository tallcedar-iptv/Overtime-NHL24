"""TextureRes parsing, slot scanning/search and preview/export for the Centre Ice Suite port (read side).

Headless and stdlib only. PS4 mips use the tiled BC layout in suite_bc; DDS files stay linear in
suite_image. See formats-and-engine.md section 7.
"""
import os
import struct
from dataclasses import dataclass

from . import suite_bc, suite_common, suite_gen4b, suite_image
from .suite_common import Cancelled, OodleMissing, OODLE_NOT_FOUND_MESSAGE, SuiteError, SLOT_ROW_CAP, guid_le
from .suite_bc import mip_bytes

TEX_HEADER_MESSAGE = 'This texture is damaged (its header does not match its data): {slot}.'
BASE_COEFF_MESSAGE = 'This texture slot is a base colour sheet that stays stock: {slot}.'
LAYER_MESSAGE = 'That layer does not exist in this texture (it has {slices} layer(s)).'
NOTHING_MESSAGE = 'Nothing to write for {slot}.'
CONFLICT_MESSAGE = 'Two replacements change the same texture file in different ways: {slot}.'
PREVIEW_NOTE = 'Rough Overtime preview (downscaled).'
MSG_RESTORE_CHANGED = ('The game files changed after Overtime last wrote them, so the old picture cannot be put back from here. '
                       'Nothing was changed.')
PREVIEW_MAX_SIDE = 640
PREVIEW_SMALL_SIDE = 320
PREVIEW_PNG_CAP = 512 * 1024
PAYLOAD_CAP = 256 * 1024 * 1024


@dataclass
class TextureRes:
    width: int
    height: int
    slices: int
    mips: int
    chunk_guid: str
    format_byte: int
    block_bytes: int
    mip_sizes: list
    payload_size: int

    @classmethod
    def parse(cls, header, slot=''):
        """Parse the first 132 bytes of a TextureRes header (guid_le chunk GUID)."""
        header = bytes(header or b'')
        where = slot or 'unknown'
        if len(header) < 132:
            raise SuiteError(TEX_HEADER_MESSAGE.format(slot=where), 'tex_header')
        width, height, slices_raw = struct.unpack_from('<HHH', header, 22)
        slices = max(1, slices_raw)
        mips = header[30]
        format_byte = header[12]
        chunk_guid = guid_le(header[32:48])
        if not (1 <= width <= 8192 and 1 <= height <= 8192):
            raise SuiteError(TEX_HEADER_MESSAGE.format(slot=where), 'tex_header')
        if not (1 <= slices <= 64) or not (1 <= mips <= 15):
            raise SuiteError(TEX_HEADER_MESSAGE.format(slot=where), 'tex_header')
        mip_sizes = []
        for i in range(mips):
            mip_sizes.append(struct.unpack_from('<I', header, 48 + 4 * i)[0])
        payload_size = sum(mip_sizes)
        if payload_size > PAYLOAD_CAP:
            raise SuiteError(TEX_HEADER_MESSAGE.format(slot=where), 'tex_header')
        first = mip_sizes[0]
        if first == mip_bytes(width, height, 16):
            block_bytes = 16
        elif first == mip_bytes(width, height, 8):
            block_bytes = 8
        elif width * height > 0 and first * 16 == 16 * width * height:
            block_bytes = 16
        elif width * height > 0 and first * 16 == 8 * width * height:
            block_bytes = 8
        else:
            raise SuiteError(TEX_HEADER_MESSAGE.format(slot=where), 'tex_header')
        w, h = width, height
        for i in range(mips):
            expect = mip_bytes(max(1, w >> i), max(1, h >> i), block_bytes)
            if mip_sizes[i] != expect:
                raise SuiteError(TEX_HEADER_MESSAGE.format(slot=where), 'tex_header')
        return cls(width=width, height=height, slices=slices, mips=mips,
                   chunk_guid=chunk_guid, format_byte=format_byte, block_bytes=block_bytes,
                   mip_sizes=mip_sizes, payload_size=payload_size)


def format_of(format_byte, block_bytes):
    """Texture format name from header[12] and the deduced block size (Ps4Codec.Of)."""
    fb = int(format_byte)
    if int(block_bytes) == 8:
        return 'bc4' if fb == 62 else 'bc1'
    if int(block_bytes) == 16:
        if fb == 63:
            return 'bc5'
        if fb == 64:
            return 'bc6'
        if fb in (66, 67, 68):
            return 'bc7'
        return 'bc3'
    raise SuiteError('This texture is damaged (its header does not match its data): unknown.', 'tex_header')


def texture_offset(res, slice_index, mip):
    """Byte offset of one slice/mip inside the chunk payload (mip-major, slice-minor)."""
    s = int(slice_index)
    m = int(mip)
    return sum(res.mip_sizes[:m]) * res.slices + s * res.mip_sizes[m]


offset = texture_offset


def scan_note(skipped):
    """Slice note when some textures are Oodle-compressed and no Oodle library is set."""
    try:
        n = int((skipped or {}).get('oodle', 0))
    except (TypeError, ValueError):
        n = 0
    if n > 0:
        return f'{n} texture(s) could not be read because they are Oodle-compressed. {OODLE_NOT_FOUND_MESSAGE}'
    return ''


def _progress(progress, text, done=None, total=None):
    if progress is not None:
        try:
            progress(text, done, total)
        except TypeError:
            progress(text)


def _check_cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


def _slot_cap():
    return min(int(suite_common.SLOT_ROW_CAP), int(SLOT_ROW_CAP))


def _slot_cache_valid(data):
    if not isinstance(data, dict):
        return False
    rows = data.get('rows')
    skipped = data.get('skipped')
    if not isinstance(rows, list) or len(rows) > _slot_cap():
        return False
    if not isinstance(skipped, dict):
        return False
    for key in ('not_texture', 'damaged', 'oodle'):
        v = skipped.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            return False
    required = ('slot', 'kind', 'w', 'h', 'slices', 'mips', 'fmt', 'block_bytes', 'bytes',
                'chunk_guid', 'res_loc', 'index_key')
    ints = ('w', 'h', 'slices', 'mips', 'block_bytes', 'bytes')
    for row in rows:
        if not isinstance(row, dict):
            return False
        if any(k not in row for k in required):
            return False
        for k in ('slot', 'kind', 'fmt', 'chunk_guid', 'index_key'):
            if not isinstance(row.get(k), str):
                return False
        for k in ints:
            v = row.get(k)
            if not isinstance(v, int) or isinstance(v, bool):
                return False
        if not isinstance(row.get('res_loc'), dict):
            return False
    return True


def scan_slots(index, root, *, oodle=None, progress=None, cancelled=None, cache_dir=None):
    """List texture RES slots, skipping _mesh names and counting unreadable entries (never abort)."""
    root_abs = index.get('root') if isinstance(index, dict) and index.get('root') else os.path.abspath(str(root))
    key = suite_gen4b.index_key(root_abs)
    if cache_dir is None:
        try:
            from . import paths
            cache_dir = paths.app_path('cache', 'suite', 'slots')
        except Exception:
            cache_dir = ''
    cache_path = None
    oodle_avail = suite_gen4b._codec_available(suite_gen4b._codec(oodle))
    if cache_dir:
        cache_path = os.path.join(str(cache_dir), key + '.json.gz')
        loaded = suite_common.read_cache_json(cache_path, key=key, schema=1, validate=_slot_cache_valid)
        if loaded is not None:
            stale = False
            if 'oodle' in loaded and bool(loaded.get('oodle')) != oodle_avail:
                stale = True
            if loaded['skipped'].get('oodle', 0) > 0 and oodle_avail:
                stale = True
            if not stale:
                return {
                    'rows': loaded['rows'],
                    'skipped': dict(loaded['skipped']),
                }
    res_entries = list((index.get('res') or {}).items())
    total = len(res_entries)
    rows = []
    skipped = {'not_texture': 0, 'damaged': 0, 'oodle': 0}
    step = max(1, total // 100) if total else 1
    handles = suite_gen4b.CasHandles(root_abs)
    try:
        for i, (name, item) in enumerate(res_entries):
            _check_cancel(cancelled)
            if i == 0 or i % step == 0:
                _progress(progress, f'{i}/{total}', i, total)
            if str(name).lower().endswith('_mesh'):
                continue
            try:
                loc = item.get('loc') if isinstance(item, dict) else None
                if not isinstance(loc, dict):
                    skipped['damaged'] += 1
                    continue
                probe = suite_gen4b.ChunkBlocks.probe_prefix(root_abs, loc, 132, oodle=oodle,
                                                             handles=handles)
                kind = probe.get('kind')
                data = probe.get('data', b'')
                if kind == 'raw_after_bad_blocks':
                    skipped['damaged'] += 1
                    continue
                try:
                    res = TextureRes.parse(data[:132], slot=name)
                except SuiteError as exc:
                    if kind == 'raw_after_bad_blocks':
                        skipped['damaged'] += 1
                    elif exc.code == 'tex_header':
                        skipped['not_texture'] += 1
                    else:
                        skipped['damaged'] += 1
                    continue
                fmt = format_of(res.format_byte, res.block_bytes)
                rows.append({
                    'slot': name,
                    'kind': 'TextureArray' if res.slices > 1 else 'Texture',
                    'w': res.width,
                    'h': res.height,
                    'slices': res.slices,
                    'mips': res.mips,
                    'fmt': fmt,
                    'block_bytes': res.block_bytes,
                    'bytes': res.payload_size * res.slices,
                    'chunk_guid': res.chunk_guid,
                    'res_loc': dict(loc),
                    'index_key': key,
                })
            except OodleMissing:
                skipped['oodle'] += 1
                continue
            except Cancelled:
                raise
            except SuiteError:
                skipped['damaged'] += 1
                continue
            except Exception:
                skipped['damaged'] += 1
                continue
    finally:
        handles.close()
    _progress(progress, f'{total}/{total}', total, total)
    rows.sort(key=lambda r: r['slot'])
    if cache_path and len(rows) <= _slot_cap():
        payload = {'schema': 1, 'key': key, 'rows': rows, 'skipped': skipped, 'oodle': oodle_avail}
        try:
            os.makedirs(str(cache_dir), exist_ok=True)
            suite_common.write_cache_json(cache_path, payload)
        except SuiteError:
            pass
        except OSError:
            pass
    return {'rows': rows, 'skipped': skipped}


def _slot(query):
    return str(query or '').strip().lower()


def search_slots(rows, query, *, limit=400):
    """Filter slots by lower-cased token intersection (kind:..., trailing * prefix, substring)."""
    tokens = [t for t in str(query or '').lower().split() if t]
    matches = []
    for row in rows or []:
        slot = str(row.get('slot', ''))
        low = slot.lower()
        parts = [p for p in low.replace('/', '_').split('_') if p]
        ok = True
        for tok in tokens:
            if tok.startswith('kind:'):
                want = tok[5:]
                if str(row.get('kind', '')).lower() != want:
                    ok = False
                    break
            elif tok.endswith('*'):
                stem = tok[:-1]
                if not (any(p.startswith(stem) for p in parts) or low.startswith(stem)):
                    ok = False
                    break
            else:
                if tok not in low:
                    ok = False
                    break
        if ok:
            matches.append(row)
    total = len(matches)
    limit = max(1, int(limit))
    return {'rows': matches[:limit], 'truncated': total > limit, 'total': total}


def _select_chunk(entries, need, slot, bundle=None):
    """The texture's full pixels. The copy its own bundle names comes first: that is the one the game draws. A mod may
    change only that one and leave the chunk table at the original picture."""
    if bundle is not None:
        entries = sorted(entries, key=lambda e: e.get('kind') != 'bundle' or (e.get('ref') or {}).get('bundle_id') != bundle)
    for entry in entries:
        if entry.get('logical_offset') == 0 and len(entry.get('raw', b'')) == need:
            return bytes(entry['raw'])
    for entry in entries:
        if entry.get('logical_offset') == 0 and len(entry.get('raw', b'')) >= need:
            return bytes(entry['raw'][:need])
    raise SuiteError(f"The game's copy of this texture is not the size Overtime expected: {slot}.", 'tex_size')


def read_slot(root, index, slot, *, oodle=None, tocs=None):
    """Read a texture slot's RES header and full texture chunk."""
    slot = str(slot or '')
    if not slot:
        raise SuiteError('Pick a texture slot first.', 'slot')
    item = (index.get('res') or {}).get(slot)
    if not item:
        raise SuiteError('Pick a texture slot first.', 'slot')
    stored = suite_gen4b.read_location(index, item['loc'])
    raw = suite_gen4b.ChunkBlocks.decode_or_raw(stored, oodle)
    res = TextureRes.parse(raw[:132], slot=slot)
    fmt = format_of(res.format_byte, res.block_bytes)
    need = res.payload_size * res.slices
    entries = suite_gen4b.read_chunk_all(root, index, res.chunk_guid, oodle=oodle, tocs=tocs)
    chunk = _select_chunk(entries, need, slot, item.get('bundle_id'))
    return {'res': res, 'fmt': fmt, 'chunk': chunk, 'res_bytes': bytes(raw)}


def preview_mip(res, max_side=None):
    """Smallest mip whose long side still fills max_side; never a mip under 4 px or past the chain."""
    max_side = PREVIEW_MAX_SIDE if max_side is None else max_side
    mip = 0
    while mip + 1 < len(res.mip_sizes):
        w = res.width >> (mip + 1)
        h = res.height >> (mip + 1)
        if max(w, h) < max_side or min(w, h) < 4:
            break
        mip += 1
    return mip


def preview_png(root, index, slot, *, layer=0, solid=False, oodle=None, progress=None, cancelled=None):
    """Decode the smallest mip that still fills the preview and return {'png','w','h','note'} for the UI preview.
    solid: leave the fourth channel out (in a jersey's sheet without logos it is a map of the cloth, not see-through)."""
    _check_cancel(cancelled)
    try:
        layer_i = int(layer)
    except (TypeError, ValueError):
        layer_i = 0
    data = read_slot(root, index, slot, oodle=oodle)
    res = data['res']
    fmt = data['fmt']
    layer_i = max(0, min(layer_i, res.slices - 1))
    _progress(progress, 'Decoding texture…', 0, 1)
    mip = preview_mip(res)
    mw = max(1, res.width >> mip)
    mh = max(1, res.height >> mip)
    start = texture_offset(res, layer_i, mip)
    mip_data = data['chunk'][start:start + res.mip_sizes[mip]]
    if fmt == 'bc6':
        suite_bc.decode_image('bc6', mip_data, mw, mh)
    rgba = suite_bc.decode_image(fmt, mip_data, mw, mh)
    _check_cancel(cancelled)
    if solid:
        rgba = suite_image.solid(rgba)
    scaled, w2, h2 = suite_image.schematic_scale(rgba, mw, mh, PREVIEW_MAX_SIDE)
    png = suite_image.write_png(w2, h2, scaled)
    if len(png) > PREVIEW_PNG_CAP and max(w2, h2) > PREVIEW_SMALL_SIDE:
        scaled, w2, h2 = suite_image.schematic_scale(rgba, mw, mh, PREVIEW_SMALL_SIDE)
        png = suite_image.write_png(w2, h2, scaled)
    _progress(progress, 'Decoding texture…', 1, 1)
    return {'png': png, 'w': w2, 'h': h2, 'note': PREVIEW_NOTE, 'flat': suite_image.is_flat(scaled)}


def preview_data_url(root, index, slot, *, layer=0, oodle=None, progress=None, cancelled=None):
    """Preview PNG as a data URL for the browser image tag."""
    out = preview_png(root, index, slot, layer=layer, oodle=oodle, progress=progress, cancelled=cancelled)
    return {
        'url': suite_image.png_data_url(out['png']),
        'w': out['w'],
        'h': out['h'],
        'note': out['note'],
        'png': out['png'],
        'flat': out['flat'],
    }


def _leaf_name(slot):
    name = str(slot).replace('\\', '/').split('/')[-1]
    return name or 'texture'


def export_png(root, index, slot, folder, *, layer=None, oodle=None, progress=None, cancelled=None):
    """Write full-resolution mip0 PNG(s) into an existing folder; returns written paths."""
    if not folder or not os.path.isdir(str(folder)):
        raise SuiteError('That folder is not there.', 'folder_missing')
    _check_cancel(cancelled)
    data = read_slot(root, index, slot, oodle=oodle)
    res = data['res']
    fmt = data['fmt']
    if layer is not None and str(layer) != '':
        try:
            layers = [int(layer)]
        except (TypeError, ValueError):
            layers = [0]
        layers = [max(0, min(layers[0], res.slices - 1))]
    else:
        layers = list(range(res.slices))
    leaf = _leaf_name(slot)
    written = []
    for i, s in enumerate(layers):
        _check_cancel(cancelled)
        start = texture_offset(res, s, 0)
        mip_data = data['chunk'][start:start + res.mip_sizes[0]]
        if fmt == 'bc6':
            suite_bc.decode_image('bc6', mip_data, res.width, res.height)
        rgba = suite_bc.decode_image(fmt, mip_data, res.width, res.height)
        png = suite_image.write_png(res.width, res.height, rgba)
        if res.slices == 1 and layer is None:
            filename = leaf + '.png'
        else:
            filename = f'{leaf}_layer{s}.png'
        path = os.path.join(str(folder), filename)
        suite_common.write_atomic(path, png)
        written.append(path)
        _progress(progress, 'Exporting PNG…', i + 1, len(layers))
    return written


# --- replacement build side --------------------------------------------------------------------
def _layer_index(key, res, slot):
    """Convert a layer key (int or numeric string) to a valid slice index of res."""
    try:
        if isinstance(key, bool):
            raise ValueError('bool')
        idx = int(key)
    except (TypeError, ValueError):
        raise SuiteError(LAYER_MESSAGE.format(slices=res.slices), 'layer')
    if idx < 0 or idx >= res.slices:
        raise SuiteError(LAYER_MESSAGE.format(slices=res.slices), 'layer')
    return idx


def _as_path(path):
    if isinstance(path, os.PathLike):
        return os.fspath(path)
    return path


def _slot_header(root, index, slot, *, oodle=None):
    """Read one texture's RES header fresh enough to know its chunk GUID."""
    item = (index.get('res') or {}).get(slot)
    if not item:
        raise SuiteError('Pick a texture slot first.', 'slot')
    stored = suite_gen4b.read_location(index, item['loc'])
    raw = suite_gen4b.ChunkBlocks.decode_or_raw(stored, oodle)
    return TextureRes.parse(raw[:132], slot=slot)


def slot_row(root, index, slot, key, *, oodle=None):
    """One slot's row as scan_slots makes it, without a scan. `key`: the index's key."""
    res = _slot_header(root, index, slot, oodle=oodle)
    return {'slot': slot, 'kind': 'TextureArray' if res.slices > 1 else 'Texture', 'w': res.width, 'h': res.height,
            'slices': res.slices, 'mips': res.mips, 'fmt': format_of(res.format_byte, res.block_bytes),
            'block_bytes': res.block_bytes, 'bytes': res.payload_size * res.slices, 'chunk_guid': res.chunk_guid,
            'res_loc': dict(index['res'][slot]['loc']), 'index_key': key}


def _keeps_map(slot, fmt, stock, res, s, rgba):
    """True when a jersey's, pants' or socks' sheet without logos should keep the game's alpha, which is a map of the cloth and no
    see-through part: writing the picture the usual way moves it a little, or loses it."""
    if fmt not in ('bc3', 'bc7') or not slot.startswith('content/character/skater/league/') or not slot.endswith('_base_color'):
        return False
    new = rgba[3::4]
    if new.count(255) == len(new):
        return True
    at = texture_offset(res, s, 0)
    old = suite_bc.decode_image(fmt, stock[at:at + res.mip_sizes[0]], res.width, res.height)[3::4]
    near = bytes(suite_bc.region(a) for a in range(256))
    return new.translate(near) == old.translate(near)


def build_texture(root, index, slot, *, source=None, layers=None, layer=None, keep_alpha=False, oodle=None,
                  progress=None, cancelled=None):
    """Build one full replacement chunk (payload * slices) for a texture slot.

    Source + Layers are applied in one pass: edited slices = {0: source} when source is given,
    updated with each layers entry ({int: path} or numeric-string keys), plus {int(layer): source}
    when layer is given. Unedited slices keep the stock bytes. `keep_alpha`: only the colours come from the pictures;
    the alpha of every mip stays the game's (suite_bc.encode_keeping_alpha). A sheet without logos keeps
    it by itself when the picture has the same map of the cloth, or none (saved solid by a paint program): `_keeps_map`.
    """
    slot = str(slot or '')
    if slot.lower().endswith('_base_coeff'):
        raise SuiteError(BASE_COEFF_MESSAGE.format(slot=slot), 'base_coeff')
    _check_cancel(cancelled)
    data = read_slot(root, index, slot, oodle=oodle)
    res = data['res']
    fmt = data['fmt']
    stock = data['chunk']
    if not suite_bc.can_encode(fmt):
        message = suite_bc.ENCODE_REFUSAL.get(fmt, 'Overtime has no encoder for that texture format.')
        raise SuiteError(message, 'not_writable')

    source_path = _as_path(source) if source is not None else None
    edited = {}
    if source is not None:
        edited[0] = source_path
    if layer is not None:
        if source is None:
            raise SuiteError(NOTHING_MESSAGE.format(slot=slot), 'no_source')
        edited[_layer_index(layer, res, slot)] = source_path
    if layers is not None:
        if not isinstance(layers, dict):
            raise SuiteError(LAYER_MESSAGE.format(slices=res.slices), 'layer')
        for key, value in layers.items():
            edited[_layer_index(key, res, slot)] = _as_path(value)
    if not edited:
        raise SuiteError(NOTHING_MESSAGE.format(slot=slot), 'no_source')

    for path in edited.values():
        if not isinstance(path, str) or not os.path.isfile(path):
            raise SuiteError(f'The replacement picture is not there: {path}.', 'missing')

    images = {}
    for path in sorted(set(edited.values())):
        _check_cancel(cancelled)
        images[path] = suite_image.read_image(path)

    chunk = bytearray(stock)
    slices_sorted = sorted(edited.keys())
    total_steps = len(slices_sorted) * res.mips
    done = 0
    for s in slices_sorted:
        _check_cancel(cancelled)
        image = images[edited[s]]
        rgba = image['rgba']
        sw, sh = image['w'], image['h']
        if (sw, sh) != (res.width, res.height):
            rgba = suite_image.resize_smooth(rgba, sw, sh, res.width, res.height)
        keep = keep_alpha or _keeps_map(slot, fmt, stock, res, s, bytes(rgba))
        mip_rgba = rgba
        mw, mh = res.width, res.height
        for i in range(res.mips):
            _check_cancel(cancelled)
            at = texture_offset(res, s, i)
            if keep:
                encoded = suite_bc.encode_keeping_alpha(fmt, mip_rgba, stock[at:at + res.mip_sizes[i]], mw, mh)
            else:
                encoded = suite_bc.encode_image(fmt, mip_rgba, mw, mh)
            if len(encoded) != res.mip_sizes[i]:
                raise SuiteError(TEX_HEADER_MESSAGE.format(slot=slot), 'tex_header')
            chunk[at:at + len(encoded)] = encoded
            done += 1
            _progress(progress, 'Encoding texture…', done, total_steps)
            if i + 1 < res.mips:
                mip_rgba, mw, mh = suite_image.halve(mip_rgba, mw, mh)

    # Sanity: every edited slice's mip0 must decode from the built chunk.
    for s in slices_sorted:
        at = texture_offset(res, s, 0)
        mip0 = bytes(chunk[at:at + res.mip_sizes[0]])
        suite_bc.decode_image(fmt, mip0, res.width, res.height)
    return bytes(chunk)


def plan_textures(root, index, replacements, *, oodle=None, progress=None, cancelled=None):
    """Pure planner: builds every replacement chunk once and returns the suite_gen4b Plan dict."""
    _check_cancel(cancelled)
    by_guid = {}
    ordered = []
    slots = {}
    for slot, spec in replacements or []:
        _check_cancel(cancelled)
        if isinstance(spec, dict):
            source = spec.get('source')
            layers = spec.get('layers')
            layer = spec.get('layer')
            keep_alpha = bool(spec.get('keep_alpha'))
        else:
            source = spec
            layers = None
            layer = None
            keep_alpha = False
        if isinstance(source, os.PathLike):
            source = os.fspath(source)
        chunk_bytes = build_texture(root, index, slot, source=source, layers=layers, layer=layer,
                                    keep_alpha=keep_alpha, oodle=oodle, progress=progress, cancelled=cancelled)
        res = _slot_header(root, index, slot, oodle=oodle)
        guid = slots[slot] = res.chunk_guid
        if guid in by_guid:
            if by_guid[guid] != chunk_bytes:
                raise SuiteError(CONFLICT_MESSAGE.format(slot=slot), 'conflict')
            continue
        by_guid[guid] = chunk_bytes
        ordered.append((guid, chunk_bytes))
    return {**suite_gen4b.plan_chunks(root, index, ordered, oodle=oodle, progress=progress, cancelled=cancelled), 'slots': slots}


def apply_textures(root, backups_dir, index, replacements, *, oodle=None, progress=None,
                   cancelled=None, **tx):
    """Thin wrapper around suite_engine.write_transaction (the only writer; no write code here)."""
    from . import paths, suite_engine, suite_keep
    replacements = list(replacements or [])
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    kind = tx.pop('kind', 'textures')
    note = tx.pop('note', f'Replace {len(replacements)} texture(s)')

    def planner(ctx):
        plan = plan_textures(root, ctx.get('index', index), replacements, oodle=oodle,
                             progress=progress, cancelled=cancelled)
        suite_keep.note_same(tx.get('mod'), plan)
        return plan

    return suite_engine.write_transaction(root, backups_dir, kind, note, planner, oodle=oodle,
                                          progress=progress, cancelled=cancelled, **tx)


def can_write(slot, fmt):
    """Can a replacement be made for a texture of this name and format?"""
    return suite_bc.can_encode(fmt) and not str(slot).lower().endswith('_base_coeff')


def chunk_guid(root, index, slot, *, oodle=None):
    """The chunk a texture's picture is in."""
    return _slot_header(root, index, slot, oodle=oodle).chunk_guid


def restore_textures(root, backups_dir, slots, *, oodle=None, progress=None, cancelled=None, **tx):
    """Put back the pictures that were there before Overtime replaced them. `slots`: {slot: the undo entry of its first
    replacement (suite_keep.replaced)}. A write only adds to the `.cas` files, so the TOC copies of that entry's backup still
    lead to the old bytes, as long as nothing but Suite writes touched the files: that is checked. One write, with its Undo."""
    from . import suite_engine

    def planner(ctx):
        now = suite_engine.read_undo(root, backups_dir)
        if now['problem'] or not now['entries'] or not suite_engine.matches_after(root, now['entries'][-1])[0]:
            raise SuiteError(MSG_RESTORE_CHANGED, 'undo_conflict')
        since, chunks = suite_engine._package_since(root, backups_dir), []
        for slot, entry in slots.items():
            _check_cancel(cancelled)
            if float(entry.get('when') or 0) < since:
                raise SuiteError(suite_engine.MSG_UNDER_PACKAGE, 'undo_conflict')
            snap = suite_engine._snapshot_from_entry(backups_dir, entry)
            tocs = {}
            for toc in snap['tocs']:
                data = suite_engine._read_bytes(os.path.join(snap['dir'], *suite_common.norm_rel(toc['copy']).split('\\')))
                if suite_engine._sha256_bytes(data) != toc['sha256']:
                    raise suite_engine._damaged(f'the TOC copy {toc["copy"]} is damaged')
                if not suite_gen4b.is_layout_toc(data):
                    tocs[toc['rel']] = suite_gen4b.TocFile.load(data, toc['rel'])
            old = read_slot(root, ctx['index'], slot, oodle=oodle, tocs=tocs)
            chunks.append((old['res'].chunk_guid, old['chunk']))
        return suite_gen4b.plan_chunks(root, ctx['index'], chunks, oodle=oodle, progress=progress, cancelled=cancelled)

    n = len(slots)
    return suite_engine.write_transaction(root, backups_dir, 'textures', f'Put back {n} picture{"" if n == 1 else "s"}', planner,
                                          oodle=oodle, progress=progress, cancelled=cancelled, **tx)


# Convenience aliases for the tab layer.
search = search_slots
filter_slots = search_slots
