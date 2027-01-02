"""Legacy file index engine for the Suite tab: index scan/read, pure plan_legacy and thin replace_legacy.

Legacy files live in data chunks described by 56-byte records inside a legacy index chunk. Everything here is
stdlib-only and headless; the planner never writes (suite_engine.write_transaction is the only writer).
Credit: Centre Ice Mods for the legacy file layout.
"""
import hashlib
import os
import struct

from . import suite_common, suite_gen4b
from .suite_common import (
    Cancelled, OodleMissing, OODLE_MISSING_MESSAGE, SuiteError, guid_le, guid_le_bytes,
)
from .suite_gen4b import ChunkBlocks, Manifest, TocFile, walk_bundle_record, TOC_CHANGED_MESSAGE

LEGACY_INDEX_MAX = 4_000_000
MAX_CANDIDATES = 400
MAX_STORED_READ = 64 * 1024 * 1024
MAX_FILES = 64
MSG_LAYOUT = "The game's file layout for this change is not one Overtime can rebuild safely; nothing was changed."
MSG_LEGACY_DAMAGED = "The game's legacy file index is damaged; nothing was changed."
MSG_READBACK = suite_gen4b.READBACK_MESSAGE
MSG_CONFLICT = 'Two replacements change the same legacy chunk in different ways.'


def _cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


def _progress(progress, text, done=None, total=None):
    if progress is not None:
        progress(text, done, total)


def _sha1(data):
    return hashlib.sha1(bytes(data)).digest()


def _sha256(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def marker_bytes(guid, size):
    """The 16-byte GUID marker preceded by the i64 LE chunk length (M1: guid_le_bytes, not TOC bytes)."""
    return struct.pack('<q', int(size)) + guid_le_bytes(guid)


# --- record parsing ---------------------------------------------------------------------------------------------------
def _name_at(raw, off):
    n = len(raw)
    if off < 0 or off >= n:
        return None
    end = raw.find(b'\x00', off)
    if end < 0:
        return None
    try:
        name = raw[off:end].decode('ascii')
    except UnicodeDecodeError:
        return None
    if not (3 <= len(name) <= 260):
        return None
    if any(not (' ' <= ch <= '~') for ch in name):
        return None
    if '/' not in name:
        return None
    return name


def _try_record(raw, i, allowed_guids=None):
    if i + 56 > len(raw):
        return None
    try:
        name_off, stored_start, stored_end, raw_off, raw_size = struct.unpack_from('<qqqqq', raw, i)
    except struct.error:
        return None
    if not (0 < name_off < len(raw)):
        return None
    if stored_start < 0 or stored_start > stored_end or stored_end > (1 << 32):
        return None
    if raw_off < 0:
        return None
    if not (0 < raw_size <= (1 << 32)):
        return None
    name = _name_at(raw, name_off)
    if name is None:
        return None
    try:
        guid = guid_le(raw[i + 40:i + 56])
    except SuiteError:
        return None
    if allowed_guids is not None and guid not in allowed_guids:
        return None
    return {
        'name': name,
        'stored_start': int(stored_start),
        'stored_end': int(stored_end),
        'raw_offset': int(raw_off),
        'raw_size': int(raw_size),
        'guid': guid,
        'offset': int(i),
        'name_offset': int(name_off),
    }


def _parse_records(raw, allowed_guids=None):
    raw = bytes(raw)
    out = []
    i = 0
    n = len(raw)
    while i + 56 <= n:
        rec = _try_record(raw, i, allowed_guids)
        if rec is not None:
            out.append(rec)
            i += 52
        i += 4
    return out


def _allowed_guids(index, fresh_tocs):
    allowed = set()
    if isinstance(index, dict):
        allowed |= set((index.get('chunks') or {}).keys())
        allowed |= set((index.get('toc_refs') or {}).keys())
    for toc in (fresh_tocs or {}).values():
        try:
            for entry in toc.entries():
                allowed.add(entry['guid'])
        except SuiteError:
            continue
    return allowed


# --- fresh TOC and chunk reference resolution -------------------------------------------------------------------------
def _load_fresh_tocs(root_abs):
    tocs, _raws = suite_gen4b._parse_fresh_tocs(root_abs)
    return tocs


def _normalize_tocs(root_abs, fresh_tocs):
    if fresh_tocs is None:
        return _load_fresh_tocs(root_abs)
    if isinstance(fresh_tocs, dict):
        out = {}
        for rel, toc in fresh_tocs.items():
            out[rel] = toc
        return out
    return {toc.path: toc for toc in fresh_tocs}


def _read_stored(root_abs, res):
    loc = res['loc']
    cas_r = suite_gen4b.cas_rel(root_abs, loc['patch'], loc['catalog'], loc['cas'])
    data = suite_gen4b._read_cas_strict(root_abs, cas_r, loc['offset'], loc['size'])
    return data, cas_r


def _resolve_guid_refs(root_abs, index, fresh_tocs, guid, verify_cached=False):
    """Resolve a chunk GUID fresh from TOC entries, else bundle refs re-walked fresh from the TOC."""
    guid = suite_gen4b._canon_guid(guid)
    refs = []
    seen = set()
    for rel in sorted(fresh_tocs.keys()):
        toc = fresh_tocs[rel]
        for entry in toc.entries():
            if entry['guid'] != guid:
                continue
            key = (rel, entry['loc_pos'])
            if key in seen:
                continue
            seen.add(key)
            refs.append({'toc': rel, 'loc_pos': entry['loc_pos'], 'entry': entry})
    if refs:
        e = refs[0]['entry']
        return {
            'kind': 'toc', 'refs': refs,
            'loc': {'patch': e['patch'], 'catalog': e['catalog'], 'cas': e['cas'],
                    'offset': e['offset'], 'size': e['size']},
        }
    if not isinstance(index, dict):
        raise SuiteError(f'Chunk {guid} is not in this game.', 'chunk_missing')
    brefs = (index.get('chunks') or {}).get(guid, [])
    if isinstance(brefs, dict):
        raise SuiteError('The bundle index is not valid.', 'index')
    for ref in brefs or []:
        if not isinstance(ref, dict):
            raise SuiteError('The bundle index is not valid.', 'index')
        bundle = (index.get('bundles') or {}).get(ref.get('bundle_id'))
        if bundle is None:
            raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        rel = bundle.get('toc')
        toc = fresh_tocs.get(rel)
        if toc is None:
            path = suite_gen4b._rel_abs(root_abs, rel)
            with open(path, 'rb') as f:
                toc = TocFile.load(f.read(), path)
            fresh_tocs[rel] = toc
        walk = walk_bundle_record(toc.data, bundle.get('record_at'))
        me = walk[0]
        man_old = bundle.get('manifest') or {}
        if verify_cached and (
                (me['offset'], me['size'], me['patch'], me['catalog'], me['cas'])
                != (man_old.get('offset'), man_old.get('size'), man_old.get('patch'),
                    man_old.get('catalog'), man_old.get('cas'))):
            raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        man_cas = suite_gen4b.cas_rel(root_abs, me['patch'], me['catalog'], me['cas'])
        man_bytes = suite_gen4b._read_cas_strict(root_abs, man_cas, me['offset'], me['size'])
        manifest = Manifest.parse(man_bytes)
        k = None
        for i, item in enumerate(manifest.chunks):
            if item['guid'] == guid:
                k = i
                break
        if k is None:
            raise SuiteError(suite_gen4b.MANIFEST_CHUNK_MISSING, 'manifest')
        ordinal = 1 + len(manifest.ebx) + len(manifest.res) + k
        if ordinal >= len(walk):
            raise SuiteError(suite_gen4b.MANIFEST_CHUNK_MISSING, 'manifest')
        fe = walk[ordinal]
        loc = {'patch': fe['patch'], 'catalog': fe['catalog'], 'cas': fe['cas'],
               'offset': fe['offset'], 'size': fe['size']}
        if verify_cached:
            cloc = ref.get('loc') or {}
            if (loc['patch'], loc['catalog'], loc['cas'], loc['offset'], loc['size']) != (
                    cloc.get('patch'), cloc.get('catalog'), cloc.get('cas'),
                    cloc.get('offset'), cloc.get('size')) or fe['pair_pos'] != ref.get('pair_pos'):
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        return {
            'kind': 'bundle', 'ref': ref, 'bundle': bundle, 'bundle_id': ref.get('bundle_id'),
            'toc_rel': rel, 'walk': walk, 'manifest_entry': me, 'manifest_bytes': man_bytes,
            'manifest': manifest, 'manifest_cas': man_cas, 'chunk_entry_index': k,
            'fe': fe, 'loc': loc,
        }
    raise SuiteError(f'Chunk {guid} is not in this game.', 'chunk_missing')


# --- find_index and its bounded cache (M3) ----------------------------------------------------------------------------
def _legacy_cache_key(root_abs):
    return suite_gen4b.index_key(root_abs)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_cached_rec(rec):
    if not isinstance(rec, dict):
        return False
    if not isinstance(rec.get('name'), str) or not rec['name']:
        return False
    if not isinstance(rec.get('guid'), str):
        return False
    for key in ('stored_start', 'stored_end', 'raw_offset', 'raw_size', 'offset'):
        if not _is_int(rec.get(key)):
            return False
    return True


def _validate_legacy_cache(data):
    if not isinstance(data, dict):
        return False
    entries = data.get('entries')
    if not isinstance(entries, dict) or len(entries) > suite_common.LEGACY_CACHE_ENTRY_CAP:
        return False
    for name, item in entries.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            return False
        if not isinstance(item.get('toc'), str) or not isinstance(item.get('chunk_guid'), str):
            return False
        if not isinstance(item.get('raw_sha1'), str) or len(item['raw_sha1']) != 40:
            return False
        if not _valid_cached_rec(item.get('rec')):
            return False
        loc = item.get('loc')
        if not isinstance(loc, dict) or not all(_is_int(loc.get(k)) for k in
                                                ('patch', 'catalog', 'cas', 'offset', 'size')):
            return False
    return True


def _write_legacy_cache(cache_path, key, cache):
    if not cache_path:
        return
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        suite_common.write_cache_json(cache_path, {'schema': 1, 'key': key, 'entries': cache})
    except (OSError, SuiteError):
        pass


def _candidate_tocs(root_abs):
    tocs = suite_gen4b.list_tocs(root_abs)

    def sort_key(item):
        rel = item[0]
        base = os.path.basename(rel).lower()
        return (0 if base == 'globals.toc' else 1, rel)

    return sorted(tocs, key=sort_key)


def _collect_candidates(root_abs, fresh_tocs):
    out = []
    for rel, _path in _candidate_tocs(root_abs):
        toc = fresh_tocs.get(rel)
        if toc is None:
            continue
        try:
            entries = toc.entries()
        except SuiteError:
            continue
        for entry in entries:
            if entry['size'] <= 0 or entry['size'] > LEGACY_INDEX_MAX:
                continue
            out.append({
                'toc': rel, 'chunk_guid': entry['guid'],
                'loc': {'patch': entry['patch'], 'catalog': entry['catalog'], 'cas': entry['cas'],
                        'offset': entry['offset'], 'size': entry['size']},
                'loc_pos': entry['loc_pos'],
            })
            if len(out) >= MAX_CANDIDATES:
                return out
    return out


def find_index(root, index, name, *, oodle=None, progress=None, cancelled=None, cache_dir=None,
               fresh_tocs=None):
    """Find the legacy index chunk that lists name (globals.toc first, skips undecodable candidates)."""
    root_abs = os.path.abspath(str(root))
    _cancel(cancelled)
    cache_path = None
    cache_key = ''
    cache = None
    if cache_dir:
        cache_key = _legacy_cache_key(root_abs)
        cache_path = os.path.join(cache_dir, cache_key + '.json.gz')
        loaded = suite_common.read_cache_json(cache_path, key=cache_key, schema=1,
                                              validate=_validate_legacy_cache)
        if loaded is not None:
            cache = dict(loaded.get('entries') or {})
            cached = cache.get(name)
            if isinstance(cached, dict):
                try:
                    loc = cached['loc']
                    cas_r = suite_gen4b.cas_rel(root_abs, loc['patch'], loc['catalog'], loc['cas'])
                    stored = suite_gen4b._read_cas_strict(root_abs, cas_r, loc['offset'], loc['size'])
                    raw = ChunkBlocks.decode_or_raw(stored, oodle)
                    if hashlib.sha1(raw).hexdigest() == cached['raw_sha1']:
                        return {'toc': cached['toc'], 'chunk_guid': cached['chunk_guid'],
                                'loc': loc, 'raw': raw, 'rec': cached['rec'],
                                'skipped': {'oodle': 0, 'damaged': 0}, 'cached': True}
                except SuiteError:
                    pass
        else:
            cache = {}
    if fresh_tocs is None:
        fresh_tocs = _load_fresh_tocs(root_abs)
    else:
        fresh_tocs = _normalize_tocs(root_abs, fresh_tocs)
    allowed = _allowed_guids(index, fresh_tocs)
    candidates = _collect_candidates(root_abs, fresh_tocs)
    total = len(candidates)
    skipped_oodle = 0
    skipped_damaged = 0
    stored_read = 0
    damaged_name_seen = False
    cache_dirty = False
    name_nul = None
    try:
        name_nul = name.encode('ascii') + b'\0'
    except (AttributeError, UnicodeEncodeError):
        name_nul = None
    if not isinstance(name, str) or not name:
        raise SuiteError(f"This file was not found in the game's legacy file index: {name}.", 'legacy_missing')
    for ci, cand in enumerate(candidates):
        _cancel(cancelled)
        _progress(progress, f'{ci}/{total}', ci, total)
        loc = cand['loc']
        size = int(loc['size'])
        if stored_read + size > MAX_STORED_READ:
            break
        stored_read += size
        cas_r = suite_gen4b.cas_rel(root_abs, loc['patch'], loc['catalog'], loc['cas'])
        try:
            stored = suite_gen4b._read_cas_strict(root_abs, cas_r, loc['offset'], size)
        except SuiteError:
            skipped_damaged += 1
            continue
        try:
            raw = ChunkBlocks.decode_or_raw(stored, oodle)
        except OodleMissing:
            skipped_oodle += 1
            continue
        except SuiteError:
            skipped_damaged += 1
            continue
        records = _parse_records(raw, allowed)
        if not records and name_nul is not None and name_nul in raw:
            damaged_name_seen = True
        if cache is not None and records:
            raw_sha1 = hashlib.sha1(raw).hexdigest()
            for rec in records:
                if rec['name'] not in cache and len(cache) >= suite_common.LEGACY_CACHE_ENTRY_CAP:
                    break
                entry = {'toc': cand['toc'], 'chunk_guid': cand['chunk_guid'], 'rec': rec,
                         'raw_sha1': raw_sha1, 'loc': loc}
                if cache.get(rec['name']) != entry:
                    cache[rec['name']] = entry
                    cache_dirty = True
        for rec in records:
            if rec['name'] == name:
                if cache_dirty:
                    _write_legacy_cache(cache_path, cache_key, cache)
                _progress(progress, f'{total}/{total}', total, total)
                return {'toc': cand['toc'], 'chunk_guid': cand['chunk_guid'], 'loc': loc,
                        'raw': raw, 'rec': rec,
                        'skipped': {'oodle': skipped_oodle, 'damaged': skipped_damaged}}
    if cache_dirty:
        _write_legacy_cache(cache_path, cache_key, cache)
    _progress(progress, f'{total}/{total}', total, total)
    if skipped_oodle > 0:
        raise OodleMissing(OODLE_MISSING_MESSAGE, 'oodle')
    if damaged_name_seen:
        raise SuiteError(MSG_LEGACY_DAMAGED, 'legacy_index')
    raise SuiteError(f"This file was not found in the game's legacy file index: {name}.", 'legacy_missing')


def legacy_index_chunks(root, names, *, oodle=None):
    """All candidate chunks listing any of names: [{toc, chunk_guid, loc, raw, records}]."""
    root_abs = os.path.abspath(str(root))
    wanted = set(names or [])
    fresh_tocs = _load_fresh_tocs(root_abs)
    allowed = _allowed_guids({}, fresh_tocs)
    out = []
    for cand in _collect_candidates(root_abs, fresh_tocs):
        loc = cand['loc']
        cas_r = suite_gen4b.cas_rel(root_abs, loc['patch'], loc['catalog'], loc['cas'])
        try:
            stored = suite_gen4b._read_cas_strict(root_abs, cas_r, loc['offset'], int(loc['size']))
            raw = ChunkBlocks.decode_or_raw(stored, oodle)
        except SuiteError:
            continue
        records = [r for r in _parse_records(raw, allowed) if r['name'] in wanted]
        if records:
            out.append({'toc': cand['toc'], 'chunk_guid': cand['chunk_guid'], 'loc': loc,
                        'raw': raw, 'records': records})
    return out


def read_legacy(root, index, name, *, oodle=None, fresh_tocs=None, progress=None, cancelled=None,
                cache_dir=None):
    """Read a legacy file fresh: resolve the index/data chunks by GUID from fresh TOCs (M5)."""
    root_abs = os.path.abspath(str(root))
    _cancel(cancelled)
    fresh = _normalize_tocs(root_abs, fresh_tocs)
    _cancel(cancelled)
    idx_result = find_index(root_abs, index, name, oodle=oodle, fresh_tocs=fresh, progress=progress,
                            cancelled=cancelled, cache_dir=cache_dir)
    chunk_guid = idx_result['chunk_guid']
    rec = idx_result['rec']
    allowed = _allowed_guids(index, fresh)
    _cancel(cancelled)
    # Re-read the index chunk fresh by its chunk GUID.
    if fresh_tocs is not None:
        try:
            idx_res = _resolve_guid_refs(root_abs, index, fresh, chunk_guid, verify_cached=False)
        except SuiteError:
            idx_res = None
        if idx_res is not None:
            stored_idx, _cas = _read_stored(root_abs, idx_res)
            _cancel(cancelled)
            idx_raw = ChunkBlocks.decode_or_raw(stored_idx, oodle)
            records = _parse_records(idx_raw, allowed)
            fresh_rec = next((r for r in records if r['name'] == name), None)
            if fresh_rec is None:
                if (name.encode('ascii', 'ignore') + b'\0') in idx_raw:
                    raise SuiteError(MSG_LEGACY_DAMAGED, 'legacy_index')
                raise SuiteError(f"This file was not found in the game's legacy file index: {name}.",
                                 'legacy_missing')
            rec = fresh_rec
    # Resolve the data chunk fresh by the record's GUID.
    _cancel(cancelled)
    data_res = _resolve_guid_refs(root_abs, index, fresh, rec['guid'], verify_cached=False)
    stored, _cas = _read_stored(root_abs, data_res)
    _cancel(cancelled)
    raw = ChunkBlocks.decode_or_raw(stored, oodle)
    ro = int(rec['raw_offset'])
    rs = int(rec['raw_size'])
    if ro < 0 or rs <= 0 or ro + rs > len(raw):
        raise SuiteError(MSG_LEGACY_DAMAGED, 'legacy_index')
    _cancel(cancelled)
    return raw[ro:ro + rs]


# --- block helpers ----------------------------------------------------------------------------------------------------
def _block_list(stored, oodle):
    """Parsed old block list (reusing raw/stored bytes), or None when stored is not a plausible block stream."""
    stored = bytes(stored)
    if not stored or not ChunkBlocks.plausible_block_header(stored, 0):
        return None
    decoded = ChunkBlocks.decode_blocks(stored, oodle)
    out = []
    for pos, raw_size, _typ, raw in decoded:
        _rs, _t, _flags, stored_size = suite_gen4b._parse_block_header(stored, pos)
        end = pos + 8 + stored_size
        out.append({'start': pos, 'end': end, 'raw_size': raw_size, 'raw': raw,
                    'stored': bytes(stored[pos:end])})
    return out


def _verify_decode(new_stored, new_raw, oodle):
    try:
        decoded = ChunkBlocks.decode(new_stored, oodle)
    except SuiteError as exc:
        raise SuiteError('Re-encoded chunk does not decode back.', 'reencode') from exc
    if decoded != bytes(new_raw):
        raise SuiteError('Re-encoded chunk does not decode back.', 'reencode')


def _stored_ranges(stored):
    out = []
    pos = 0
    n = len(stored)
    while pos < n:
        _raw_size, _typ, _flags, stored_size = suite_gen4b._parse_block_header(stored, pos)
        end = pos + 8 + stored_size
        out.append((pos, end))
        pos = end
    return out


def _encode_one_block(piece, oodle):
    codec = suite_gen4b._codec(oodle)
    have = suite_gen4b._codec_available(codec)
    return suite_gen4b._encode_one(piece, codec if have else None)


def _rebuild_blocks_same_sizes(old_blocks, new_raw, oodle):
    offset = 0
    parts = []
    for ob in old_blocks:
        rs = int(ob['raw_size'])
        piece = new_raw[offset:offset + rs]
        if len(piece) != rs:
            raise SuiteError(MSG_LAYOUT, 'layout')
        offset += rs
        if piece == ob['raw']:
            part = ob['stored']
        else:
            part = _encode_one_block(piece, oodle)
        parts.append(part)
    if offset != len(new_raw):
        raise SuiteError(MSG_LAYOUT, 'layout')
    new_stored = b''.join(parts)
    _verify_decode(new_stored, new_raw, oodle)
    ranges = []
    pos = 0
    for part in parts:
        ranges.append((pos, pos + len(part)))
        pos += len(part)
    return new_stored, ranges


def _rebuild_index_blocks(old_stored, new_idx_raw, oodle):
    old_blocks = _block_list(old_stored, oodle)
    if old_blocks is not None:
        new_stored, _ranges = _rebuild_blocks_same_sizes(old_blocks, new_idx_raw, oodle)
        return new_stored
    new_stored = ChunkBlocks.encode_blocks(new_idx_raw, 262144, oodle=oodle)
    _verify_decode(new_stored, new_idx_raw, oodle)
    return new_stored


def _update_marker(index_raw, guid, old_len, new_len, *, required):
    marker = marker_bytes(guid, old_len)
    found = 0
    start = 0
    while True:
        pos = index_raw.find(marker, start)
        if pos < 0:
            break
        struct.pack_into('<q', index_raw, pos, int(new_len))
        found += 1
        start = pos + len(marker)
    if required and not found:
        # A mod can make a chunk longer and leave the old length here; the game does not mind. The chunk's only
        # entry outside the file records is then still its marker.
        at = _stale_marker(index_raw, guid)
        if at is None:
            raise SuiteError(MSG_LAYOUT, 'layout')
        struct.pack_into('<q', index_raw, at, int(new_len))
        found = 1
    return found


def _stale_marker(index_raw, guid):
    """Where the chunk's length stands when it is not the real one, or None when that is not certain."""
    raw, want = bytes(index_raw), guid_le_bytes(guid)
    spots, pos = [], raw.find(want)
    while pos >= 0:
        if pos < 40 or _try_record(raw, pos - 40) is None:
            spots.append(pos - 8)
        pos = raw.find(want, pos + 1)
    if len(spots) != 1 or spots[0] < 0 or not 0 < struct.unpack_from('<q', raw, spots[0])[0] <= 1 << 32:
        return None
    return spots[0]


def _block_span(rec, start_map, end_map, blocks):
    """(first, last) block of a record. A mod can count every block as a full one, so that an end in the last block
    lies past the chunk: that is the last block."""
    first, last = start_map.get(int(rec['stored_start'])), end_map.get(int(rec['stored_end']))
    if last is None and blocks and int(rec['stored_end']) > int(blocks[-1]['end']):
        last = len(blocks) - 1
    if first is None or last is None or first > last:
        raise SuiteError(MSG_LAYOUT, 'layout')
    return first, last


def _set_record_stored(index_raw, rec, stored_start, stored_end):
    at = int(rec['offset'])
    struct.pack_into('<q', index_raw, at + 8, int(stored_start))
    struct.pack_into('<q', index_raw, at + 16, int(stored_end))
    rec['stored_start'] = int(stored_start)
    rec['stored_end'] = int(stored_end)


def _set_record_fields(index_raw, rec, stored_start, stored_end, raw_offset, raw_size):
    at = int(rec['offset'])
    struct.pack_into('<q', index_raw, at + 8, int(stored_start))
    struct.pack_into('<q', index_raw, at + 16, int(stored_end))
    struct.pack_into('<q', index_raw, at + 24, int(raw_offset))
    struct.pack_into('<q', index_raw, at + 32, int(raw_size))
    rec['stored_start'] = int(stored_start)
    rec['stored_end'] = int(stored_end)
    rec['raw_offset'] = int(raw_offset)
    rec['raw_size'] = int(raw_size)


# --- TOC patch ops ----------------------------------------------------------------------------------------------------
def _add_toc_op(toc_ops, rel, op):
    ops = toc_ops.setdefault(rel, [])
    key = (op[0], op[1])
    for existing in ops:
        if (existing[0], existing[1]) == key:
            if existing[2:] == op[2:]:
                return
            raise SuiteError(MSG_CONFLICT, 'conflict')
    ops.append(op)


def _add_repoint_ops(fresh_tocs, old_loc, new_off, new_size, toc_ops):
    old_key = (old_loc['patch'], old_loc['catalog'], old_loc['cas'],
               old_loc['offset'], old_loc['size'])
    for rel in sorted(fresh_tocs.keys()):
        toc = fresh_tocs[rel]
        try:
            entries = toc.entries()
        except SuiteError:
            continue
        for entry in entries:
            if (entry['patch'], entry['catalog'], entry['cas'],
                    entry['offset'], entry['size']) == old_key:
                _add_toc_op(toc_ops, rel, ('loc', entry['loc_pos'], entry['offset'], entry['size'],
                                           new_off, new_size))


# --- shared resized layout (M4) ---------------------------------------------------------------------------------------
def _shared_resized(index_raw, old_raw, old_blocks, chunk_records, requested, oodle):
    """Build the shared-resized chunk raw + stored bytes and remap every record in index_raw."""
    block = 262144
    if old_blocks is not None:
        raw_sizes = [int(b['raw_size']) for b in old_blocks]
        if len(raw_sizes) > 1 and any(rs != raw_sizes[0] for rs in raw_sizes[:-1]):
            raise SuiteError(MSG_LAYOUT, 'layout')
        if raw_sizes and raw_sizes[0] > 0:
            block = raw_sizes[0]
    for r in chunk_records:
        if r['stored_start'] == 0 and r['stored_end'] == 0:
            raise SuiteError(MSG_LAYOUT, 'layout')
    requested_names = {info['name'] for info in requested}
    unmodified = [r for r in chunk_records if r['name'] not in requested_names]
    if unmodified:
        max_end = max(int(r['raw_offset']) + int(r['raw_size']) for r in unmodified)
        base_at = ((max_end + block - 1) // block) * block
    else:
        base_at = 0

    def align(value):
        return ((int(value) + block - 1) // block) * block

    current_end = base_at
    placed = []
    ordered = sorted(requested, key=lambda info: int(info['rec']['offset']))
    for info in ordered:
        rec = info['rec']
        data = info['new']
        ro = int(rec['raw_offset'])
        rs = int(rec['raw_size'])
        off = None
        if len(data) == rs and ro + rs <= base_at and not any(
                int(r['raw_offset']) < ro + rs and ro < int(r['raw_offset']) + int(r['raw_size']) for r in unmodified):
            off = ro                                        # its old place, unless another file uses these bytes too
        if off is None:
            for po, pb, _pi, _pr in placed:
                if po >= base_at and pb == data:
                    off = po
                    break
        if off is None:
            off = align(current_end)
            current_end = off + len(data)
        else:
            if off >= base_at:
                current_end = max(current_end, off + len(data))
        placed.append((off, data, info, rec))

    buf = bytearray(old_raw[:min(base_at, len(old_raw))])
    if len(buf) < base_at:
        buf.extend(b'\x00' * (base_at - len(buf)))
    for off, data, _info, _rec in sorted(placed, key=lambda p: p[0]):
        if off > len(buf):
            buf.extend(b'\x00' * (off - len(buf)))
        if off + len(data) > len(buf):
            buf.extend(b'\x00' * (off + len(data) - len(buf)))
        buf[off:off + len(data)] = data
    new_raw = bytes(buf)
    if not new_raw:
        raise SuiteError(MSG_LAYOUT, 'layout')

    pieces = [new_raw[i:i + block] for i in range(0, len(new_raw), block)]
    parts = []
    new_ranges = []
    pos = 0
    for i, piece in enumerate(pieces):
        reused = False
        part = None
        if old_blocks is not None and i < len(old_blocks):
            ob = old_blocks[i]
            if int(ob['raw_size']) == len(piece) and ob['raw'] == piece:
                part = ob['stored']
                reused = True
        if not reused:
            part = _encode_one_block(piece, oodle)
        start = pos
        pos += len(part)
        new_ranges.append((start, pos))
        parts.append(part)
    new_stored = b''.join(parts)
    _verify_decode(new_stored, new_raw, oodle)

    # Remap unmodified records.
    if old_blocks is not None:
        start_map = {int(ob['start']): i for i, ob in enumerate(old_blocks)}
        end_map = {int(ob['end']): i for i, ob in enumerate(old_blocks)}
        for r in unmodified:
            i0, i1 = _block_span(r, start_map, end_map, old_blocks)
            if i1 >= len(new_ranges):
                raise SuiteError(MSG_LAYOUT, 'layout')
            _set_record_stored(index_raw, r, new_ranges[i0][0], new_ranges[i1][1])
    else:
        for r in unmodified:
            i0 = int(r['raw_offset']) // block
            i1 = (int(r['raw_offset']) + int(r['raw_size']) - 1) // block
            if i1 >= len(new_ranges):
                raise SuiteError(MSG_LAYOUT, 'layout')
            _set_record_stored(index_raw, r, new_ranges[i0][0], new_ranges[i1][1])

    # Update requested records (including same-size ones kept at their old offset).
    for off, data, _info, rec in placed:
        if off >= base_at and off % block != 0 or len(data) == 0:
            raise SuiteError(MSG_LAYOUT, 'layout')
        i0 = off // block
        i1 = (off + len(data) - 1) // block
        if i1 >= len(new_ranges):
            raise SuiteError(MSG_LAYOUT, 'layout')
        _set_record_fields(index_raw, rec, new_ranges[i0][0], new_ranges[i1][1], off, len(data))
    return new_raw, new_stored


# --- plan_legacy (pure) -----------------------------------------------------------------------------------------------
def _bundle_chunk_patch(bundle_states, res, new_stored, new_off, len_new, toc_ops):
    key = (res['toc_rel'], res['bundle'].get('record_at'))
    state = bundle_states.get(key)
    if state is None:
        state = {'res': res, 'manifest': bytearray(res['manifest_bytes']), 'changed': False}
        bundle_states[key] = state
    man = state['manifest']
    k = int(res['chunk_entry_index'])
    n_ebx = len(res['manifest'].ebx)
    n_res = len(res['manifest'].res)
    sha_at = 36 + 20 * (n_ebx + n_res + k)
    if sha_at + 20 > len(man):
        raise SuiteError(suite_gen4b.MANIFEST_CHUNK_MISSING, 'manifest')
    man[sha_at:sha_at + 20] = hashlib.sha1(bytes(new_stored)).digest()
    fe = res['fe']
    _add_toc_op(toc_ops, res['toc_rel'], ('pair', fe['pair_pos'], fe['offset'], fe['size'],
                                           new_off, len_new))
    state['changed'] = True


def plan_legacy(root, index, files, *, oodle=None, progress=None, cancelled=None):
    """Pure planner: returns the Plan dict (no writes, no snapshot, no gate)."""
    root_abs = os.path.abspath(str(root))
    _cancel(cancelled)
    files = dict(files or {})
    if len(files) > MAX_FILES:
        raise SuiteError(f'Too many files for one change ({len(files)} of {MAX_FILES}); split it into smaller '
                         f'changes.', 'too_many')
    files_norm = {}
    for name, data in files.items():
        if not isinstance(name, str) or not name:
            raise SuiteError("This file was not found in the game's legacy file index: " + str(name) + '.',
                             'legacy_missing')
        files_norm[name] = bytes(data)
    fresh_tocs, raw_tocs = suite_gen4b._parse_fresh_tocs(root_abs)
    toc_list = suite_gen4b.list_tocs(root_abs)
    cas_list = suite_gen4b.list_cas(root_abs)

    cas_next = {}
    appended = []
    toc_ops = {}
    bundle_states = {}

    def alloc(cas_r, n):
        if cas_r not in cas_next:
            cas_next[cas_r] = suite_gen4b._cas_len_required(root_abs, cas_r)
        off = cas_next[cas_r]
        cas_next[cas_r] = off + int(n)
        return off

    def append_bytes(cas_r, data):
        off = alloc(cas_r, len(data))
        appended.append((cas_r, data))
        return off

    located = {}
    for name in sorted(files_norm.keys()):
        _cancel(cancelled)
        res = find_index(root_abs, index, name, oodle=oodle, cancelled=cancelled)
        located[name] = {
            'name': name, 'new': files_norm[name], 'index_chunk_guid': res['chunk_guid'],
            'rec': res['rec'], 'state': 'skipped', 'chunk_kind': '',
        }
    by_index_chunk = {}
    for name in sorted(located.keys()):
        by_index_chunk.setdefault(located[name]['index_chunk_guid'], []).append(name)

    idx_guids = sorted(by_index_chunk.keys())
    total_chunks = len(idx_guids)
    for ci, idx_guid in enumerate(idx_guids):
        _cancel(cancelled)
        _progress(progress, f'{ci}/{total_chunks}', ci, total_chunks)
        names_in_chunk = by_index_chunk[idx_guid]
        idx_res = _resolve_guid_refs(root_abs, index, fresh_tocs, idx_guid, verify_cached=True)
        stored_idx, idx_cas = _read_stored(root_abs, idx_res)
        idx_raw = bytearray(ChunkBlocks.decode_or_raw(stored_idx, oodle))
        orig_idx_raw = bytes(idx_raw)
        allowed = _allowed_guids(index, fresh_tocs)
        records = _parse_records(bytes(idx_raw), allowed)
        rec_by_name = {}
        for r in records:
            rec_by_name.setdefault(r['name'], r)
        groups = {}
        for name in names_in_chunk:
            info = located[name]
            r = rec_by_name.get(name)
            if r is None:
                if (name.encode('ascii', 'ignore') + b'\0') in bytes(idx_raw):
                    raise SuiteError(MSG_LEGACY_DAMAGED, 'legacy_index')
                raise SuiteError(f"This file was not found in the game's legacy file index: {name}.",
                                 'legacy_missing')
            info['rec'] = r
            groups.setdefault(r['guid'], []).append(info)

        for data_guid in sorted(groups.keys()):
            _cancel(cancelled)
            entries = groups[data_guid]
            data_res = _resolve_guid_refs(root_abs, index, fresh_tocs, data_guid, verify_cached=True)
            stored_data, data_cas = _read_stored(root_abs, data_res)
            old_stored = stored_data
            old_raw = ChunkBlocks.decode_or_raw(old_stored, oodle)
            chunk_records = [r for r in records if r['guid'] == data_guid]
            requested = []
            for info in entries:
                rec = info['rec']
                if int(rec['raw_offset']) + int(rec['raw_size']) > len(old_raw):
                    raise SuiteError(MSG_LEGACY_DAMAGED, 'legacy_index')
                cur = old_raw[int(rec['raw_offset']):int(rec['raw_offset']) + int(rec['raw_size'])]
                info['skip'] = (info['new'] == cur)
                requested.append(info)
            changed = [info for info in requested if not info['skip']]
            if not changed:
                for info in requested:
                    info['state'] = 'skipped'
                    info['chunk_kind'] = 'same'
                continue
            resized = any(len(info['new']) != int(info['rec']['raw_size']) for info in changed)
            old_blocks = _block_list(old_stored, oodle)
            if not resized:
                new_raw = bytearray(old_raw)
                for info in changed:
                    rec = info['rec']
                    ro = int(rec['raw_offset'])
                    rs = int(rec['raw_size'])
                    new_raw[ro:ro + rs] = info['new']
                new_raw = bytes(new_raw)
                if old_blocks is not None:
                    new_stored, new_ranges = _rebuild_blocks_same_sizes(old_blocks, new_raw, oodle)
                    start_map = {int(ob['start']): i for i, ob in enumerate(old_blocks)}
                    end_map = {int(ob['end']): i for i, ob in enumerate(old_blocks)}
                    for rec in chunk_records:
                        if rec['stored_start'] == 0 and rec['stored_end'] == 0:
                            continue
                        i0, i1 = _block_span(rec, start_map, end_map, old_blocks)
                        if i1 >= len(new_ranges):
                            raise SuiteError(MSG_LAYOUT, 'layout')
                        _set_record_stored(idx_raw, rec, new_ranges[i0][0], new_ranges[i1][1])
                else:
                    block = 262144
                    new_stored = ChunkBlocks.encode_blocks(new_raw, block, oodle=oodle)
                    _verify_decode(new_stored, new_raw, oodle)
                    new_ranges = _stored_ranges(new_stored)
                    for rec in chunk_records:
                        if rec['stored_start'] == 0 and rec['stored_end'] == 0:
                            continue
                        i0 = int(rec['raw_offset']) // block
                        i1 = (int(rec['raw_offset']) + int(rec['raw_size']) - 1) // block
                        if i1 >= len(new_ranges):
                            raise SuiteError(MSG_LAYOUT, 'layout')
                        _set_record_stored(idx_raw, rec, new_ranges[i0][0], new_ranges[i1][1])
                for info in changed:
                    info['state'] = 'changed'
                    info['chunk_kind'] = 'in-place'
            else:
                single = False
                if len(chunk_records) == 1 and len(changed) == 1:
                    rec0 = chunk_records[0]
                    if (rec0['stored_start'] == 0 and rec0['stored_end'] == 0
                            and rec0['raw_offset'] == 0
                            and changed[0]['rec']['offset'] == rec0['offset']):
                        single = True
                if single:
                    info = changed[0]
                    rec = info['rec']
                    new_raw = info['new']
                    block = 262144
                    if old_blocks:
                        first = int(old_blocks[0]['raw_size'])
                        if first > 0:
                            block = max(4096, min(262144, first))
                    new_stored = ChunkBlocks.encode_blocks(new_raw, block, oodle=oodle)
                    _verify_decode(new_stored, new_raw, oodle)
                    _update_marker(idx_raw, data_guid, len(old_raw), len(new_raw), required=False)
                    _set_record_fields(idx_raw, rec, 0, 0, 0, len(new_raw))
                    info['state'] = 'changed'
                    info['chunk_kind'] = 'resized-single'
                    for other in requested:
                        if other is not info:
                            other['state'] = 'skipped'
                else:
                    new_raw, new_stored = _shared_resized(
                        idx_raw, old_raw, old_blocks, chunk_records, requested, oodle)
                    _update_marker(idx_raw, data_guid, len(old_raw), len(new_raw), required=True)
                    for info in requested:
                        if info['skip']:
                            info['state'] = 'skipped'
                            info['chunk_kind'] = 'resized-shared'
                        else:
                            info['state'] = 'changed'
                            info['chunk_kind'] = 'resized-shared'
            new_off = append_bytes(data_cas, new_stored)
            if data_res['kind'] == 'toc':
                _add_repoint_ops(fresh_tocs, data_res['loc'], new_off, len(new_stored), toc_ops)
            else:
                _bundle_chunk_patch(bundle_states, data_res, new_stored, new_off, len(new_stored), toc_ops)

        if bytes(idx_raw) != orig_idx_raw:
            new_idx_stored = _rebuild_index_blocks(stored_idx, bytes(idx_raw), oodle)
            new_idx_off = append_bytes(idx_cas, new_idx_stored)
            if idx_res['kind'] == 'toc':
                _add_repoint_ops(fresh_tocs, idx_res['loc'], new_idx_off, len(new_idx_stored), toc_ops)
            else:
                _bundle_chunk_patch(bundle_states, idx_res, new_idx_stored, new_idx_off,
                                    len(new_idx_stored), toc_ops)

    # Finish any bundle manifest appends (one updated manifest per bundle).
    for _key, state in sorted(bundle_states.items(), key=lambda item: str(item[0])):
        if not state['changed']:
            continue
        res = state['res']
        man_bytes = bytes(state['manifest'])
        man_off = append_bytes(res['manifest_cas'], man_bytes)
        me = res['manifest_entry']
        _add_toc_op(toc_ops, res['toc_rel'], ('pair', me['pair_pos'], me['offset'], me['size'],
                                               man_off, len(man_bytes)))

    # Apply TOC ops to fresh copies.
    toc_writes = {}
    toc_before = {}
    toc_bytes = 0
    for rel, _path in toc_list:
        raw = raw_tocs.get(rel, b'')
        toc_bytes += len(raw)
        ops = toc_ops.get(rel)
        if not ops:
            continue
        buf = bytearray(raw)
        for op in ops:
            if op[0] == 'loc':
                _tag, loc_pos, old_off, old_size, new_off, new_size = op
                if loc_pos + 12 > len(buf):
                    raise SuiteError(suite_gen4b.TOC_DAMAGED_MESSAGE, 'toc_damage')
                if struct.unpack_from('>I', buf, loc_pos + 4)[0] != old_off or \
                        struct.unpack_from('>I', buf, loc_pos + 8)[0] != old_size:
                    raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
                struct.pack_into('>II', buf, loc_pos + 4, new_off, new_size)
            else:
                _tag, pair_pos, old_off, old_size, new_off, new_size = op
                if pair_pos + 8 > len(buf):
                    raise SuiteError(suite_gen4b.TOC_DAMAGED_MESSAGE, 'toc_damage')
                if struct.unpack_from('>I', buf, pair_pos)[0] != old_off or \
                        struct.unpack_from('>I', buf, pair_pos + 4)[0] != old_size:
                    raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
                struct.pack_into('>II', buf, pair_pos, new_off, new_size)
        new_bytes = bytes(buf)
        if new_bytes != raw:
            toc_writes[rel] = new_bytes
            toc_before[rel] = _sha256(raw)

    appends = {}
    for cas_r, data in appended:
        appends[cas_r] = appends.get(cas_r, 0) + len(data)
    for cas_r, total in appends.items():
        cur = suite_gen4b._cas_len_required(root_abs, cas_r)
        if cur + total > suite_common.CAS_LIMIT:
            raise SuiteError(f'{cas_r} would grow past 4 GB. Nothing was changed.', 'cas_cap')
    total_payload = sum(len(d) for _c, d in appended)
    cap = suite_common.PAYLOAD_CAP
    if total_payload > cap:
        raise SuiteError(
            f'This change is too large to prepare at once ({total_payload} of {cap}); split it into smaller changes.',
            'payload_cap')

    toc_after = []
    for rel, _path in toc_list:
        if rel in toc_writes:
            sha = _sha256(toc_writes[rel])
        else:
            sha = _sha256(raw_tocs.get(rel, b''))
        toc_after.append({'rel': rel, 'sha256': sha})
    cas_after = []
    for rel, _path in cas_list:
        cur = suite_gen4b._cas_len_required(root_abs, rel)
        cas_after.append({'rel': rel, 'length': cur + appends.get(rel, 0)})
    after_state = {
        'toc_after': toc_after,
        'toc_written': sorted(toc_writes.keys()),
        'cas_after': cas_after,
    }

    items = []
    for name in sorted(files_norm.keys()):
        info = located.get(name)
        if info is None:
            items.append({'name': name, 'changed': False, 'state': 'skipped', 'chunk_kind': ''})
        else:
            items.append({
                'name': name, 'changed': info.get('state') == 'changed',
                'state': info.get('state', 'skipped'), 'chunk_kind': info.get('chunk_kind', ''),
                'index_chunk': info.get('index_chunk_guid', ''),
                'data_chunk': (info.get('rec') or {}).get('guid', ''),
            })

    expected_files = dict(files_norm)
    index_copy = index

    def readback():
        fresh_map = {}
        for rel, path in suite_gen4b.list_tocs(root_abs):
            try:
                with open(path, 'rb') as f:
                    data = f.read()
            except OSError:
                continue
            if suite_gen4b.is_layout_toc(data):
                continue
            fresh_map[rel] = TocFile.load(data, path)
        for name, expected in expected_files.items():
            got = read_legacy(root_abs, index_copy, name, oodle=oodle, fresh_tocs=fresh_map)
            if got != expected:
                raise SuiteError(MSG_READBACK, 'readback')

    return {
        'items': items,
        'appends': appends,
        'appended': appended,
        'toc_writes': toc_writes,
        'toc_before': toc_before,
        'toc_bytes': toc_bytes,
        'after_state': after_state,
        'readback': readback,
        'changed': bool(appended),
    }


def replace_legacy(root, index, files, *, backups_dir=None, oodle=None, progress=None,
                   cancelled=None, **tx):
    """Thin wrapper around suite_engine.write_transaction (no write code here)."""
    from . import paths, suite_engine
    files = dict(files or {})
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    kind = tx.pop('kind', 'legacy')
    if 'note' in tx:
        note = tx.pop('note')
    else:
        note = f'Replace {len(files)} legacy file(s)'

    def planner(ctx):
        return plan_legacy(root, ctx.get('index', index), files, oodle=oodle, progress=progress,
                           cancelled=cancelled)

    return suite_engine.write_transaction(root, backups_dir, kind, note, planner, oodle=oodle,
                                          progress=progress, cancelled=cancelled, **tx)


class LegacyIndex:
    """Namespaced facade for the legacy index helpers."""

    find = staticmethod(find_index)
    read = staticmethod(read_legacy)
    plan = staticmethod(plan_legacy)
    replace = staticmethod(replace_legacy)
    chunks = staticmethod(legacy_index_chunks)
