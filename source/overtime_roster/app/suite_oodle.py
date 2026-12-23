"""The user's own Oodle DLL (oo2core_9_win64.dll) for type-17 Gen4b chunk blocks.

The DLL is never bundled or copied: Overtime only loads a user-supplied file read-only, records its SHA-256 and
reports plain problems. Discovery checks explicit settings/env first, then fixed app folders and a sibling
Centre Ice Mods folder; it never scans drives. Unavailable by default until `discover` or `set_path` is called.
Stdlib + ctypes only (Windows); headless (no Controller/Part/shell imports).
"""
import ctypes
import hashlib
import os
import sys

from . import paths
from .suite_common import (OodleMissing, OODLE_MISSING_MESSAGE, OODLE_NOT_FOUND_MESSAGE,
                           MSG_S_DRIVE, SuiteError, is_s_path)

DLL_NAME = 'oo2core_9_win64.dll'
MAX_DLL_SIZE = 64 * 1024 * 1024
ENV_NAMES = ('OT24_OODLE_PATH', 'OT24_OODLE_DLL')
MSG_UNPACK = 'Oodle could not unpack a block. Nothing was changed.'

_path = ''
_ok = False
_sha256 = ''
_problem = ''
_dll = None
_codec = None          # injected fake codec for tests (never a real DLL)


def _is_windows():
    return os.name == 'nt'


def _default_dirs():
    """Fixed candidate folders only (no drive scanning)."""
    dirs = []
    here = os.path.abspath(__file__)
    app_pkg = os.path.dirname(here)              # overtime_roster/app
    pkg = os.path.dirname(app_pkg)               # overtime_roster
    source = os.path.dirname(pkg)                # source
    repo = os.path.dirname(source)               # repo root (or folder beside exe)
    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        dirs.append(exe_dir)
        dirs.append(os.path.join(os.path.dirname(exe_dir), 'Centre Ice Mods'))
    dirs.append(source)
    dirs.append(repo)
    dirs.append(os.path.join(os.path.dirname(repo), 'Centre Ice Mods'))
    try:
        home = paths.home_path()
    except Exception:
        home = ''
    if home:
        dirs.append(home)
        dirs.append(os.path.join(os.path.dirname(home), 'Centre Ice Mods'))
    return dirs


def _as_dll_path(value):
    if not value or is_s_path(value):
        return ''
    p = os.path.abspath(os.path.expanduser(str(value)))
    if os.path.isdir(p):
        p = os.path.join(p, DLL_NAME)
    elif not p.lower().endswith('.dll'):
        # A folder path that does not exist yet may still be a folder choice.
        candidate = os.path.join(p, DLL_NAME)
        if os.path.isdir(p) or not os.path.exists(p):
            p = candidate
    return p


def candidate_paths(explicit=None, *, dirs=None, env=None):
    """Candidate DLL paths in priority order: explicit/env, app dirs, app home, sibling Centre Ice Mods."""
    out = []
    seen = set()

    def add(path):
        if not path or is_s_path(path):
            return
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            out.append(os.path.abspath(path))

    if explicit:
        if isinstance(explicit, (list, tuple)):
            for item in explicit:
                add(_as_dll_path(item))
        else:
            add(_as_dll_path(explicit))
    environment = os.environ if env is None else env
    for name in ENV_NAMES:
        add(_as_dll_path(environment.get(name, '')))
    folders = _default_dirs() if dirs is None else list(dirs)
    for folder in folders:
        if not folder or is_s_path(folder):
            continue
        folder = os.path.abspath(str(folder))
        if folder.lower().endswith('.dll'):
            add(folder)
        else:
            add(os.path.join(folder, DLL_NAME))
    return out


def reset():
    """Clear the configured DLL and any fake codec."""
    global _path, _ok, _sha256, _problem, _dll, _codec
    _path = ''
    _ok = False
    _sha256 = ''
    _problem = OODLE_NOT_FOUND_MESSAGE
    _dll = None
    _codec = None


def set_codec(codec):
    """Inject a fake codec for tests (available/decompress/compress); None removes it."""
    global _codec
    reset()
    _codec = codec
    return status()


def status():
    """{'path', 'ok', 'sha256', 'problem'} of the configured Oodle library."""
    if _codec is not None:
        return {'path': 'fake', 'ok': bool(_safe_available(_codec)), 'sha256': '', 'problem': ''}
    return {'path': _path, 'ok': bool(_ok), 'sha256': _sha256, 'problem': _problem}


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def set_path(path):
    """Validate one explicit DLL path read-only, record its SHA-256 and return status()."""
    global _path, _ok, _sha256, _problem, _dll
    reset()
    if not path:
        _problem = OODLE_NOT_FOUND_MESSAGE
        return status()
    if is_s_path(path):
        _problem = MSG_S_DRIVE
        return status()
    p = _as_dll_path(path)
    _path = p
    if not os.path.isfile(p):
        _problem = f'The Oodle library was not found: {p}.'
        return status()
    try:
        size = os.path.getsize(p)
        if size > MAX_DLL_SIZE:
            _problem = f'The Oodle library is too large to use: {p}.'
            return status()
        with open(p, 'rb') as f:
            head = f.read(2)
        if head != b'MZ':
            _problem = f'The Oodle library is not a Windows DLL: {p}.'
            return status()
        digest = _sha256_file(p)
    except OSError:
        _problem = f'The Oodle library could not be read: {p}.'
        return status()
    if not _is_windows():
        _problem = 'The Oodle library can only be loaded on Windows.'
        return status()
    _sha256 = digest
    _ok = True
    _problem = ''
    return status()


def discover(explicit=None, *, dirs=None):
    """Auto-discover the user's DLL: explicit/env candidate first, then fixed app/Centre Ice folders."""
    reset()
    explicit_path = _as_dll_path(explicit) if explicit and not isinstance(explicit, (list, tuple)) else ''
    if isinstance(explicit, (list, tuple)):
        for item in explicit:
            p = _as_dll_path(item)
            if p and not is_s_path(p) and os.path.isfile(p):
                return set_path(p)
    elif explicit_path and not is_s_path(explicit_path) and os.path.isfile(explicit_path):
        return set_path(explicit_path)
    # Environment explicit path counts like an explicit choice when present.
    for name in ENV_NAMES:
        raw = os.environ.get(name, '')
        if is_s_path(raw):
            continue
        env_path = _as_dll_path(raw)
        if env_path and not is_s_path(env_path) and os.path.isfile(env_path):
            return set_path(env_path)
    for candidate in candidate_paths(None, dirs=dirs, env={}):
        if not is_s_path(candidate) and os.path.isfile(candidate):
            return set_path(candidate)
    _problem = OODLE_NOT_FOUND_MESSAGE
    return status()


def _safe_available(codec):
    try:
        return bool(codec.available())
    except Exception:
        return False


def available():
    if _codec is not None:
        return _safe_available(_codec)
    return bool(_ok and _is_windows())


def _load():
    global _dll
    if _dll is not None:
        return _dll
    if not _ok or not _path:
        raise OodleMissing(OODLE_MISSING_MESSAGE, 'oodle')
    try:
        win_dll = getattr(ctypes, 'WinDLL', None)
        if win_dll is None:
            raise OSError('ctypes.WinDLL is only available on Windows')
        lib = win_dll(os.path.abspath(_path))
    except Exception as exc:
        raise SuiteError(f'The Oodle library could not be loaded: {exc}. Nothing was changed.', 'oodle_load') from exc
    for name in ('OodleLZ_Decompress', 'OodleLZ_Compress'):
        if not hasattr(lib, name):
            raise SuiteError(
                f'The Oodle library could not be loaded: it has no {name} export. Nothing was changed.',
                'oodle_load',
            )
    try:
        dec = lib.OodleLZ_Decompress
        dec.argtypes = [
            ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_ssize_t,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int,
        ]
        dec.restype = ctypes.c_ssize_t
        comp = lib.OodleLZ_Compress
        comp.argtypes = [
            ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t,
        ]
        comp.restype = ctypes.c_ssize_t
    except Exception as exc:
        raise SuiteError(f'The Oodle library could not be loaded: {exc}. Nothing was changed.', 'oodle_load') from exc
    _dll = lib
    return lib


def decompress(src, raw_size):
    """Decompress one Oodle block; returns exactly raw_size bytes."""
    src = bytes(src)
    raw_size = int(raw_size)
    if _codec is not None:
        out = _codec.decompress(src, raw_size)
        if not isinstance(out, (bytes, bytearray)) or len(out) != raw_size:
            raise SuiteError(MSG_UNPACK, 'oodle_unpack')
        return bytes(out)
    if not available():
        raise OodleMissing(OODLE_MISSING_MESSAGE, 'oodle')
    lib = _load()
    if raw_size < 0:
        raise SuiteError(MSG_UNPACK, 'oodle_unpack')
    src_buf = ctypes.create_string_buffer(src, max(1, len(src)))
    dst = ctypes.create_string_buffer(max(1, raw_size))
    try:
        n = lib.OodleLZ_Decompress(
            ctypes.cast(src_buf, ctypes.c_void_p), len(src),
            ctypes.cast(dst, ctypes.c_void_p), raw_size,
            1, 0, 0, None, 0, None, None, None, 0, 3,
        )
    except Exception as exc:
        raise SuiteError(MSG_UNPACK, 'oodle_unpack') from exc
    if n != raw_size:
        raise SuiteError(MSG_UNPACK, 'oodle_unpack')
    return dst.raw[:raw_size]


def compress(raw):
    """Compress one block; returns bytes when smaller than raw, else None."""
    raw = bytes(raw)
    if not raw:
        return None
    if _codec is not None:
        comp = _codec.compress(raw)
        if isinstance(comp, (bytes, bytearray)) and len(comp) < len(raw):
            return bytes(comp)
        return None
    if not available():
        raise OodleMissing(OODLE_MISSING_MESSAGE, 'oodle')
    lib = _load()
    src_buf = ctypes.create_string_buffer(raw, len(raw))
    cap = len(raw) + len(raw) // 8 + 65536
    dst = ctypes.create_string_buffer(cap)
    try:
        n = lib.OodleLZ_Compress(
            8, ctypes.cast(src_buf, ctypes.c_void_p), len(raw),
            ctypes.cast(dst, ctypes.c_void_p), 6, None, None, None, None, 0,
        )
    except Exception as exc:
        raise SuiteError(MSG_UNPACK, 'oodle_unpack') from exc
    if isinstance(n, int) and 0 < n < len(raw):
        return dst.raw[:n]
    return None
