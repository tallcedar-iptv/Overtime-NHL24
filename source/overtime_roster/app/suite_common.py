"""Shared pieces of the Suite engines: errors, limits, paths, GUID byte order and bounded caches.

Stdlib only and headless: no Controller, Part, shell or window imports. docs/CONTRACT.md "Suite".
GUID byte order follows the four containers the Centre Ice Modding Suite reads (formats spec M1).
"""
import gzip
import hashlib
import io
import json
import os
import uuid
import zlib

from . import durable

TOC_HEADER = 556
CAS_LIMIT = 0xFFFFFFFF             # 4 GiB hard cap per CAS file
MARGIN_GAME = 256 * 1024 * 1024    # 268,435,456
MARGIN_BACKUP = 64 * 1024 * 1024   # 67,108,864
PAYLOAD_CAP = 512 * 1024 * 1024    # total planned payload bytes in memory
CACHE_GZIP_CAP = 192 * 1024 * 1024  # compressed .json.gz cache file on disk
CACHE_JSON_CAP = 1_600_000_000      # decompressed JSON cache bytes (bounded while inflating)
INDEX_ENTRY_CAP = 4_000_000         # total bundle-index entries (bundles/ebx/res/chunks)
SLOT_ROW_CAP = 500_000              # cached texture slot rows
LEGACY_CACHE_ENTRY_CAP = 50_000    # cached legacy index names/chunks
TMP_SUFFIX = '.ot24-tmp'
ORIG_SUFFIX = '.ot24-original'
PENDING_MARK = 'pending.txt'
RESTORED_MARK = 'restored.txt'
PROTECTED_BASENAMES = {'eboot.bin', 'package.mft'}

OODLE_NOT_FOUND_MESSAGE = (
    'Oodle support (oo2core_9_win64.dll) was not found next to Overtime or in your Centre Ice folder. '
    'Compressed game chunks cannot be read or written. Put your own oo2core_9_win64.dll beside '
    'OvertimeNHL24.exe or in your Centre Ice folder.'
)
# Kept as the same owner-mandated missing-input message for every missing-DLL path.
OODLE_MISSING_MESSAGE = OODLE_NOT_FOUND_MESSAGE
MSG_S_DRIVE = 'The S: drive is off-limits. Choose a folder on this PC.'


def is_s_path(path):
    """True when a user or saved path names the off-limits S: drive (including extended-length paths)."""
    text = str(path or '').strip()
    if len(text) >= 2 and text[0].lower() == 's' and text[1] == ':':
        return True
    if text.startswith('\\\\?\\') and len(text) >= 6 and text[4].lower() == 's' and text[5] == ':':
        return True
    return False


class SuiteError(Exception):
    """Plain sentence for the player; .code str for tests."""

    def __init__(self, message, code=''):
        super().__init__(message)
        self.code = code


class Cancelled(SuiteError):
    """The player pressed Cancel before a write."""

    def __init__(self, message='Cancelled. Nothing was changed.', code='cancelled'):
        super().__init__(message, code)


class OodleMissing(SuiteError):
    """A type-17 block needs the user's Oodle DLL and none is set."""

    def __init__(self, message=OODLE_MISSING_MESSAGE, code='oodle'):
        super().__init__(message, code)


class RestoreConflict(SuiteError):
    """Restore stock refuses because the game files changed after Overtime's last write."""

    def __init__(self, message, changed=None, code='restore_conflict'):
        super().__init__(message, code)
        self.changed = list(changed or [])


def norm_rel(path):
    """The normalized backslash relative path, or SuiteError for an unsafe one."""
    original = path
    if not isinstance(path, str) or not path.strip():
        raise SuiteError(f'That is an unsafe path: {original}.', 'path')
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        raise SuiteError(f'That is an unsafe path: {original}.', 'path')
    norm = path.replace('/', '\\')
    if norm.startswith('\\') or ':' in norm:
        raise SuiteError(f'That is an unsafe path: {original}.', 'path')
    for seg in norm.split('\\'):
        if seg in ('', '.', '..'):
            raise SuiteError(f'That is an unsafe path: {original}.', 'path')
    return norm


def is_protected(rel):
    """True for paths Suite writes must never touch (boot files, sce_sys, backups/temp suffixes)."""
    norm = str(rel or '').replace('/', '\\').lower()
    parts = norm.split('\\')
    base = parts[-1]
    if base in PROTECTED_BASENAMES:
        return True
    if 'sce_sys' in parts:
        return True
    if base.endswith('.orig') or '.ot24-' in base:
        return True
    return False


def fmt_gb(n):
    """'17.2 GB' (one decimal, 1024^3)."""
    try:
        return f'{float(n) / (1024 ** 3):.1f} GB'
    except (TypeError, ValueError):
        return '0.0 GB'


def short_sha(hex_digest):
    """First 12 hex characters for logs."""
    return str(hex_digest or '')[:12]


def is_printable_ascii(text):
    """True when text is a non-empty string of printable ASCII (0x20..0x7E)."""
    return isinstance(text, str) and bool(text) and all(' ' <= ch <= '~' for ch in text)


def one_line(text):
    """A single status line: control characters collapsed to spaces."""
    return ' '.join(str(text or '').split())


# --- GUID byte order (M1) ---------------------------------------------------------------------------------------------
def _raw16(raw16, what='GUID'):
    if not isinstance(raw16, (bytes, bytearray, memoryview)) or len(raw16) != 16:
        raise SuiteError(f'That {what} is not 16 bytes long.', 'guid')
    return bytes(raw16)


def _uuid(guid):
    try:
        return uuid.UUID(str(guid))
    except (ValueError, AttributeError, TypeError) as exc:
        raise SuiteError(f'That is not a valid GUID: {guid}.', 'guid') from exc


def guid_le(raw16):
    """Canonical GUID string from .NET Guid(byte[]) / Guid.ToByteArray() bytes (manifest, RES, legacy)."""
    return str(uuid.UUID(bytes_le=_raw16(raw16)))


def guid_toc(raw16):
    """Canonical GUID string from a TOC chunk entry's reversed 16 bytes."""
    return str(uuid.UUID(bytes_le=_raw16(raw16)[::-1]))


def guid_le_bytes(guid):
    """Stored bytes for manifest chunks, TextureRes, legacy records and index markers."""
    return _uuid(guid).bytes_le


def guid_toc_bytes(guid):
    """The 16 bytes stored in a TOC chunk entry (same GUID reversed)."""
    return _uuid(guid).bytes_le[::-1]


# --- atomic write and bounded JSON caches (M3) ------------------------------------------------------------------------
def write_atomic(path, data, *, flush=True):
    """Write bytes to <path>.ot24-tmp, flush (optionally fsync) and replace atomically."""
    tmp = path + TMP_SUFFIX
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        if flush:
            os.fsync(f.fileno())
    durable.replace(tmp, path)


SIDECAR_SUFFIX = '.sha256'


def _reject_cache(path):
    for name in (path, path + SIDECAR_SUFFIX):
        try:
            os.remove(name)
        except OSError:
            pass
    return None


def _sidecar_matches(path, blob):
    """True when <path>.sha256 holds the SHA-256 of these exact gzip bytes (this app wrote the file)."""
    try:
        with open(path + SIDECAR_SUFFIX, 'r', encoding='ascii') as f:
            want = f.read(80).strip().lower()
    except (OSError, ValueError):
        return False
    return len(want) == 64 and want == hashlib.sha256(blob).hexdigest()


def read_cache_json(path, *, key, schema=1, validate=None, max_compressed=None, max_unzipped=None):
    """Read a bounded gzip JSON cache; reject/delete and return None on any content problem."""
    max_compressed = CACHE_GZIP_CAP if max_compressed is None else max_compressed
    max_unzipped = CACHE_JSON_CAP if max_unzipped is None else max_unzipped
    try:
        if not os.path.exists(path):
            return None
        if os.path.getsize(path) > max_compressed:
            return _reject_cache(path)
        with open(path, 'rb') as f:
            blob = f.read(max_compressed + 1)
        if len(blob) > max_compressed:
            return _reject_cache(path)
        with gzip.GzipFile(fileobj=io.BytesIO(blob), mode='rb') as gz:
            raw = gz.read(max_unzipped + 1)
        if len(raw) > max_unzipped:
            return _reject_cache(path)
        data = json.loads(raw.decode('utf-8'))
    except (OSError, EOFError, gzip.BadGzipFile, zlib.error, ValueError,
            UnicodeDecodeError, RecursionError, MemoryError):
        return _reject_cache(path)
    if not isinstance(data, dict) or data.get('schema') != schema or data.get('key') != key:
        return _reject_cache(path)
    # The key (which holds the normalised root) was checked above; a matching sidecar means this app wrote these
    # exact bytes, so the deep structure check is skipped. A missing or different sidecar validates as before.
    if validate is not None and not _sidecar_matches(path, blob):
        try:
            ok = bool(validate(data))
        except Exception:
            ok = False
        if not ok:
            return _reject_cache(path)
    return data


def write_cache_json(path, data, *, max_unzipped=None):
    """Gzip a JSON cache dict and write it atomically; refuse without writing when too large."""
    cap = CACHE_JSON_CAP if max_unzipped is None else max_unzipped
    if not isinstance(data, dict):
        raise SuiteError('That cache is not a JSON object; nothing was written.', 'cache_write')
    try:
        payload = json.dumps(data, separators=(',', ':')).encode('utf-8')
    except (TypeError, ValueError) as exc:
        raise SuiteError(f'That cache could not be written: {exc}.', 'cache_write') from exc
    if len(payload) > cap:
        raise SuiteError(
            f'This cache is too large to keep ({len(payload)} of {cap}); nothing was written.',
            'payload_cap',
        )
    gz = gzip.compress(payload, 1)
    try:
        os.remove(path + SIDECAR_SUFFIX)
    except OSError:
        pass
    write_atomic(path, gz)
    try:
        write_atomic(path + SIDECAR_SUFFIX, hashlib.sha256(gz).hexdigest().encode('ascii'))
    except OSError:
        pass
