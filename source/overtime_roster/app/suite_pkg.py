"""Suite package builder and inspect (`.cimspkg`, CIMSPKG1).

Compares a stock NHL24PC tree with a modded tree (only `game\\` and `game-UPDATE\\`), writes a
strict CIMSPKG1 package with raw-DEFLATE blobs and Overtime's own `INSTALL GUIDE.txt`, and reads
the result back with `mods_pkg.read_package` before reporting success. Never copies Centre Ice's
installer, never zips, never bundles game data, never writes outside the chosen output folder.

Headless and stdlib only: no Controller, no Part, no network. Credit: Centre Ice Mods for the
package format. docs/CONTRACT.md "Suite"; formats-and-engine.md section 12.
"""
import hashlib
import json
import os
import stat
import time
import zlib

from . import durable, mods_pkg, suite_common
from .suite_common import Cancelled, SuiteError

CHUNK = 1024 * 1024
MERGE_GAP = 4096
MAX_CHANGED_FILES = 10000
MAX_FILES = MAX_CHANGED_FILES
DEFAULT_REQUIRES = 'NHL24PC V3.2 with US 01.00 and the US 1.60 update'
ROOTS = ('game', 'game-UPDATE')

MSG_BAD_MODDED = 'The modded folder is not an NHL24PC folder (no game\\eboot.bin).'
MSG_BAD_STOCK = 'Pick a fresh stock NHL24PC folder (game\\eboot.bin and game\\Data).'
MSG_SAME_FOLDER = 'Stock and modded must be different folders.'
MSG_BAD_NAME = ('Name and version can\'t be empty, end in a dot or space, or hold \\ / : * ? " < > | or '
                'reserved Windows names.')
MSG_NO_OUTPUT = 'Pick an output folder.'
MSG_NO_OUTPUT_DIR = 'That folder is not there.'
MSG_TOO_MANY = 'The modded folder has too many changed files ({n}); a package holds at most 10000.'
MSG_NOTHING = 'Nothing in the modded folder differs from stock.'
MSG_EMPTY_NEW = 'An empty new file cannot be packed: {path}.'
MSG_EMPTY_MODDED = 'An empty file in the modded folder cannot be packed: {path}.'
MSG_READBACK = 'The built package could not be read back: {why}'
MSG_SKIP = 'Skipped {path}: a package may not change this file.'
MSG_CHANGED = 'The modded folder changed while it was being packed. Nothing was written.'

_BAD_CHARS = '\\/:*?"<>|'
_RESERVED = frozenset(
    {'CON', 'PRN', 'AUX', 'NUL'}
    | {f'COM{i}' for i in range(1, 10)}
    | {f'LPT{i}' for i in range(1, 10)}
)

GUIDE_NO_INSTALLER = 'Overtime does not include the Centre Ice installer or any game files.'
GUIDE_MODS_SENTENCE = "Install this package with Overtime's Mods tab."
GUIDE_COPY_SENTENCE = ('Install this package by copying its changed files into an NHL24PC folder, or '
                       'with a later Overtime version.')


def _cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


def _say(progress, text, done=None, total=None):
    if progress is not None:
        try:
            progress(text, done, total)
        except TypeError:
            progress(text)


def _is_reparse(st):
    try:
        if hasattr(st, 'st_file_attributes'):
            return bool(st.st_file_attributes & 0x400)
        return stat.S_ISLNK(st.st_mode)
    except Exception:  # noqa: BLE001
        return False


def _plain_regular(path):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if os.path.islink(path) or _is_reparse(st) or not stat.S_ISREG(st.st_mode):
        return False
    return True


# --- validation -------------------------------------------------------------------------------------------------------
def _shape(root, message):
    root = os.path.abspath(str(root or ''))
    if not root or not os.path.isfile(os.path.join(root, 'game', 'eboot.bin')) \
            or not os.path.isdir(os.path.join(root, 'game', 'Data')):
        raise SuiteError(message, 'shape')
    return root


def valid_name_part(text):
    if not isinstance(text, str) or not text:
        return False
    if text.strip() != text or text.endswith('.'):
        return False
    if any(ch in _BAD_CHARS or ord(ch) < 32 or ord(ch) == 127 for ch in text):
        return False
    if text.split('.')[0].strip().upper() in _RESERVED:
        return False
    return True


def _validate_name_version(name, version):
    if not valid_name_part(name) or not valid_name_part(version):
        raise SuiteError(MSG_BAD_NAME, 'name')


def _validate_roots(stock_root, modded_root):
    modded = _shape(modded_root, MSG_BAD_MODDED)
    stock = _shape(stock_root, MSG_BAD_STOCK)
    try:
        same = os.path.samefile(stock, modded)
    except OSError:
        same = os.path.normcase(stock) == os.path.normcase(modded)
    if same:
        raise SuiteError(MSG_SAME_FOLDER, 'same')
    return stock, modded


# --- tree walk and diff -----------------------------------------------------------------------------------------------
def _walk(root, log, logged_skips):
    found = {}

    def skip(rel):
        key = rel.lower()
        if key not in logged_skips:
            logged_skips.add(key)
            line = MSG_SKIP.format(path=rel)
            log.append(line)

    for top in ROOTS:
        base = os.path.join(root, top)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            # Never follow links or Windows reparse points out of the tree.
            keep = []
            for d in dirnames:
                dp = os.path.join(dirpath, d)
                try:
                    st = os.lstat(dp)
                except OSError:
                    continue
                if os.path.islink(dp) or _is_reparse(st) or not stat.S_ISDIR(st.st_mode):
                    continue
                keep.append(d)
            dirnames[:] = keep
            for name in filenames:
                abs_path = os.path.join(dirpath, name)
                try:
                    rel = os.path.relpath(abs_path, root).replace('/', '\\')
                except ValueError:
                    continue
                low = rel.lower()
                if not (low.startswith('game\\') or low.startswith('game-update\\')):
                    continue
                if suite_common.is_protected(rel):
                    skip(rel)
                    continue
                if not _plain_regular(abs_path):
                    continue
                found[rel.lower()] = (rel, abs_path)
    return found


def _add_span(ranges, start, end, gap=MERGE_GAP):
    if end <= start:
        return
    if ranges:
        prev_start, prev_len = ranges[-1]
        prev_end = prev_start + prev_len
        if start <= prev_end + gap:
            if end > prev_end:
                ranges[-1][1] = end - prev_start
            return
    ranges.append([start, end - start])


def _diff_block(a, b, base, ranges):
    n = len(a)
    if a == b:
        return
    step = 65536
    for s in range(0, n, step):
        e = min(n, s + step)
        if a[s:e] == b[s:e]:
            continue
        i = s
        while i < e:
            if a[i] == b[i]:
                i += 1
                continue
            start = i
            i += 1
            while i < e and a[i] != b[i]:
                i += 1
            _add_span(ranges, base + start, base + i)


def _hash_and_diff(stock_path, mod_path):
    stock_size = os.path.getsize(stock_path)
    mod_size = os.path.getsize(mod_path)
    h_stock = hashlib.sha256()
    h_mod = hashlib.sha256()
    ranges = []
    prefix_equal = True
    min_size = min(stock_size, mod_size)
    try:
        with open(stock_path, 'rb') as fs, open(mod_path, 'rb') as fm:
            pos = 0
            while pos < min_size:
                want = min(CHUNK, min_size - pos)
                a = fs.read(want)
                b = fm.read(want)
                if len(a) != want or len(b) != want:
                    raise SuiteError(MSG_CHANGED, 'changed')
                h_stock.update(a)
                h_mod.update(b)
                if a != b:
                    prefix_equal = False
                    _diff_block(a, b, pos, ranges)
                pos += want
            while True:
                a = fs.read(CHUNK)
                if not a:
                    break
                h_stock.update(a)
            while True:
                b = fm.read(CHUNK)
                if not b:
                    break
                h_mod.update(b)
    except OSError as exc:
        raise SuiteError(f'One of the folders could not be read: {exc}.', 'read') from exc
    return {
        'stock_size': stock_size, 'mod_size': mod_size,
        'stock_sha256': h_stock.hexdigest(), 'mod_sha256': h_mod.hexdigest(),
        'prefix_equal': prefix_equal, 'ranges': ranges,
    }


def _describe_changes(stock, modded, log, logged_skips, cancelled=None):
    stock_files = _walk(stock, log, logged_skips)
    mod_files = _walk(modded, log, logged_skips)
    changes = []
    for key in sorted(set(stock_files) | set(mod_files)):
        _cancel(cancelled)
        s = stock_files.get(key)
        m = mod_files.get(key)
        rel = (m or s)[0]
        try:
            norm = mods_pkg.check_rel_path(rel)
        except mods_pkg.ModsError:
            line = MSG_SKIP.format(path=rel)
            if rel.lower() not in logged_skips:
                logged_skips.add(rel.lower())
                log.append(line)
            continue
        if suite_common.is_protected(norm):
            line = MSG_SKIP.format(path=norm)
            if norm.lower() not in logged_skips:
                logged_skips.add(norm.lower())
                log.append(line)
            continue
        if s is not None and m is not None:
            stock_size = os.path.getsize(s[1])
            mod_size = os.path.getsize(m[1])
            if mod_size == 0 and stock_size == 0:
                continue
            if mod_size == 0 and stock_size > 0:
                raise SuiteError(MSG_EMPTY_MODDED.format(path=norm), 'empty')
            if stock_size == 0 and mod_size == 0:
                continue
            pair = _hash_and_diff(s[1], m[1])
            if pair['stock_size'] == pair['mod_size']:
                if pair['prefix_equal']:
                    continue
                ranges = pair['ranges']
                if not ranges:
                    continue
                action = 'patch'
            elif (pair['stock_size'] > 0 and pair['mod_size'] > pair['stock_size']
                  and pair['prefix_equal']):
                ranges = [list(r) for r in pair['ranges']]
                _add_span(ranges, pair['stock_size'], pair['mod_size'])
                action = 'patch'
            else:
                action = 'put'
                ranges = [[0, pair['mod_size']]]
            if action == 'put':
                stock_size_out, stock_sha_out = 0, None
            else:
                stock_size_out, stock_sha_out = pair['stock_size'], pair['stock_sha256']
            changes.append({
                'path': norm, 'abs': m[1], 'action': action,
                'stock_size': stock_size_out,
                'stock_sha256': stock_sha_out,
                'mod_size': pair['mod_size'],
                'mod_sha256': pair['mod_sha256'],
                'ranges': ranges,
            })
        elif m is not None:
            mod_size = os.path.getsize(m[1])
            if mod_size == 0:
                raise SuiteError(MSG_EMPTY_NEW.format(path=norm), 'empty')
            mod_sha = _hash_file(m[1])
            changes.append({
                'path': norm, 'abs': m[1], 'action': 'add',
                'stock_size': 0, 'stock_sha256': None,
                'mod_size': mod_size, 'mod_sha256': mod_sha,
                'ranges': [[0, mod_size]],
            })
        else:
            stock_size = os.path.getsize(s[1])
            if stock_size == 0:
                # The strict CIMSPKG1 reader requires delete stock_size > 0; an empty stock
                # file carries no content to restore, so it is skipped rather than emitted invalid.
                continue
            stock_sha = _hash_file(s[1])
            changes.append({
                'path': norm, 'abs': None, 'action': 'delete',
                'stock_size': stock_size, 'stock_sha256': stock_sha,
                'mod_size': 0, 'mod_sha256': None, 'ranges': [],
            })
    return changes


def _hash_file(path):
    h = hashlib.sha256()
    try:
        with open(path, 'rb') as f:
            while True:
                block = f.read(CHUNK)
                if not block:
                    break
                h.update(block)
    except OSError as exc:
        raise SuiteError(f'One of the folders could not be read: {exc}.', 'read') from exc
    return h.hexdigest()


def _write_blob(out, desc, cancelled):
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    start = out.tell()
    try:
        with open(desc['abs'], 'rb') as f:
            for off, length in desc['ranges']:
                f.seek(off)
                remaining = length
                while remaining > 0:
                    _cancel(cancelled)
                    block = f.read(min(CHUNK, remaining))
                    if not block:
                        raise SuiteError(MSG_CHANGED, 'changed')
                    remaining -= len(block)
                    data = comp.compress(block)
                    if data:
                        out.write(data)
            tail = comp.flush()
            if tail:
                out.write(tail)
    except OSError as exc:
        raise SuiteError(f'One of the folders could not be read: {exc}.', 'read') from exc
    return out.tell() - start


# --- guide ------------------------------------------------------------------------------------------------------------
def _guide_text(name, version, created, notes, requires, counts):
    files, patch, add, put, delete = counts
    lines = [
        'Overtime mod package',
        '====================',
        '',
        f'Name: {name}',
        f'Version: {version}',
        f'Created: {created}',
        f'Notes: {notes}' if notes else 'Notes: (none)',
        '',
        f'Files: {files} changed ({patch} patched, {add} added, {put} replaced, {delete} removed)',
        f'Requires: {requires}',
        '',
        GUIDE_NO_INSTALLER,
        GUIDE_MODS_SENTENCE,
        '',
    ]
    return '\r\n'.join(lines)


def _write_guide(path, text):
    tmp = path + suite_common.TMP_SUFFIX
    try:
        with open(tmp, 'wb') as f:
            f.write(text.encode('utf-8'))
        durable.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# --- build / inspect --------------------------------------------------------------------------------------------------
def build(stock_root, modded_root, output_dir, name, version, notes='', *,
          requires='', now=None, progress=None, cancelled=None):
    """Build `<output>/<Name> <Version>/<Name> <Version>.cimspkg` and `INSTALL GUIDE.txt`."""
    stock, modded = _validate_roots(stock_root, modded_root)
    _validate_name_version(name, version)
    if not output_dir or not str(output_dir).strip():
        raise SuiteError(MSG_NO_OUTPUT, 'output')
    if notes is None:
        notes = ''
    if not isinstance(notes, str) or not isinstance(requires, str):
        raise SuiteError(MSG_BAD_NAME, 'name')
    requires_text = requires or DEFAULT_REQUIRES
    created = now or time.strftime('%Y-%m-%d %H:%M:%S')
    _cancel(cancelled)

    log = []
    logged_skips = set()
    changes = _describe_changes(stock, modded, log, logged_skips, cancelled)
    for line in log:
        _say(progress, line)
    _cancel(cancelled)
    if not changes:
        raise SuiteError(MSG_NOTHING, 'nothing')
    if len(changes) > min(int(MAX_CHANGED_FILES), int(MAX_FILES)):
        raise SuiteError(MSG_TOO_MANY.format(n=len(changes)), 'too_many')

    output_abs = os.path.abspath(str(output_dir))
    folder = os.path.join(output_abs, f'{name} {version}')
    try:
        os.makedirs(output_abs, exist_ok=True)
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise SuiteError(MSG_NO_OUTPUT_DIR, 'output') from exc
    final_path = os.path.join(folder, f'{name} {version}.cimspkg')
    guide_path = os.path.join(folder, 'INSTALL GUIDE.txt')
    tmp_path = final_path + suite_common.TMP_SUFFIX

    total = len(changes)
    entries = []
    counts = {'patch': 0, 'add': 0, 'put': 0, 'delete': 0}
    try:
        with open(tmp_path, 'wb') as out:
            out.write(mods_pkg.MAGIC)
            offset = len(mods_pkg.MAGIC)
            for i, desc in enumerate(changes):
                _cancel(cancelled)
                _say(progress, f'Packing {desc["path"]}', i, total)
                action = desc['action']
                counts[action] += 1
                if action == 'delete':
                    blob_length = 0
                else:
                    blob_offset = out.tell()
                    if blob_offset != offset:
                        raise SuiteError(MSG_CHANGED, 'changed')
                    blob_length = _write_blob(out, desc, cancelled)
                    offset = out.tell()
                if action == 'delete':
                    blob_offset = offset
                stock_sha = desc['stock_sha256'] if action in ('patch', 'delete') else None
                mod_sha = desc['mod_sha256'] if action in ('patch', 'add', 'put') else None
                ranges = [list(r) for r in desc['ranges']] if action != 'delete' else []
                entries.append({
                    'Path': desc['path'],
                    'Action': action,
                    'StockSize': int(desc['stock_size']),
                    'StockSha256': stock_sha,
                    'ModSize': int(desc['mod_size']),
                    'ModSha256': mod_sha,
                    'BlobOffset': int(blob_offset),
                    'BlobLength': int(blob_length),
                    'Ranges': ranges,
                })
            manifest = {
                'Format': 1,
                'Name': name,
                'Version': version,
                'Created': created,
                'Notes': notes,
                'Requires': requires_text,
                'Files': entries,
            }
            manifest_bytes = json.dumps(manifest, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            out.write(manifest_bytes)
            out.write(int(len(manifest_bytes)).to_bytes(8, 'little', signed=True))
            out.write(mods_pkg.MAGIC)
            out.flush()
            os.fsync(out.fileno())
        _cancel(cancelled)
        durable.replace(tmp_path, final_path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise

    try:
        pkg = mods_pkg.read_package(final_path)
    except Exception as exc:  # noqa: BLE001
        try:
            os.remove(final_path)
        except OSError:
            pass
        raise SuiteError(MSG_READBACK.format(why=str(exc)), 'readback') from exc
    if pkg['totals']['files'] != len(entries):
        try:
            os.remove(final_path)
        except OSError:
            pass
        raise SuiteError(MSG_READBACK.format(why='the file list did not match'), 'readback')

    guide_text = _guide_text(name, version, created, notes, requires_text,
                             (len(entries), counts['patch'], counts['add'], counts['put'], counts['delete']))
    try:
        _write_guide(guide_path, guide_text)
    except OSError as exc:
        raise SuiteError(f'The install guide could not be written: {exc}.', 'write') from exc
    _say(progress, f'Built {os.path.basename(final_path)}', total, total)
    return {
        'package_path': final_path,
        'guide_path': guide_path,
        'files': len(entries),
        'patch': counts['patch'],
        'add': counts['add'],
        'put': counts['put'],
        'delete': counts['delete'],
        'size': os.path.getsize(final_path),
    }


def inspect(path):
    """Read-only summary of an existing `.cimspkg` (header/manifest only; no payload read)."""
    out = {
        'path': os.path.abspath(str(path)) if path else '',
        'name': '', 'version': '', 'created': '', 'notes': '', 'requires': '',
        'files': 0, 'patch': 0, 'add': 0, 'put': 0, 'delete': 0, 'size': 0, 'problem': '',
    }
    if not path:
        out['problem'] = 'This is not a Centre Ice mod package.'
        return out
    try:
        pkg = mods_pkg.read_package(str(path))
    except Exception as exc:  # noqa: BLE001
        out['problem'] = str(exc) or 'This is not a Centre Ice mod package.'
        return out
    t = pkg['totals']
    out.update({
        'path': pkg['package']['path'],
        'name': pkg['name'], 'version': pkg['version'],
        'created': pkg['created'], 'notes': pkg['notes'], 'requires': pkg['requires'],
        'files': t['files'], 'patch': t['patch'], 'add': t['add'], 'put': t['put'],
        'delete': t['delete'], 'size': pkg['package']['size'], 'problem': '',
    })
    return out


inspect_package = inspect
