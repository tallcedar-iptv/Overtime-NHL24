"""Suite roster database engine (T3DB): open/validate, field edit, records, CRCs, CSV, meta XML,
five-database copy and loose-file / in-game sources.

Headless and stdlib only (plus ``nhl24_core.codec`` for the shared database layout and CRCs). No
Controller, Part, shell, window or network imports. The roster database layout and CSV rules are an
independent reimplementation with credit to Centre Ice Mods. docs/CONTRACT.md "Suite".

Binary facts (see formats-and-engine.md section 10 and stage 01 section 6.1):
- Header: ``DB\\x00\\x08``; u32 LE file length at 8; u32 LE table count at 16; header CRC at 20
  over ``[0, 20)``; directory CRC at ``24 + 8*N`` over ``[24, 24 + 8*N)``.
- The repo ``nhl24_core.codec`` parser owns the per-table section layout and CRC places; this
  module calls it and only adds the Overtime checks, field editing, CSV and sources.
"""
import csv
import hashlib
import io
import os
import re
import struct
import xml.etree.ElementTree as ET

from nhl24_core import codec
from nhl24_core.errors import SlotError

from . import paths, suite_common
from .suite_common import Cancelled, ORIG_SUFFIX, SuiteError, write_atomic

DB_MAGIC = b'DB\x00\x08'
DB_MAX = 256 * 1024 * 1024
META_MAX = 16 * 1024 * 1024
META_NAME = 'nhl_game-meta.xml'
META_CACHE_DIR = ('suite', 'meta-cache')
META_PICKED_DIR = ('suite', 'meta')

DB_NAMES = ('nhl_game', 'initial_experience', 'entry_draft', 'expansion_draft', 'threes_campaign')
DB_LEGACY = {
    'nhl_game': 'gamemodes/database/t3db/nhl_game.db',
    'initial_experience': 'gamemodes/roster/initial_experience.db',
    'entry_draft': 'gamemodes/roster/entry_draft.db',
    'expansion_draft': 'gamemodes/roster/expansion_draft.db',
    'threes_campaign': 'gamemodes/roster/threes_campaign.db',
}
LEGACY_META = 'gamemodes/database/t3db/nhl_game-meta.xml'
META_LEGACY = LEGACY_META
ROSTER_TABLES = ('exhibitionplayerbiotable', 'exhibitionteams')

MSG_NO_DB = 'This is not a roster database file (no DB header).'
MSG_DB_VERSION = 'This database version is not supported; Overtime reads DB version 8 (00 08).'
MSG_DB_LENGTH = 'This database is damaged (its length does not match the file).'
MSG_DB_DIRECTORY = 'This database is damaged (its table directory is too large).'
MSG_DB_CRC = 'This database is damaged: its CRCs do not match.'
MSG_DB_SAVE_CRC = 'This database is damaged: the CRCs did not fit after saving. Nothing was saved.'
MSG_DB_DAMAGED = 'This database is damaged: {why}.'
MSG_TABLE_MISSING = 'Table {tag} was not found in this database.'
MSG_ROW_NOT_USED = 'That row is not in use in table {tag}.'
MSG_VALUE_RANGE = 'That value does not fit the field {name} ({lo} to {hi}).'
MSG_VALUE_INT = 'That value is not a whole number: {value}.'
MSG_TEXT_LONG = 'That text is too long for the field {name} ({max} bytes at most).'
MSG_TEXT_ALIGN = 'The text field {name} is not byte-aligned, so Overtime cannot change it.'
MSG_READONLY = 'Only integer and text fields can be edited. {name} is shown read-only.'
MSG_TABLE_FULL = 'This database has no room for another record in table {tag}.'
MSG_META_LARGE = 'That meta file is too large (16 MB at most).'
MSG_META_BAD = 'That meta file could not be read as nhl_game-meta.xml.'
MSG_META_MISSING = ('The game database metadata (nhl_game-meta.xml) was not found in your game files. '
                    'Choose a database folder that has it, or open a loose .db file instead.')
MSG_DB_NAME = 'That game database name is not one of the five roster databases.'
MSG_COPY_FIVE = 'Open nhl_game to copy the roster tables.'
MSG_NO_CHANGE = 'The database contents did not change. Nothing was saved.'
MSG_DB_MOVED = ("The game's database is not the one that was opened any more: something was changed or undone since. Open it "
                'again and make your edits there. Nothing was changed.')
MSG_DB_SIZE = 'The database changed size; in-game databases must keep their size. Nothing was written.'
MSG_FIVE_LAYOUT = 'The five databases do not share the same layout for {table}; nothing was copied.'
MSG_CSV_MISMATCH = 'The CSV folder does not match this database: {why}.'
MSG_CSV_VALID = ('The CSV folder does not match this database: the valid count for {table} does not '
                 'match its non-blank rows.')
MSG_CSV_TRAILING = 'The CSV folder has rows past its valid count that are not blank: {table}.'
MSG_CSV_MISSING = 'That folder is not there.'
MSG_CSV_CAP = 'The CSV files would be too large to export (256 MB at most).'
MSG_FILE_MISSING = 'That database file is not there: {path}.'
MSG_FILE_LARGE = 'This database is too large (256 MB at most).'
CSV_HEADER = '# overtime t3db csv 1'
CSV_CAP = 256 * 1024 * 1024
CSV_ROW_CAP = 200  # UI display cap (not a CSV limit)


# ---------------------------------------------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------------------------------------------
def _as_bytes(db):
    if isinstance(db, (bytes, bytearray, memoryview)):
        return bytes(db)
    raise SuiteError(MSG_NO_DB, 'db_header')


def _cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


def _progress(progress, text, done=None, total=None):
    if progress is not None:
        try:
            progress(text, done, total)
        except TypeError:
            try:
                progress(text, done)
            except TypeError:
                progress(text)


def _table_map(db, *, check_crcs=False):
    """Parse a database through codec.tables with Overtime's plain damaged message."""
    try:
        return codec.tables(bytes(db) if not isinstance(db, bytearray) else db)
    except SlotError as exc:
        raise SuiteError(MSG_DB_DAMAGED.format(why=_first_sentence(str(exc))), 'db_damaged') from exc
    except (struct.error, IndexError, ValueError) as exc:
        raise SuiteError(MSG_DB_DAMAGED.format(why='the table layout is unreadable'), 'db_damaged') from exc


def _first_sentence(text):
    text = str(text or '').strip() or 'the database layout is unreadable'
    return text


def _lookup_table(db, table_tag, *, check_crcs=False):
    tables = _table_map(db)
    if table_tag not in tables:
        raise SuiteError(MSG_TABLE_MISSING.format(tag=table_tag), 'table')
    return tables[table_tag], tables


def _table_dict(t, meta=None):
    fields = _field_info_for(t, meta)
    return {
        'tag': t.tag,
        'start': t.start,
        'row_size': t.row_size,
        'last_bit': t.last_bit,
        'capacity': t.capacity,
        'count': t.count,
        'used': t.count,
        'slots': t.capacity,
        'rows': t.rows,
        'end': t.end,
        'field_count': len(t.fields),
        'fields': fields,
        'raw_fields': [tuple(f) for f in t.fields],
        'header_crc_at': t.start + 36,
        'rows_crc_at': t.end,
    }


def _field_info_for(t, meta=None):
    info = _coerce_meta(meta)
    minfo = (info or {}).get(t.tag) or {}
    mfields = minfo.get('fields') or {}
    out = []
    for short, kind, off, bits in t.fields:
        fmeta = mfields.get(short) or {}
        name = fmeta.get('name') or short
        rangelow = fmeta.get('rangelow', 0)
        if not isinstance(rangelow, int):
            try:
                rangelow = int(rangelow)
            except (TypeError, ValueError):
                rangelow = 0
        out.append({
            'name': name,
            'short': short,
            'type': int(kind),
            'offset': int(off),
            'bits': int(bits),
            'readonly': int(kind) not in (0, 3),
            'rangelow': int(rangelow),
        })
    out.sort(key=lambda f: (f['offset'], f['short']))
    return out


def _resolve_field(t, field, meta=None):
    """Resolve a field by short name (always) or meta display name."""
    info = _field_info_for(t, meta)
    text = '' if field is None else str(field)
    for f in info:
        if f['short'] == text:
            return f
    for f in info:
        if f['name'] == text:
            return f
    return None


def _row_bytes_offset(t, row):
    row = int(row)
    if row < 0 or row >= t.capacity:
        raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row')
    return t.rows + row * t.row_size


def _record_bytes(buf, t, row):
    at = _row_bytes_offset(t, row)
    return at, bytes(buf[at:at + t.row_size])


def _check_bit_span(t, bit_offset, bits):
    if bit_offset < 0 or bits < 0:
        raise SuiteError(MSG_DB_DAMAGED.format(why='a field layout is out of range'), 'db_damaged')
    if bits == 0:
        return
    end_bit = bit_offset + bits
    if end_bit > t.row_size * 8:
        raise SuiteError(MSG_DB_DAMAGED.format(why='a field runs past its record'), 'db_damaged')


def _read_bits(rec, bit_offset, bits):
    value = 0
    for i in range(bits):
        pos = bit_offset + i
        byte = pos >> 3
        if (rec[byte] >> (pos & 7)) & 1:
            value |= 1 << i
    return value


def _write_bits(rec, bit_offset, bits, value):
    for i in range(bits):
        pos = bit_offset + i
        byte = pos >> 3
        mask = 1 << (pos & 7)
        if (value >> i) & 1:
            rec[byte] |= mask
        else:
            rec[byte] &= 0xFF ^ mask


def _raw_field_text(rec, bit_offset, bits):
    if bit_offset % 8 == 0 and bits % 8 == 0:
        start = bit_offset // 8
        size = bits // 8
        raw = bytes(rec[start:start + size])
    else:
        # Non-byte-aligned non-text fields are shown as the bytes covering their span.
        start = bit_offset // 8
        size = (bits + (bit_offset % 8) + 7) // 8
        raw = bytes(rec[start:start + size])
    return '0x' + raw.hex()


# ---------------------------------------------------------------------------------------------------------------------
# Meta XML
# ---------------------------------------------------------------------------------------------------------------------
def _local(tag):
    text = str(tag or '')
    return text.rsplit('}', 1)[-1].lower()


def _parse_rangelow(value):
    if value is None:
        return 0
    text = str(value).strip()
    if not text:
        return 0
    try:
        return int(text, 0)
    except ValueError:
        try:
            return int(text, 10)
        except ValueError:
            return 0


def parse_meta(data):
    """Parse nhl_game-meta.xml bytes/text to {table_tag: {'name', 'fields': {short: {...}}}}."""
    if isinstance(data, (bytes, bytearray, memoryview)):
        raw = bytes(data)
        if len(raw) > META_MAX:
            raise SuiteError(MSG_META_LARGE, 'meta_size')
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise SuiteError(MSG_META_BAD, 'meta') from None
    elif isinstance(data, str):
        raw = data.encode('utf-8')
        if len(raw) > META_MAX:
            raise SuiteError(MSG_META_LARGE, 'meta_size')
        text = data
    else:
        raise SuiteError(MSG_META_BAD, 'meta')
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, TypeError, LookupError):
        raise SuiteError(MSG_META_BAD, 'meta') from None
    out = {}
    try:
        for el in root.iter():
            if _local(el.tag) != 'table':
                continue
            short = el.get('shortname') or el.get('name') or ''
            if not str(short).strip():
                continue
            tname = (el.get('name') or short).strip()
            fields = {}
            for child in el.iter():
                if _local(child.tag) != 'field':
                    continue
                fshort = child.get('shortname') or child.get('name') or ''
                if not str(fshort).strip():
                    continue
                fname = (child.get('name') or fshort).strip()
                fields[fshort] = {'name': fname, 'rangelow': _parse_rangelow(child.get('rangelow'))}
            out[short] = {'name': tname, 'fields': fields}
    except (ValueError, TypeError):
        raise SuiteError(MSG_META_BAD, 'meta') from None
    return out


def load_meta(path):
    """Read and parse a meta XML file (16 MiB max); plain error when missing/damaged."""
    if not path or not os.path.isfile(str(path)):
        raise SuiteError(MSG_META_BAD, 'meta')
    try:
        if os.path.getsize(str(path)) > META_MAX:
            raise SuiteError(MSG_META_LARGE, 'meta_size')
        with open(str(path), 'rb') as f:
            data = f.read(META_MAX + 1)
    except OSError:
        raise SuiteError(MSG_META_BAD, 'meta') from None
    if len(data) > META_MAX:
        raise SuiteError(MSG_META_LARGE, 'meta_size')
    return parse_meta(data)


def _coerce_meta(meta):
    if meta is None:
        return None
    if isinstance(meta, dict):
        return meta
    if isinstance(meta, (bytes, bytearray, memoryview)):
        return parse_meta(meta)
    if isinstance(meta, str):
        text = meta.strip()
        if text.startswith('<'):
            return parse_meta(meta)
        return load_meta(meta)
    return None


def meta_cache_path(cache_dir=None):
    """The path of the cached nhl_game-meta.xml (not created)."""
    if cache_dir:
        return os.path.join(os.fspath(cache_dir), META_NAME)
    return paths.app_path(*META_CACHE_DIR, META_NAME)


def _meta_cache_write(data, path, *, make=True):
    if not path:
        return ''
    try:
        if make:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        write_atomic(path, data)
        return path
    except OSError:
        return ''


def _dbwork_meta_candidates():
    return [
        paths.app_path('suite', 'dbwork', 'stock', 'gamemodes', 'database', 't3db', META_NAME),
        paths.app_path('dbwork', 'stock', 'gamemodes', 'database', 't3db', META_NAME),
        paths.app_path('suite', 'dbwork', 'stock', META_NAME),
        paths.app_path('local', 'dbwork', 'stock', 'gamemodes', 'database', 't3db', META_NAME),
    ]


def find_meta(root=None, index=None, *, db_path=None, picked=None, user_path=None,
              oodle=None, cache_dir=None, write_cache=True):
    """Discover nhl_game-meta.xml from the user's own files/game data.

    Order: user-picked file; adjacent to the open loose .db; app-data dbwork stock copy; cached
    meta-cache copy; game legacy meta (cached into app data suite/meta-cache). Never bundled.
    Returns ``{'ok', 'path', 'source', 'meta', 'problem'}``; missing/corrupt gives a plain problem
    and an empty ``meta`` so fields fall back to 4-letter shortnames with rangelow 0.
    """
    def _ok(path, source, meta, raw=None, *, pick=False):
        if write_cache and raw is not None:
            if pick:
                _meta_cache_write(raw, paths.app_path(*META_PICKED_DIR, META_NAME), make=True)
            _meta_cache_write(raw, meta_cache_path(cache_dir), make=True)
        return {'ok': True, 'path': str(path), 'source': source, 'meta': meta, 'problem': ''}

    def _fail(problem, path='', source='none'):
        return {'ok': False, 'path': str(path or ''), 'source': source, 'meta': {}, 'problem': problem}

    # Convenience: find_meta(path_to_db) treats a file path positional as db_path.
    if db_path is None and root is not None and index is None and isinstance(root, (str, os.PathLike)):
        rp = os.fspath(root)
        if rp.lower().endswith('.db'):
            db_path = rp
            root = None

    explicit = picked if picked is not None else user_path
    if isinstance(explicit, dict):
        return {'ok': True, 'path': '', 'source': 'picked', 'meta': explicit, 'problem': ''}
    if explicit:
        p = os.fspath(explicit)
        try:
            if os.path.getsize(p) > META_MAX:
                return _fail(MSG_META_LARGE, p, 'picked')
            with open(p, 'rb') as f:
                raw = f.read(META_MAX + 1)
            if len(raw) > META_MAX:
                return _fail(MSG_META_LARGE, p, 'picked')
            meta = parse_meta(raw)
            return _ok(p, 'picked', meta, raw, pick=True)
        except SuiteError as exc:
            return _fail(str(exc), p, 'picked')
        except OSError:
            return _fail(MSG_META_BAD, p, 'picked')

    if db_path:
        adj = os.path.join(os.path.dirname(os.path.abspath(os.fspath(db_path))), META_NAME)
        if os.path.isfile(adj):
            try:
                if os.path.getsize(adj) > META_MAX:
                    return _fail(MSG_META_LARGE, adj, 'adjacent')
                with open(adj, 'rb') as f:
                    raw = f.read(META_MAX + 1)
                if len(raw) > META_MAX:
                    return _fail(MSG_META_LARGE, adj, 'adjacent')
                meta = parse_meta(raw)
                return _ok(adj, 'adjacent', meta)
            except SuiteError as exc:
                return _fail(str(exc), adj, 'adjacent')
            except OSError:
                return _fail(MSG_META_BAD, adj, 'adjacent')

    for cand in _dbwork_meta_candidates():
        if not os.path.isfile(cand):
            continue
        try:
            with open(cand, 'rb') as f:
                raw = f.read(META_MAX + 1)
            if len(raw) > META_MAX:
                return _fail(MSG_META_LARGE, cand, 'dbwork')
            meta = parse_meta(raw)
            return _ok(cand, 'dbwork', meta)
        except SuiteError as exc:
            return _fail(str(exc), cand, 'dbwork')
        except OSError:
            continue

    cache_path = meta_cache_path(cache_dir)
    if os.path.isfile(cache_path):
        try:
            with open(cache_path, 'rb') as f:
                raw = f.read(META_MAX + 1)
            if len(raw) <= META_MAX:
                meta = parse_meta(raw)
                return {'ok': True, 'path': cache_path, 'source': 'cache', 'meta': meta, 'problem': ''}
        except (OSError, SuiteError):
            pass
        try:
            os.remove(cache_path)
        except OSError:
            pass

    if root is not None and str(root):
        try:
            from . import suite_gen4b, suite_legacy
            idx = index
            if idx is None:
                idx = suite_gen4b.build_index(str(root), oodle=oodle)
            try:
                raw = suite_legacy.read_legacy(str(root), idx, LEGACY_META, oodle=oodle)
            except SuiteError as exc:
                if getattr(exc, 'code', '') == 'legacy_missing':
                    return _fail(MSG_META_MISSING, '', 'game')
                return _fail(str(exc), '', 'game')
            if len(raw) > META_MAX:
                return _fail(MSG_META_LARGE, '', 'game')
            try:
                meta = parse_meta(raw)
            except SuiteError as exc:
                return _fail(str(exc), '', 'game')
            cache_path = meta_cache_path(cache_dir)
            if write_cache:
                _meta_cache_write(raw, cache_path, make=True)
            return {'ok': True, 'path': cache_path if os.path.isfile(cache_path) else LEGACY_META,
                    'source': 'game', 'meta': meta, 'problem': ''}
        except SuiteError as exc:
            return _fail(str(exc), '', 'game')
    return _fail(MSG_META_MISSING, '', 'none')


def discover_meta(*args, **kwargs):
    """Alias of find_meta for callers that use the longer name."""
    return find_meta(*args, **kwargs)


# ---------------------------------------------------------------------------------------------------------------------
# Open / validate / layout
# ---------------------------------------------------------------------------------------------------------------------
def open_db(db, *, check_crcs=True):
    """Validate and parse a roster database; returns {'tables': [...], 'bytes': bytes}."""
    raw = _as_bytes(db)
    if len(raw) < 4:
        raise SuiteError(MSG_NO_DB, 'db_header')
    if raw[:2] == b'DB' and raw[2:4] != b'\x00\x08':
        raise SuiteError(MSG_DB_VERSION, 'db_version')
    if len(raw) < 28 or raw[:4] != DB_MAGIC:
        raise SuiteError(MSG_NO_DB, 'db_header')
    try:
        length = struct.unpack_from('<I', raw, 8)[0]
        count = struct.unpack_from('<I', raw, 16)[0]
    except struct.error:
        raise SuiteError(MSG_NO_DB, 'db_header') from None
    if length != len(raw):
        raise SuiteError(MSG_DB_LENGTH, 'db_length')
    if count > 500:
        raise SuiteError(MSG_DB_DIRECTORY, 'db_directory')
    table_list_end = 24 + 8 * count
    if table_list_end + 4 > len(raw):
        raise SuiteError(MSG_DB_DAMAGED.format(why='the table directory runs past the end of the file'),
                         'db_damaged')
    tables = _table_map(raw)
    if check_crcs:
        try:
            bad = codec.bad_crcs(raw)
        except (SlotError, struct.error, IndexError, ValueError) as exc:
            raise SuiteError(MSG_DB_DAMAGED.format(why=_first_sentence(str(exc))), 'db_damaged') from exc
        if bad:
            raise SuiteError(MSG_DB_CRC, 'db_crc')
    ordered = sorted(tables.values(), key=lambda t: t.start)
    return {'tables': [_table_dict(t) for t in ordered], 'bytes': raw}


def tables_info(db, meta=None):
    """Light table list for the UI: [{tag, name, slots, used, field_count}] sorted by start."""
    info = _coerce_meta(meta) or {}
    raw = db.get('bytes') if isinstance(db, dict) and 'bytes' in db else db
    tables = _table_map(raw)
    out = []
    for t in sorted(tables.values(), key=lambda x: x.start):
        tmeta = info.get(t.tag) or {}
        out.append({
            'tag': t.tag,
            'name': tmeta.get('name') or t.tag,
            'slots': t.capacity,
            'used': t.count,
            'field_count': len(t.fields),
        })
    return out


def table_name(table_tag, meta=None):
    info = _coerce_meta(meta) or {}
    return (info.get(table_tag) or {}).get('name') or table_tag


def field_info(db, table_tag, meta=None):
    """Field list for one table: [{name, short, type, offset, bits, readonly, rangelow}]."""
    raw = db.get('bytes') if isinstance(db, dict) and 'bytes' in db else db
    t, _tables = _lookup_table(raw, table_tag)
    return _field_info_for(t, meta)


# ---------------------------------------------------------------------------------------------------------------------
# Cells
# ---------------------------------------------------------------------------------------------------------------------
def get_cell(db, table_tag, row, field, meta=None):
    """Read one cell as text: int decimal (raw + rangelow), string text, other hex."""
    raw = db.get('bytes') if isinstance(db, dict) and 'bytes' in db else db
    t, _tables = _lookup_table(raw, table_tag)
    info = _resolve_field(t, field, meta)
    if info is None:
        raise SuiteError(f'Field {field} was not found in table {table_tag}.', 'field')
    row = int(row)
    at, rec = _record_bytes(raw, t, row)
    _check_bit_span(t, info['offset'], info['bits'])
    if info['type'] == 3:
        bits = info['bits']
        value = _read_bits(rec, info['offset'], bits) + info['rangelow']
        return str(value)
    if info['type'] == 0:
        start = info['offset'] // 8
        if info['offset'] % 8 != 0:
            start = info['offset'] // 8
        length = info['bits'] // 8
        chunk = bytes(rec[start:start + length])
        nul = chunk.find(b'\x00')
        if nul >= 0:
            chunk = chunk[:nul]
        return chunk.decode('utf-8', 'replace')
    return _raw_field_text(rec, info['offset'], info['bits'])


def _write_cell(buf, table_tag, row, field, value, meta=None):
    """Internal writer allowing row < capacity (import_csv fills rows before updating InUse)."""
    if not isinstance(buf, bytearray):
        raise TypeError('database buffer must be a bytearray')
    t, _tables = _lookup_table(buf, table_tag)
    info = _resolve_field(t, field, meta)
    if info is None:
        raise SuiteError(f'Field {field} was not found in table {table_tag}.', 'field')
    row = int(row)
    if row < 0 or row >= t.capacity:
        raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row')
    at = t.rows + row * t.row_size
    rec = bytearray(buf[at:at + t.row_size])
    _check_bit_span(t, info['offset'], info['bits'])
    name = info['name']
    if info['type'] == 3:
        bits = info['bits']
        text = str(value).strip().replace(',', '')
        try:
            val = int(text, 10)
        except (TypeError, ValueError):
            raise SuiteError(MSG_VALUE_INT.format(value=value), 'value_int') from None
        lo = info['rangelow']
        if bits < 63:
            hi = lo + (1 << bits) - 1
        else:
            hi = lo + (1 << bits) - 1
        if val < lo or val > hi:
            raise SuiteError(MSG_VALUE_RANGE.format(name=name, lo=lo, hi=hi), 'range')
        raw_val = val - lo
        _write_bits(rec, info['offset'], bits, raw_val)
        buf[at:at + t.row_size] = rec
        return
    if info['type'] == 0:
        if info['offset'] % 8 != 0:
            raise SuiteError(MSG_TEXT_ALIGN.format(name=name), 'string_alignment')
        data = str(value).encode('utf-8')
        max_bytes = info['bits'] // 8
        if len(data) + 1 > max_bytes:
            raise SuiteError(MSG_TEXT_LONG.format(name=name, max=max_bytes), 'string_long')
        start = info['offset'] // 8
        rec[start:start + max_bytes] = b'\x00' * max_bytes
        rec[start:start + len(data)] = data
        rec[start + len(data)] = 0
        buf[at:at + t.row_size] = rec
        return
    raise SuiteError(MSG_READONLY.format(name=name), 'readonly')


def set_cell(buf, table_tag, row, field, value, meta=None):
    """Public cell writer: row must be an in-use row (row < InUse)."""
    if not isinstance(buf, bytearray):
        raise TypeError('database buffer must be a bytearray')
    t, _tables = _lookup_table(buf, table_tag)
    row = int(row)
    if row < 0 or row >= t.count:
        raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row')
    _write_cell(buf, table_tag, row, field, value, meta=meta)


# ---------------------------------------------------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------------------------------------------------
def _set_in_use(buf, t, count):
    if count < 0 or count > t.capacity:
        raise SuiteError(MSG_DB_DAMAGED.format(why='the record count is out of range'), 'db_damaged')
    # InUse is the high 16 bits of the u32 at codec.Table.start + 20 -> bytes start+22..24.
    buf[t.start + 22:t.start + 24] = struct.pack('<H', int(count))


def insert_record(buf, table_tag, at, copy_of=None):
    """Insert a record at slot ``at`` (copy_of = same-table row index, or None for zero-filled)."""
    if not isinstance(buf, bytearray):
        raise TypeError('database buffer must be a bytearray')
    t, _tables = _lookup_table(buf, table_tag)
    row_size = t.row_size
    used = t.count
    at = int(at)
    if at < 0 or at > used:
        raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row')
    if used >= t.capacity:
        raise SuiteError(MSG_TABLE_FULL.format(tag=t.tag), 'full')
    source = None
    if copy_of is not None:
        try:
            src_row = int(copy_of)
        except (TypeError, ValueError):
            raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row') from None
        if src_row < 0 or src_row >= used:
            raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row')
        src_at = t.rows + src_row * row_size
        source = bytes(buf[src_at:src_at + row_size])
    # Shift first, then write the saved source bytes (so copy_of >= at is not corrupted).
    if at < used:
        start = t.rows + at * row_size
        length = (used - at) * row_size
        chunk = bytes(buf[start:start + length])
        buf[start + row_size:start + row_size + length] = chunk
    dest = t.rows + at * row_size
    buf[dest:dest + row_size] = source if source is not None else b'\x00' * row_size
    _set_in_use(buf, t, used + 1)


def delete_record(buf, table_tag, at):
    """Delete the in-use record at slot ``at``; shifts later records down and clears the last slot."""
    if not isinstance(buf, bytearray):
        raise TypeError('database buffer must be a bytearray')
    t, _tables = _lookup_table(buf, table_tag)
    at = int(at)
    if at < 0 or at >= t.count:
        raise SuiteError(MSG_ROW_NOT_USED.format(tag=t.tag), 'row')
    row_size = t.row_size
    used = t.count
    start = t.rows + at * row_size
    if at + 1 < used:
        move_start = start + row_size
        length = (used - at - 1) * row_size
        chunk = bytes(buf[move_start:move_start + length])
        buf[start:start + length] = chunk
    last = t.rows + (used - 1) * row_size
    buf[last:last + row_size] = b'\x00' * row_size
    _set_in_use(buf, t, used - 1)


def _copy_field(dst, dst_at, src, src_at, field_tuple):
    short, kind, off, bits = field_tuple
    if kind == 3:
        # Copy raw bits (not the displayed value).
        for i in range(bits):
            pos = off + i
            byte = dst_at + (pos >> 3)
            src_byte = src_at + (pos >> 3)
            mask = 1 << (pos & 7)
            if src[src_byte] & mask:
                dst[byte] |= mask
            else:
                dst[byte] &= 0xFF ^ mask
    elif kind == 0:
        if off % 8 == 0:
            start = off // 8
            length = bits // 8
            dst[dst_at + start:dst_at + start + length] = src[src_at + start:src_at + start + length]
        else:
            for i in range(bits):
                pos = off + i
                byte = dst_at + (pos >> 3)
                src_byte = src_at + (pos >> 3)
                mask = 1 << (pos & 7)
                if src[src_byte] & mask:
                    dst[byte] |= mask
                else:
                    dst[byte] &= 0xFF ^ mask
    else:
        for i in range(bits):
            pos = off + i
            byte = dst_at + (pos >> 3)
            src_byte = src_at + (pos >> 3)
            mask = 1 << (pos & 7)
            if src[src_byte] & mask:
                dst[byte] |= mask
            else:
                dst[byte] &= 0xFF ^ mask


def copy_table(src_db, dst_db, table_tag):
    """Copy all in-use rows of ``table_tag`` from src_db into dst_db; returns the new target bytes."""
    src_raw = _as_bytes(src_db)
    dst_raw = _as_bytes(dst_db)
    try:
        src_tables = codec.tables(src_raw)
        dst_tables = codec.tables(dst_raw)
    except SlotError as exc:
        raise SuiteError(MSG_DB_DAMAGED.format(why=_first_sentence(str(exc))), 'db_damaged') from exc
    if table_tag not in src_tables or table_tag not in dst_tables:
        raise SuiteError(MSG_FIVE_LAYOUT.format(table=table_tag), 'layout')
    st = src_tables[table_tag]
    dt = dst_tables[table_tag]
    if tuple(st.fields) != tuple(dt.fields) or st.row_size != dt.row_size:
        raise SuiteError(MSG_FIVE_LAYOUT.format(table=table_tag), 'layout')
    if dt.capacity < st.count:
        raise SuiteError(MSG_TABLE_FULL.format(tag=table_tag), 'full')
    out = bytearray(dst_raw)
    # Clear every destination slot before copying.
    out[dt.rows:dt.rows + dt.capacity * dt.row_size] = b'\x00' * (dt.capacity * dt.row_size)
    for r in range(st.count):
        src_at = st.rows + r * st.row_size
        dst_at = dt.rows + r * dt.row_size
        for field in st.fields:
            _copy_field(out, dst_at, src_raw, src_at, field)
    _set_in_use(out, dt, st.count)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------------------------------------------------
def save_db(buf, original):
    """Recompute header/table CRCs; returns (new_bytes, touched table tags)."""
    raw = bytes(buf) if not isinstance(buf, bytes) else buf
    orig = _as_bytes(original)
    if len(raw) != len(orig):
        raise SuiteError(MSG_DB_SIZE, 'db_size')
    try:
        out, touched = codec.with_crcs(raw, orig)
    except SlotError as exc:
        raise SuiteError(MSG_DB_DAMAGED.format(why=_first_sentence(str(exc))), 'db_damaged') from exc
    try:
        bad = codec.bad_crcs(out)
    except (SlotError, struct.error, IndexError, ValueError):
        bad = ['damaged']
    if bad:
        raise SuiteError(MSG_DB_SAVE_CRC, 'db_crc')
    return out, touched


# ---------------------------------------------------------------------------------------------------------------------
# CSV (Overtime's own layout, formats-and-engine.md section 10.1)
# ---------------------------------------------------------------------------------------------------------------------
def _csv_cell_text(db, t, slot, info, meta):
    if info['type'] == 3:
        return get_cell(db, t.tag, slot, info['short'], meta)
    if info['type'] == 0:
        return get_cell(db, t.tag, slot, info['short'], meta)
    return get_cell(db, t.tag, slot, info['short'], meta)


def _row_cells(db, t, slot, fields, meta):
    at, rec = _record_bytes(db, t, slot)
    if not any(rec):
        return [''] * len(fields)
    return [_csv_cell_text(db, t, slot, f, meta) for f in fields]


def _csv_header_line(tag, slots, valid, short_fields):
    return f'table={tag} slots={int(slots)} valid={int(valid)} fields={",".join(short_fields)}'


def _csv_bytes_for_table(db, t, meta):
    fields = _field_info_for(t, meta)
    short_fields = [f['short'] for f in fields]
    rows = [_row_cells(db, t, slot, fields, meta) for slot in range(t.capacity)]
    valid = 0
    for row in rows:
        if all(str(c) == '' for c in row):
            break
        valid += 1
    text = io.StringIO()
    writer = csv.writer(text, lineterminator='\n')
    text.write(CSV_HEADER + '\n')
    text.write(_csv_header_line(t.tag, t.capacity, valid, short_fields) + '\n')
    writer.writerow([f['name'] for f in fields])
    for row in rows:
        writer.writerow(row)
    return text.getvalue().encode('utf-8'), valid


_SAFE_CSV_TAG = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


def csv_filename(tag):
    """A plain, safe `.csv` file name for a 4-byte DB table tag (never a path)."""
    text = str(tag or '')
    if _SAFE_CSV_TAG.match(text):
        return text + '.csv'
    digest = hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()[:12]
    return 'table_' + digest + '.csv'


def dump_csv(db, out_dir, meta=None, progress=None, cancelled=None):
    """Write each table as <tag>.csv (Overtime layout) into an existing folder; atomic replace."""
    _cancel(cancelled)
    folder = '' if out_dir is None else os.fspath(out_dir)
    if not folder or not os.path.isdir(folder):
        raise SuiteError(MSG_CSV_MISSING, 'folder')
    raw = db.get('bytes') if isinstance(db, dict) and 'bytes' in db else db
    raw = _as_bytes(raw)
    tables = _table_map(raw)
    ordered = sorted(tables.values(), key=lambda t: t.start)
    info = _coerce_meta(meta)
    prepared = []
    total = 0
    for i, t in enumerate(ordered):
        _cancel(cancelled)
        _progress(progress, f'{t.tag}.csv', i, len(ordered))
        payload, _valid = _csv_bytes_for_table(raw, t, info)
        total += len(payload)
        if total > CSV_CAP:
            raise SuiteError(MSG_CSV_CAP, 'csv_cap')
        prepared.append((t.tag, payload))
    _cancel(cancelled)
    folder_abs = os.path.abspath(folder)
    names = []
    for tag, payload in prepared:
        _cancel(cancelled)
        name = csv_filename(tag)
        target = os.path.abspath(os.path.join(folder_abs, name))
        if os.path.dirname(target) != folder_abs:
            raise SuiteError(f'That CSV file name is unsafe: {tag}.', 'csv_name')
        names.append(name)
        write_atomic(target, payload)
    _progress(progress, f'{len(ordered)}/{len(ordered)}', len(ordered), len(ordered))
    return {'folder': folder, 'files': names,
            'tables': [t.tag for t in ordered]}


def _parse_csv_payload(payload, tag):
    try:
        text = payload.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv is not UTF-8 text'), 'csv') from None
    lines = text.splitlines(keepends=True)
    if not lines:
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv is empty'), 'csv')
    first = lines[0].rstrip('\r\n')
    if first != CSV_HEADER:
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv does not start with the '
                                                      f'Overtime table CSV header'), 'csv')
    if len(lines) < 3:
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv has no heading lines'), 'csv')
    second = lines[1].rstrip('\r\n')
    tokens = second.split(' ') if second else []
    kv = {}
    for token in tokens:
        if '=' not in token:
            raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv has a bad table line'), 'csv')
        k, v = token.split('=', 1)
        kv[k] = v
    try:
        csv_tag = kv.get('table', '')
        slots = int(kv.get('slots', ''))
        valid = int(kv.get('valid', ''))
        fields_text = kv.get('fields', '')
        fields = [] if fields_text == '' else fields_text.split(',')
    except (TypeError, ValueError):
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv has a bad table line'), 'csv') from None
    if csv_tag != tag:
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'the table name in {tag}.csv is not {tag}'), 'csv')
    try:
        names = next(csv.reader([lines[2].rstrip('\r\n')]))
    except (csv.Error, StopIteration):
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv has no field names line'), 'csv') from None
    rest = ''.join(lines[3:])
    try:
        rows = list(csv.reader(io.StringIO(rest, newline='')))
    except csv.Error as exc:
        raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{tag}.csv is not valid CSV ({exc})'), 'csv') from None
    return {'tag': csv_tag, 'slots': slots, 'valid': valid, 'fields': fields, 'names': names,
            'rows': [list(r) for r in rows]}


def _is_blank_row(row):
    return all(str(c).strip() == '' for c in row)


def _normalise_csv_row(row, slots):
    if len(row) == 0:
        return [''] * slots
    if len(row) == 1 and row[0] == '' and slots == 1:
        return ['']
    return list(row)


def import_csv(buf, original, folder, meta=None):
    """Import table CSV files from ``folder`` into ``buf``; returns count of changed cells."""
    if not isinstance(buf, bytearray):
        raise TypeError('database buffer must be a bytearray')
    folder = '' if folder is None else os.fspath(folder)
    if not folder or not os.path.isdir(folder):
        raise SuiteError(MSG_CSV_MISSING, 'folder')
    orig = _as_bytes(original)
    work = bytearray(buf)
    work_tables = _table_map(work)
    info = _coerce_meta(meta)
    changed_cells = 0
    processed = False
    names = sorted(n for n in os.listdir(folder) if n.lower().endswith('.csv'))
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        stem = name[:-4]
        tag = stem
        if tag not in work_tables:
            continue
        try:
            if os.path.getsize(path) > CSV_CAP:
                raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{name} is too large'), 'csv')
            with open(path, 'rb') as f:
                payload = f.read(CSV_CAP + 1)
            if len(payload) > CSV_CAP:
                raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{name} is too large'), 'csv')
        except OSError:
            raise SuiteError(MSG_CSV_MISMATCH.format(why=f'{name} could not be read'), 'csv') from None
        parsed = _parse_csv_payload(payload, tag)
        t = work_tables[tag]
        fields = _field_info_for(t, info)
        short_fields = [f['short'] for f in fields]
        if parsed['slots'] != t.capacity:
            raise SuiteError(MSG_CSV_MISMATCH.format(
                why=f'{tag}.csv has {parsed["slots"]} slots but the table has {t.capacity}'), 'csv')
        if parsed['valid'] < 0 or parsed['valid'] > t.capacity:
            raise SuiteError(MSG_CSV_MISMATCH.format(why=f'the valid count for {tag} is out of range'), 'csv')
        if parsed['fields'] != short_fields:
            raise SuiteError(MSG_CSV_MISMATCH.format(
                why=f'the fields in {tag}.csv do not match the table layout'), 'csv')
        if len(parsed.get('names') or []) != len(fields):
            raise SuiteError(MSG_CSV_MISMATCH.format(
                why=f'the field names line in {tag}.csv has the wrong number of columns'), 'csv')
        if len(parsed['rows']) != t.capacity:
            raise SuiteError(MSG_CSV_MISMATCH.format(
                why=f'{tag}.csv has {len(parsed["rows"])} rows but the table has {t.capacity} slots'), 'csv')
        rows = []
        for r in parsed['rows']:
            r = _normalise_csv_row(r, t.capacity)
            if len(r) != len(fields):
                raise SuiteError(MSG_CSV_MISMATCH.format(
                    why=f'{tag}.csv has a row with {len(r)} cells (expected {len(fields)})'), 'csv')
            rows.append(r)
        computed = 0
        for r in rows:
            if _is_blank_row(r):
                break
            computed += 1
        if parsed['valid'] != computed:
            raise SuiteError(MSG_CSV_VALID.format(table=tag), 'csv_valid')
        for r in rows[parsed['valid']:]:
            if not _is_blank_row(r):
                raise SuiteError(MSG_CSV_TRAILING.format(table=tag), 'csv_trailing')
        # Apply cells to slots 0..valid-1 through _write_cell; count changed cells.
        for slot in range(parsed['valid']):
            for fidx, field in enumerate(fields):
                cell = rows[slot][fidx]
                if field['type'] == 3:
                    old_text = get_cell(work, tag, slot, field['short'], info)
                    try:
                        old_val = int(old_text)
                    except ValueError:
                        old_val = None
                    try:
                        new_val = int(str(cell).strip().replace(',', ''), 10)
                    except (TypeError, ValueError):
                        raise SuiteError(MSG_VALUE_INT.format(value=cell), 'value_int') from None
                    if old_val != new_val:
                        _write_cell(work, tag, slot, field['short'], cell, meta=info)
                        changed_cells += 1
                elif field['type'] == 0:
                    old_text = get_cell(work, tag, slot, field['short'], info)
                    if str(cell) != old_text:
                        _write_cell(work, tag, slot, field['short'], cell, meta=info)
                        changed_cells += 1
                else:
                    old_hex = get_cell(work, tag, slot, field['short'], info).lower()
                    new_hex = str(cell).strip().lower()
                    if not new_hex.startswith('0x'):
                        new_hex = '0x' + new_hex
                    if new_hex != old_hex:
                        raise SuiteError(MSG_READONLY.format(name=field['name']), 'readonly')
        # Zero trailing slots [valid, capacity) before updating InUse.
        zero_start = t.rows + parsed['valid'] * t.row_size
        zero_end = t.rows + t.capacity * t.row_size
        if zero_end > zero_start:
            work[zero_start:zero_end] = b'\x00' * (zero_end - zero_start)
        # Set InUse = valid (capacity preserved).
        tnow, _ = _lookup_table(work, tag)
        _set_in_use(work, tnow, parsed['valid'])
        processed = True
        # Refresh the table map layout (offsets do not change, but be safe).
        work_tables = _table_map(work)
    if processed:
        buf[:] = work
    return changed_cells


# ---------------------------------------------------------------------------------------------------------------------
# Loose file source
# ---------------------------------------------------------------------------------------------------------------------
def read_file_db(path, *, check_crcs=True):
    """Read and validate a loose .db file; returns its bytes."""
    p = '' if path is None else os.fspath(path)
    if not p or not os.path.isfile(p):
        raise SuiteError(MSG_FILE_MISSING.format(path=p), 'missing')
    try:
        size = os.path.getsize(p)
    except OSError:
        raise SuiteError(MSG_FILE_MISSING.format(path=p), 'missing') from None
    if size > DB_MAX:
        raise SuiteError(MSG_FILE_LARGE, 'db_cap')
    try:
        with open(p, 'rb') as f:
            data = f.read(DB_MAX + 1)
    except OSError:
        raise SuiteError(MSG_FILE_MISSING.format(path=p), 'missing') from None
    if len(data) > DB_MAX:
        raise SuiteError(MSG_FILE_LARGE, 'db_cap')
    open_db(data, check_crcs=check_crcs)
    return data


def open_file_db(path, *, meta=None, check_crcs=True):
    """Open a loose .db file with discovered meta; read-only helper."""
    data = read_file_db(path, check_crcs=check_crcs)
    parsed = find_meta(db_path=path, picked=meta)
    return {'path': os.fspath(path), 'bytes': data, 'db': open_db(data, check_crcs=check_crcs),
            'meta': parsed['meta'], 'meta_path': parsed['path'], 'meta_source': parsed['source'],
            'meta_problem': parsed['problem']}


def save_file_db(path, buf, original, *, meta=None):
    """Save an edited loose .db: keep <file>.ot24-original once, write via .ot24-tmp + os.replace."""
    p = '' if path is None else os.fspath(path)
    if not p or not os.path.isfile(p):
        raise SuiteError(MSG_FILE_MISSING.format(path=p), 'missing')
    folder = os.path.dirname(os.path.abspath(p))
    if not os.path.isdir(folder):
        raise SuiteError(MSG_CSV_MISSING, 'folder')
    new_bytes, touched = save_db(buf, original)
    if new_bytes == bytes(original):
        raise SuiteError(MSG_NO_CHANGE, 'noop')
    backup = p + ORIG_SUFFIX
    created_backup = False
    if not os.path.exists(backup):
        write_atomic(backup, bytes(original))
        created_backup = True
    write_atomic(p, new_bytes)
    return {'path': p, 'backup': backup, 'backup_created': created_backup,
            'bytes': len(new_bytes), 'touched': touched}


# ---------------------------------------------------------------------------------------------------------------------
# Game sources
# ---------------------------------------------------------------------------------------------------------------------
def validate_db_name(db_name):
    """Validate one of the five roster database names; returns it."""
    name = '' if db_name is None else str(db_name)
    if name not in DB_NAMES:
        raise SuiteError(MSG_DB_NAME, 'db_name')
    return name


def legacy_db_name(db_name):
    """Game legacy path of one of the five roster databases."""
    return DB_LEGACY[validate_db_name(db_name)]


def read_game_db(root, index, db_name='nhl_game', *, oodle=None, progress=None, cancelled=None):
    """Read one of the five game databases via the legacy engine; returns its raw bytes."""
    name = validate_db_name(db_name)
    _cancel(cancelled)
    _progress(progress, f'Reading {name}.db', 0, 1)
    from . import suite_legacy
    data = suite_legacy.read_legacy(str(root), index, DB_LEGACY[name], oodle=oodle)
    _progress(progress, f'Reading {name}.db', 1, 1)
    return data


def open_game_db(root, index, db_name='nhl_game', *, oodle=None, meta=None, progress=None,
                 cancelled=None, check_crcs=True):
    """Read + validate one of the five game databases plus meta discovery (read-only)."""
    name = validate_db_name(db_name)
    data = read_game_db(root, index, name, oodle=oodle, progress=progress, cancelled=cancelled)
    db = open_db(data, check_crcs=check_crcs)
    parsed = find_meta(root, index, picked=meta, oodle=oodle)
    return {'db_name': name, 'legacy_name': DB_LEGACY[name], 'bytes': data, 'db': db,
            'meta': parsed['meta'], 'meta_path': parsed['path'], 'meta_source': parsed['source'],
            'meta_problem': parsed['problem']}


def plan_save_game_db(root, index, new_bytes, original, db_name='nhl_game', *, oodle=None,
                      progress=None, cancelled=None, **tx):
    """Pure planner helper for writing an in-game database via legacy replace (same size)."""
    name = validate_db_name(db_name)
    if len(new_bytes) != len(original):
        raise SuiteError(MSG_DB_SIZE, 'db_size')
    saved, touched = save_db(new_bytes, original)
    if saved == bytes(original):
        raise SuiteError(MSG_NO_CHANGE, 'noop')
    from . import suite_legacy
    idx = tx.pop('index', index)
    files = {DB_LEGACY[name]: saved}
    plan = suite_legacy.plan_legacy(str(root), idx, files, oodle=oodle, progress=progress,
                                    cancelled=cancelled)
    return plan, saved, touched


def save_game_db(root, index, new_bytes, original, db_name='nhl_game', *, backups_dir=None,
                 oodle=None, progress=None, cancelled=None, **tx):
    """Save an edited in-game database through the Suite write transaction (legacy replace)."""
    name = validate_db_name(db_name)
    if len(new_bytes) != len(original):
        raise SuiteError(MSG_DB_SIZE, 'db_size')
    saved, touched = save_db(new_bytes, original)
    if saved == bytes(original):
        raise SuiteError(MSG_NO_CHANGE, 'noop')
    from . import suite_engine, suite_legacy
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    kind = tx.pop('kind', 'db')
    note = tx.pop('note', f'Write the {name} database')

    def planner(ctx):
        if suite_legacy.read_legacy(str(root), ctx.get('index', index), DB_LEGACY[name], oodle=oodle) != bytes(original):
            raise SuiteError(MSG_DB_MOVED, 'db_changed')        # its other cells would go back to what they were then
        return suite_legacy.plan_legacy(str(root), ctx.get('index', index), {DB_LEGACY[name]: saved},
                                       oodle=oodle, progress=progress, cancelled=cancelled)

    res = suite_engine.write_transaction(str(root), backups_dir, kind, note, planner, oodle=oodle,
                                         progress=progress, cancelled=cancelled, **tx)
    out = dict(res)
    out.update({'db_name': name, 'bytes': len(saved), 'touched': touched})
    return out


def can_copy_five(source_kind='', db_name=''):
    """True only when the open source is the game nhl_game database (C-m5)."""
    return str(source_kind or '') == 'game' and str(db_name or '') == 'nhl_game'


def copy_five_problem(source_kind='', db_name=''):
    """The plain refusal when copy_five is not allowed for the current source."""
    return '' if can_copy_five(source_kind, db_name) else MSG_COPY_FIVE


def _roster_tag_for(name, tables, meta=None):
    """Resolve a roster table name (meta display name or 4-char tag) to a present tag."""
    if name in tables:
        return name
    info = _coerce_meta(meta) or {}
    for tag, entry in info.items():
        if (tag == name or (isinstance(entry, dict) and entry.get('name') == name)) and tag in tables:
            return tag
    return name


def copy_roster_tables(src_db, dst_db, meta=None):
    """Copy the two roster tables from src to dst; returns (new_dst_bytes, touched_tags)."""
    src_raw = _as_bytes(src_db)
    dst_raw = _as_bytes(dst_db)
    try:
        src_tables = codec.tables(src_raw)
        dst_tables = codec.tables(dst_raw)
    except SlotError as exc:
        raise SuiteError(MSG_DB_DAMAGED.format(why=_first_sentence(str(exc))), 'db_damaged') from exc
    work = bytearray(dst_raw)
    for canonical in ROSTER_TABLES:
        src_tag = _roster_tag_for(canonical, src_tables, meta)
        dst_tag = _roster_tag_for(canonical, dst_tables, meta)
        in_src = src_tag in src_tables
        in_dst = dst_tag in dst_tables
        if in_src and in_dst:
            if src_tag != dst_tag:
                raise SuiteError(MSG_FIVE_LAYOUT.format(table=canonical), 'layout')
            work = copy_table(src_raw, work, src_tag)
        elif in_src or in_dst:
            raise SuiteError(MSG_FIVE_LAYOUT.format(table=canonical), 'layout')
    out, touched = save_db(work, dst_raw)
    return out, touched


def _copy_stats(src_db, meta=None):
    tables = _table_map(src_db)
    out = {}
    for canonical in ROSTER_TABLES:
        tag = _roster_tag_for(canonical, tables, meta)
        out[canonical] = tables[tag].count if tag in tables else 0
    return out


def plan_copy_five(root, index, buf, original, db_name='nhl_game', *, source_kind='game',
                   oodle=None, progress=None, cancelled=None, meta=None):
    """Read the other four DBs and prepare the edited bytes for one legacy transaction (pure)."""
    if not can_copy_five(source_kind, db_name):
        raise SuiteError(MSG_COPY_FIVE, 'copy_five')
    if len(buf) != len(original):
        raise SuiteError(MSG_DB_SIZE, 'db_size')
    from . import suite_legacy
    if meta is None:
        try:
            found = find_meta(root, index, oodle=oodle, write_cache=False)
            meta = found.get('meta') or None
        except SuiteError:
            meta = None
    main_saved, main_touched = save_db(buf, original)
    files = {DB_LEGACY['nhl_game']: main_saved}
    stats = _copy_stats(main_saved, meta=meta)
    touched_all = {'nhl_game': main_touched}
    for other in DB_NAMES[1:]:
        _cancel(cancelled)
        other_orig = suite_legacy.read_legacy(str(root), index, DB_LEGACY[other], oodle=oodle)
        other_new, touched = copy_roster_tables(main_saved, other_orig, meta=meta)
        files[DB_LEGACY[other]] = other_new
        touched_all[other] = touched
    return {'files': files, 'stats': stats, 'touched': touched_all, 'main': main_saved}


# Convenience aliases for callers that use shorter source/engine names.
parse_meta_xml = parse_meta
read_meta = load_meta
open_file = open_file_db
read_file = read_file_db
save_file = save_file_db
read_game = read_game_db
open_game = open_game_db
save_game = save_game_db


def copy_five(root, index, buf, original, db_name='nhl_game', *, source_kind='game',
              backups_dir=None, oodle=None, progress=None, cancelled=None, meta=None, **tx):
    """Copy exhibitionplayerbiotable/exhibitionteams from nhl_game into the other four DBs."""
    if not can_copy_five(source_kind, db_name):
        raise SuiteError(MSG_COPY_FIVE, 'copy_five')
    data = plan_copy_five(root, index, buf, original, db_name=db_name, source_kind=source_kind,
                          oodle=oodle, progress=progress, cancelled=cancelled, meta=meta)
    files = data['files']
    from . import suite_engine, suite_legacy
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    kind = tx.pop('kind', 'db')
    note = tx.pop('note', 'Copy the roster tables into the other four databases')

    def planner(ctx):
        return suite_legacy.plan_legacy(str(root), ctx.get('index', index), files, oodle=oodle,
                                       progress=progress, cancelled=cancelled)

    res = suite_engine.write_transaction(str(root), backups_dir, kind, note, planner, oodle=oodle,
                                         progress=progress, cancelled=cancelled, **tx)
    out = dict(res)
    out.update({'stats': data['stats'], 'touched': data['touched']})
    return out
