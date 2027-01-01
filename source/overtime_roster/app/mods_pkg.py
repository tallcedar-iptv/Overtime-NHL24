"""Centre Ice mod packages (`.cimspkg`, CIMSPKG1): strict reader, validator and our own manifest snapshot.

Stdlib + `durable` only: no nhl24_core, no Controller, no Part. Reads the user's local package header, manifest and
trailer only; blobs are checked for tiling here and inflated only at apply. Format 2 (mods_slim.py) copies from the
player's own game what it can and may bring one file outside the game folders: user\\patches\\nhl24.xml. No payload bytes are copied into the
snapshot. docs/CONTRACT.md "Mods"; credit: Centre Ice Mods for the package format.
"""
import hashlib
import json
import os
import re
import struct
import zlib

from . import durable

MAGIC = b'CIMSPKG1'
MIN_MANIFEST, MAX_MANIFEST = 2, 64 * 1024 * 1024
MAX_FILES = 10000
MAX_ENTRY_SIZE = 1 << 40          # 1 TiB
MAX_PACKAGE_BYTES = 1 << 46       # 64 TiB sanity bound on file size
HASH_RE = re.compile(r'^[0-9a-fA-F]{64}$')

TOP_KEYS = {'Format', 'Name', 'Version', 'Created', 'Notes', 'Requires', 'Files'}
TOP_REQUIRED = {'Format', 'Name', 'Version', 'Files'}
ENTRY_KEYS = {'Path', 'Action', 'StockSize', 'StockSha256', 'ModSize', 'ModSha256', 'BlobOffset', 'BlobLength', 'Ranges'}
ACTIONS = ('patch', 'add', 'put', 'delete')
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
SUFFIXES = ('eboot.bin', '.orig', '.ot24-mod-new', '.ot24-mod-restore')
PATCH_FILE = 'user\\patches\\nhl24.xml'          # the gameplay values a format 2 package may bring
PATCH_FOLDERS = ('user', 'user\\patches')
TOP_KEYS_2 = TOP_KEYS | {'Sources', 'Streams', 'OpList'}
ENTRY_KEYS_2 = (ENTRY_KEYS - {'BlobOffset', 'BlobLength'}) | {'Ops'}
SOURCE_KEYS = {'Path', 'Size', 'Sha256', 'UsedSha256'}
PART_KEYS = {'Offset', 'Length', 'Size'}
MAX_STREAMS = 4096
OP_SIZE = 15                        # bytes of one step of a format 2 package
MAX_OP_LIST = 256 * 1024 * 1024


class ModsError(Exception):
    """Plain sentence for the player (code in .code where useful)."""

    def __init__(self, message, code=''):
        super().__init__(message)
        self.code = code


def _is_int(value):
    return type(value) is int


def _bad(why):
    raise ModsError(f'This mod package has a bad manifest ({why}).')


def _not_pkg():
    raise ModsError('This is not a .cimspkg mod package.')


def _incomplete():
    raise ModsError('This mod package is incomplete (truncated download?).')


def _newer():
    raise ModsError('This mod package uses a newer format than this app can read.')


def check_rel_path(path, *, folder=False):
    """The normalized backslash path, or ModsError('This mod package has an unsafe path: <p>.')."""
    original = path
    if not isinstance(path, str) or not path.strip():
        raise ModsError(f'This mod package has an unsafe path: {original}.')
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        raise ModsError(f'This mod package has an unsafe path: {original}.')
    norm = path.replace('/', '\\')
    if norm.startswith('\\') or ':' in norm or (len(norm) >= 2 and norm[1] == ':'):
        raise ModsError(f'This mod package has an unsafe path: {original}.')
    for seg in norm.split('\\'):
        if seg in ('', '.', '..') or seg.endswith('.') or seg.endswith(' '):
            raise ModsError(f'This mod package has an unsafe path: {original}.')
        if seg.split('.')[0].upper() in RESERVED:
            raise ModsError(f'This mod package has an unsafe path: {original}.')
    low = norm.lower()
    if low == PATCH_FILE or (folder and low in PATCH_FOLDERS):
        return norm
    if not (low.startswith('game\\') or low.startswith('game-update\\')):
        raise ModsError(f'This mod package has an unsafe path: {original}.')
    if low.endswith(SUFFIXES):
        raise ModsError(f'This mod package has an unsafe path: {original}.')
    if low in ('game\\package.mft', 'game-update\\package.mft', 'game\\sce_sys', 'game-update\\sce_sys') \
            or low.startswith('game\\sce_sys\\') or low.startswith('game-update\\sce_sys\\'):
        raise ModsError(f'This mod package has an unsafe path: {original}.')
    return norm


def saved_bytes(entry, actual_size=None):
    """The bytes a backup keeps for one entry (stage 02 §5.3/§6.3)."""
    action = entry.get('action')
    stock = entry.get('stock_size', 0)
    mod = entry.get('mod_size', 0)
    if action == 'add':
        return 0
    if action == 'delete':
        return stock
    if action == 'put':
        return int(actual_size) if actual_size is not None else 0
    # patch: the ranged spans clamped to the stock file, plus the tail when the file shrinks
    total = 0
    for span in entry.get('ranges') or ():
        off, length = span[0], span[1]
        start = max(0, min(off, stock))
        end = max(0, min(off + length, stock))
        total += max(0, end - start)
    if stock > mod:
        total += max(0, stock - max(mod, 0))
    return total


def _manifest_sha(manifest_bytes):
    return hashlib.sha256(manifest_bytes).hexdigest()


def _read_header_footer(path):
    """(size, manifest_start, manifest_bytes) reading only the header, footer and manifest; raises ModsError."""
    try:
        size = os.path.getsize(path)
    except OSError:
        _not_pkg()
    if size < 24:
        _not_pkg()
    if size > MAX_PACKAGE_BYTES:
        _bad('size')
    try:
        with open(path, 'rb') as f:
            head = f.read(8)
            if head != MAGIC:
                _not_pkg()
            f.seek(size - 16)
            tail = f.read(16)
            if len(tail) != 16 or tail[8:16] != MAGIC:
                _incomplete()
            n = struct.unpack('<q', tail[:8])[0]
            if n < MIN_MANIFEST or n > MAX_MANIFEST or 8 + n + 16 > size:
                _incomplete()
            manifest_start = size - 16 - n
            if manifest_start < 8:
                _incomplete()
            f.seek(manifest_start)
            manifest = f.read(n)
            if len(manifest) != n:
                _incomplete()
            return size, manifest_start, manifest, head
    except ModsError:
        raise
    except OSError:
        _not_pkg()


def _parse_manifest(manifest):
    try:
        text = manifest.decode('utf-8')
    except UnicodeDecodeError:
        _bad('not UTF-8')
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        _bad('not JSON')
    if not isinstance(raw, dict):
        _bad('not an object')
    unknown = set(raw) - (TOP_KEYS_2 if raw.get('Format') == 2 else TOP_KEYS)
    if unknown:
        _bad(f'unknown key {sorted(unknown)[0]}')
    for key in TOP_REQUIRED | (TOP_KEYS_2 - TOP_KEYS if raw.get('Format') == 2 else set()):
        if key not in raw:
            _bad(f'missing {key}')
    fmt = raw['Format']
    if not _is_int(fmt):
        _bad('Format is not an integer')
    if fmt < 1:
        _bad('format')
    if fmt not in (1, 2):
        _newer()
    if not isinstance(raw['Name'], str) or not isinstance(raw['Version'], str):
        _bad('name or version is not text')
    if not raw['Name'].strip() or not raw['Version'].strip():
        raise ModsError('This mod package has a bad manifest (no name or version).')
    texts = {}
    for key in ('Created', 'Notes', 'Requires'):
        value = raw.get(key, '')
        if not isinstance(value, str):
            _bad(f'{key} is not text')
        texts[key] = value
    files = raw['Files']
    if not isinstance(files, list):
        _bad('Files is not a list')
    if len(files) < 1:
        raise ModsError('This mod package has a bad manifest (no files).')
    if len(files) > MAX_FILES:
        raise ModsError('This mod package has a bad manifest (too many files).')
    return raw, texts, files


def _norm_hash(value, label, path):
    if value is None:
        return None
    if not isinstance(value, str) or not HASH_RE.match(value):
        _bad(f'bad {label} for {path}')
    return value.lower()


def _check_ranges_rules(entry, path_message):
    """Range and blob_length rules; raises the overlapping/out-of-range message for `path_message`."""
    mod = entry['mod_size']
    ranges = entry['ranges']
    blob_length = entry['blob_length']
    if (blob_length == 0) != (len(ranges) == 0):
        raise ModsError(f'This mod package has overlapping or out-of-range file data: {path_message}.')
    if not ranges:
        if mod != 0:
            raise ModsError(f'This mod package has overlapping or out-of-range file data: {path_message}.')
        return 0
    prev_end = None
    total = 0
    for off, length in ranges:
        if off < 0 or length <= 0 or off + length > mod:
            raise ModsError(f'This mod package has overlapping or out-of-range file data: {path_message}.')
        if prev_end is not None and off <= prev_end:
            raise ModsError(f'This mod package has overlapping or out-of-range file data: {path_message}.')
        prev_end = off + length
        total += length
    return total


def _validate_entry(raw, index, normal_paths, original_paths, fmt=1):
    keys = None
    if isinstance(raw, dict):
        keys = set(raw) if fmt == 1 else set(raw) - {'KeepSha256'}
    if keys != (ENTRY_KEYS if fmt == 1 else ENTRY_KEYS_2):
        _bad('wrong entry keys')
    p = raw['Path']
    if not isinstance(p, str):
        _bad('path is not text')
    norm = check_rel_path(p)
    low = norm.lower()
    if low in normal_paths:
        raise ModsError(f'This mod package has a bad manifest (two entries for {original_paths[low] or p}).')
    normal_paths[low] = norm
    original_paths[low] = p
    action = raw['Action']
    if not isinstance(action, str) or action not in ACTIONS:
        raise ModsError(f'This mod package has a bad manifest (unknown action {action} for {p}).')
    if norm.lower() == PATCH_FILE and (fmt == 1 or action not in ('add', 'put')):
        raise ModsError(f'This mod package has an unsafe path: {p}.')
    if fmt == 2:
        if not _is_int(raw['Ops']) or not 0 <= raw['Ops'] <= MAX_OP_LIST // OP_SIZE:
            _bad('Ops is not a count')
        _norm_hash(raw.get('KeepSha256'), 'KeepSha256', p)
        # the data is not one blob per file: nominal values that keep the blob rules true
        raw = dict(raw, BlobOffset=8, BlobLength=1 if raw['Ranges'] else 0)
    for key in ('StockSize', 'ModSize', 'BlobOffset', 'BlobLength'):
        if not _is_int(raw[key]):
            _bad(f'{key} is not an integer')
    stock_size, mod_size = raw['StockSize'], raw['ModSize']
    blob_offset, blob_length = raw['BlobOffset'], raw['BlobLength']
    if not (0 <= stock_size <= MAX_ENTRY_SIZE) or not (0 <= mod_size <= MAX_ENTRY_SIZE):
        _bad('size out of range')
    if blob_offset < 8 or blob_length < 0 or blob_length > MAX_ENTRY_SIZE:
        _bad('blob offset or length out of range')
    stock_sha = _norm_hash(raw['StockSha256'], 'StockSha256', p)
    mod_sha = _norm_hash(raw['ModSha256'], 'ModSha256', p)
    ranges_raw = raw['Ranges']
    if not isinstance(ranges_raw, list):
        _bad('Ranges is not a list')
    ranges = []
    for r in ranges_raw:
        if not isinstance(r, (list, tuple)) or len(r) != 2 or not _is_int(r[0]) or not _is_int(r[1]):
            _bad('Ranges is not a list of [offset, length]')
        ranges.append([r[0], r[1]])
    # per-action required fields (M7)
    if action in ('patch', 'add', 'put') and mod_size <= 0:
        _bad(f'bad size for {action} {p}')
    if action == 'patch':
        if stock_size <= 0 or stock_sha is None or mod_sha is None:
            _bad(f'patch needs stock and mod hashes for {p}')
    elif action == 'add':
        if stock_size != 0 or stock_sha is not None or mod_sha is None or ranges != [[0, mod_size]]:
            _bad(f'add has wrong stock or mod fields for {p}')
    elif action == 'put':
        if stock_size != 0 or stock_sha is not None or mod_sha is None:
            _bad(f'put has wrong stock fields for {p}')
    elif action == 'delete':
        if stock_size <= 0 or stock_sha is None or mod_size != 0 or mod_sha is not None \
                or blob_length != 0 or ranges != []:
            _bad(f'delete has wrong fields for {p}')
    entry = {
        'id': index, 'path': norm, 'action': action,
        'stock_size': stock_size, 'stock_sha256': stock_sha,
        'mod_size': mod_size, 'mod_sha256': mod_sha,
        'blob_offset': blob_offset, 'blob_length': blob_length,
        'ranges': ranges, 'range_bytes': 0, 'backup_bytes': None, 'feature': None,
    }
    range_bytes = _check_ranges_rules(entry, p)
    if action == 'delete' and (ranges != [] or mod_size != 0):
        raise ModsError(f'This mod package has overlapping or out-of-range file data: {p}.')
    entry['range_bytes'] = range_bytes
    if fmt == 2:
        entry['blob_length'] = range_bytes
        entry['ops'] = raw['Ops']
    if action == 'put':
        entry['backup_bytes'] = None
    else:
        entry['backup_bytes'] = saved_bytes(entry)
    return entry


def _part(value, start, end):
    """One packed stretch of a format 2 package, inside [start, end)."""
    if not isinstance(value, dict) or set(value) != PART_KEYS or not all(_is_int(value[k]) for k in PART_KEYS):
        _bad('packed data')
    out = {k.lower(): value[k] for k in PART_KEYS}
    if out['offset'] < start or out['length'] <= 0 or out['offset'] + out['length'] > end \
            or not 0 < out['size'] <= MAX_ENTRY_SIZE:
        _bad('packed data')
    return out


def _slim_parts(raw, entries, manifest_start):
    """Sources, streams and step list of a format 2 manifest; the packed stretches tile [8, manifest_start)."""
    streams_raw, sources_raw = raw['Streams'], raw['Sources']
    if not isinstance(streams_raw, list) or len(streams_raw) > MAX_STREAMS:
        _bad('packed data')
    if not isinstance(sources_raw, list) or len(sources_raw) > MAX_FILES:
        _bad('Sources is not a list')
    streams = [_part(s, 8, manifest_start) for s in streams_raw]
    op_list = _part(raw['OpList'], 8, manifest_start)
    expected = 8
    for part in streams + [op_list]:
        if part['offset'] != expected:
            raise ModsError('This mod package has overlapping or out-of-range file data: packed data.')
        expected += part['length']
    if expected != manifest_start:
        raise ModsError('This mod package has overlapping or out-of-range file data: packed data.')
    if op_list['size'] != OP_SIZE * sum(e['ops'] for e in entries) or op_list['size'] > MAX_OP_LIST:
        _bad('step list size')
    if sum(s['size'] for s in streams) > sum(e['range_bytes'] for e in entries):
        _bad('packed data size')
    written_whole = {e['path'].lower() for e in entries if e['action'] in ('add', 'put')}
    sources, seen = [], set()
    for item in sources_raw:
        if not isinstance(item, dict) or set(item) != SOURCE_KEYS:
            _bad('wrong source keys')
        norm = check_rel_path(item['Path'])
        low = norm.lower()
        if low == PATCH_FILE or low in seen or low in written_whole:
            raise ModsError(f'This mod package has an unsafe path: {item["Path"]}.')
        seen.add(low)
        sha = _norm_hash(item['Sha256'], 'Sha256', norm)
        used = _norm_hash(item['UsedSha256'], 'UsedSha256', norm)
        if not _is_int(item['Size']) or not 0 <= item['Size'] <= MAX_ENTRY_SIZE or sha is None or used is None:
            _bad(f'bad source {norm}')
        sources.append({'path': norm, 'size': item['Size'], 'sha256': sha, 'used_sha256': used})
    return {'sources': sources, 'streams': streams, 'op_list': op_list}


def read_package(path):
    """Read and strictly validate a CIMSPKG1 package. No writes."""
    path = os.path.abspath(str(path))
    size, manifest_start, manifest, _head = _read_header_footer(path)
    raw, texts, files = _parse_manifest(manifest)
    normal_paths, original_paths = {}, {}
    entries = []
    for i, item in enumerate(files):
        entries.append(_validate_entry(item, i, normal_paths, original_paths, raw['Format']))
    slim = None
    if raw['Format'] == 2:
        slim = _slim_parts(raw, entries, manifest_start)
    else:
        # blob region tiling: entries in manifest order exactly cover [8, manifest_start)
        expected = 8
        for e in entries:
            if e['blob_offset'] != expected:
                raise ModsError(f'This mod package has overlapping or out-of-range file data: {path}.')
            expected += e['blob_length']
        if expected != manifest_start:
            raise ModsError(f'This mod package has overlapping or out-of-range file data: {path}.')
    try:
        st = os.stat(path)
    except OSError:
        _not_pkg()
    totals = {
        'files': len(entries),
        'patch': sum(1 for e in entries if e['action'] == 'patch'),
        'add': sum(1 for e in entries if e['action'] == 'add'),
        'put': sum(1 for e in entries if e['action'] == 'put'),
        'delete': sum(1 for e in entries if e['action'] == 'delete'),
        'stock_bytes': sum(e['stock_size'] for e in entries),
        'mod_bytes': sum(e['mod_size'] for e in entries),
        'growth': sum(max(0, e['mod_size'] - e['stock_size'])
                      for e in entries if e['action'] != 'delete'),
        'blob_bytes': sum(e['blob_length'] for e in entries),
        'range_bytes': sum(e['range_bytes'] for e in entries),
    }
    if slim:
        totals['fresh_bytes'] = sum(s['size'] for s in slim['streams'])      # unpacked beside the backup
        totals['blob_bytes'] = sum(s['length'] for s in slim['streams']) + slim['op_list']['length']
    package = {
        'format': raw['Format'], 'name': raw['Name'], 'version': raw['Version'],
        'created': texts['Created'], 'notes': texts['Notes'], 'requires': texts['Requires'],
        'package': {'path': path, 'size': size, 'mtime_ns': st.st_mtime_ns,
                    'manifest_sha256': _manifest_sha(manifest), 'file_sha256': None},
        'entries': entries, 'totals': totals,
    }
    if slim:
        package['slim'] = slim
    return package


IDENTITY_MESSAGE = 'The mod package changed or is no longer there. Pick it again in the Mods tab.'


def verify_package_identity(path, package_or_snapshot):
    """Cheap identity check: file size and manifest SHA-256 (mtime alone ignored). Reads no blobs."""
    try:
        want = package_or_snapshot['package']
        want_size, want_sha = want['size'], want['manifest_sha256']
        size, _start, manifest, _head = _read_header_footer(path)
        if size != want_size or _manifest_sha(manifest) != want_sha:
            raise ModsError(IDENTITY_MESSAGE, code='identity')
    except ModsError as err:
        if err.code == 'identity':
            raise
        raise ModsError(IDENTITY_MESSAGE, code='identity') from err
    except (OSError, KeyError, TypeError, ValueError):
        raise ModsError(IDENTITY_MESSAGE, code='identity')


def snapshot_model(package):
    """Our own JSON-able manifest snapshot from a Package: no payload bytes."""
    out = {
        'schema': 1,
        'name': package['name'],
        'version': package['version'],
        'created': package.get('created', ''),
        'notes': package.get('notes', ''),
        'requires': package.get('requires', ''),
        'package': {k: package['package'][k] for k in ('path', 'size', 'mtime_ns', 'manifest_sha256')},
        'entries': [dict(e, ranges=[list(r) for r in e['ranges']]) for e in package['entries']],
        'totals': dict(package.get('totals') or {}),
    }
    if package.get('format') == 2:
        out['format'] = 2
    return out


SNAPSHOT_BAD = 'The saved mod package information could not be read. Pick the package again.'


def save_snapshot(snapshot, folder):
    """Write <folder>/<manifest_sha256>.json through temp + durable.replace. Creates only `folder`."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{snapshot['package']['manifest_sha256']}.json")
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(snapshot, f, indent=1)
        durable.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return path


def _check_snapshot_entry(raw, normal_paths, original_paths):
    if not isinstance(raw, dict):
        raise ModsError(SNAPSHOT_BAD)
    need = {'id', 'path', 'action', 'stock_size', 'stock_sha256', 'mod_size', 'mod_sha256',
            'blob_offset', 'blob_length', 'ranges', 'range_bytes', 'backup_bytes', 'feature'}
    if not need.issubset(raw):
        raise ModsError(SNAPSHOT_BAD)
    try:
        p = raw['path']
        if not isinstance(p, str):
            raise ModsError(SNAPSHOT_BAD)
        norm = check_rel_path(p)
    except ModsError:
        raise ModsError(SNAPSHOT_BAD)
    low = norm.lower()
    if low in normal_paths:
        raise ModsError(SNAPSHOT_BAD)
    normal_paths[low] = norm
    original_paths[low] = p
    if raw['action'] not in ACTIONS or not _is_int(raw['id']) or not _is_int(raw['stock_size']) \
            or not _is_int(raw['mod_size']) or not _is_int(raw['blob_offset']) or not _is_int(raw['blob_length']) \
            or not _is_int(raw['range_bytes']) or not _is_int(raw['id']):
        raise ModsError(SNAPSHOT_BAD)
    if not (0 <= raw['stock_size'] <= MAX_ENTRY_SIZE) or not (0 <= raw['mod_size'] <= MAX_ENTRY_SIZE):
        raise ModsError(SNAPSHOT_BAD)
    if raw['blob_offset'] < 8 or raw['blob_length'] < 0 or raw['blob_length'] > MAX_ENTRY_SIZE:
        raise ModsError(SNAPSHOT_BAD)
    for key in ('stock_sha256', 'mod_sha256'):
        value = raw[key]
        if value is not None and (not isinstance(value, str) or not HASH_RE.match(value)):
            raise ModsError(SNAPSHOT_BAD)
    if raw['feature'] is not None and not isinstance(raw['feature'], str):
        raise ModsError(SNAPSHOT_BAD)
    ranges = raw['ranges']
    if not isinstance(ranges, list):
        raise ModsError(SNAPSHOT_BAD)
    clean = []
    for r in ranges:
        if not isinstance(r, (list, tuple)) or len(r) != 2 or not _is_int(r[0]) or not _is_int(r[1]):
            raise ModsError(SNAPSHOT_BAD)
        clean.append([r[0], r[1]])
    entry = dict(raw)
    entry['path'] = norm
    entry['ranges'] = clean
    action = entry['action']
    if action in ('patch', 'add', 'put') and entry['mod_size'] <= 0:
        raise ModsError(SNAPSHOT_BAD)
    if action == 'patch':
        if entry['stock_size'] <= 0 or entry['stock_sha256'] is None or entry['mod_sha256'] is None:
            raise ModsError(SNAPSHOT_BAD)
    elif action == 'add':
        if entry['stock_size'] != 0 or entry['stock_sha256'] is not None or entry['mod_sha256'] is None \
                or clean != [[0, entry['mod_size']]]:
            raise ModsError(SNAPSHOT_BAD)
    elif action == 'put':
        if entry['stock_size'] != 0 or entry['stock_sha256'] is not None or entry['mod_sha256'] is None:
            raise ModsError(SNAPSHOT_BAD)
    elif action == 'delete':
        if entry['stock_size'] <= 0 or entry['stock_sha256'] is None or entry['mod_size'] != 0 \
                or entry['mod_sha256'] is not None or entry['blob_length'] != 0 or clean != []:
            raise ModsError(SNAPSHOT_BAD)
    try:
        _check_ranges_rules(entry, p)
    except ModsError:
        raise ModsError(SNAPSHOT_BAD)
    if entry['range_bytes'] != sum(r[1] for r in clean):
        raise ModsError(SNAPSHOT_BAD)
    if entry['backup_bytes'] is not None and (not _is_int(entry['backup_bytes']) or entry['backup_bytes'] < 0):
        raise ModsError(SNAPSHOT_BAD)
    return entry


def load_snapshot(path):
    """Read and re-validate our own snapshot; bad -> ModsError(SNAPSHOT_BAD)."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):
        raise ModsError(SNAPSHOT_BAD)
    try:
        if not isinstance(data, dict) or data.get('schema') != 1:
            raise ModsError(SNAPSHOT_BAD)
        for key in ('name', 'version', 'created', 'notes', 'requires'):
            if not isinstance(data.get(key), str):
                raise ModsError(SNAPSHOT_BAD)
        pkg = data.get('package')
        if not isinstance(pkg, dict):
            raise ModsError(SNAPSHOT_BAD)
        if not isinstance(pkg.get('path'), str) or not pkg['path'].strip() \
                or not _is_int(pkg.get('size')) or not _is_int(pkg.get('mtime_ns')) \
                or not isinstance(pkg.get('manifest_sha256'), str) or not HASH_RE.match(pkg['manifest_sha256']):
            raise ModsError(SNAPSHOT_BAD)
        files = data.get('entries')
        if not isinstance(files, list) or not files:
            raise ModsError(SNAPSHOT_BAD)
        normal_paths, original_paths = {}, {}
        entries = [_check_snapshot_entry(item, normal_paths, original_paths) for item in files]
        totals = data.get('totals')
        if not isinstance(totals, dict) or not all(_is_int(totals.get(k)) for k in
                                                   ('files', 'patch', 'add', 'put', 'delete', 'stock_bytes',
                                                    'mod_bytes', 'growth', 'blob_bytes', 'range_bytes')):
            raise ModsError(SNAPSHOT_BAD)
        return {**data, 'package': {k: pkg[k] for k in ('path', 'size', 'mtime_ns', 'manifest_sha256')},
                'entries': entries, 'totals': dict(totals)}
    except ModsError:
        raise ModsError(SNAPSHOT_BAD)
    except (KeyError, TypeError, ValueError):
        raise ModsError(SNAPSHOT_BAD)
