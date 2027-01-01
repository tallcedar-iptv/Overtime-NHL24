"""The Mods tab's headless engine: game root facts, gates, entry checks, disk headroom, backup, apply and revert.

Plain data in and out: no Controller and no Part. Every injectable dependency defaults to None and is resolved inside the
call at call time, so tests can monkeypatch `shutil.disk_usage`, `procs.processes`, `patch_ctl.program_path`,
`builds.game_info` or `mods_engine.hash_file` after import. docs/CONTRACT.md "Mods".
"""
import concurrent.futures
import contextlib
import datetime
import hashlib
import inspect
import json
import os
import shutil
import stat
import threading
import time
import zlib

from . import builds as builds_mod, durable, mods_slim, patch_ctl, paths, pcinfo, procs, suite_engine
from .mods_pkg import (
    HASH_RE, ModsError, check_rel_path, saved_bytes, verify_package_identity,
)

BUFF = 4 * 1024 * 1024
SAFETY = 256 * 1024 * 1024
BACKUP_SAFETY = 64 * 1024 * 1024
NEW_SUFFIX = '.ot24-mod-new'
RESTORE_SUFFIX = '.ot24-mod-restore'
STATE_SCHEMA = 1
HASHERS = 3                         # game files read and hashed at once (one 4 MiB buffer each)
RETRIES, RETRY_PAUSE = 5, 0.1       # a file another program reads for a moment cannot be replaced on Windows (settings.py)

IDENTITY_MESSAGE = 'The mod package changed or is no longer there. Pick it again in the Mods tab.'
MSG_BACKUP_UNREADABLE = 'An Overtime mod backup in this game folder could not be read. It was left alone; nothing was changed.'
MSG_CENTRE_ICE_BACKUP = ("Centre Ice's own installer has a backup in this game folder. Overtime will not change it; "
                         "use Centre Ice's Uninstall first or leave it alone.")
MSG_NO_GAME = 'No game folder was found. Set the game in Settings first.'
MSG_BAD_SHAPE = 'This folder is not an NHL24PC game folder (no game\\eboot.bin).'
MSG_BAD_SHAPE_DATA = 'This folder is not an NHL24PC game folder (no game\\Data).'
MSG_GAME_RUNNING = 'NHL 24 is running. Close it first, then try again.'
MSG_LAUNCHER = "The game's launcher is open. Close it first, then try again."
MSG_LAUNCHER_UNKNOWN = 'A program named launcher.exe is running and Windows does not say whose it is. Close it first.'
MSG_PROCESSES = 'Windows does not say which programs run, so the game files were not touched. Try again.'
MSG_ALREADY_INSTALLED = '"{name}" {version} is already installed by Overtime. Revert it first.'
MSG_INSTALLING = 'A previous install did not finish. Revert it first to put the stock files back.'
MSG_OUTDATED = 'A different version of this mod was installed by Overtime. Revert it first.'
MSG_ALREADY_IN_PLACE = ("Some of this mod's files are already in the game, and Overtime has no backup to undo that. "
                        "Copy your original game and game-UPDATE folders back in, then check again.")
MSG_NO_OVERTIME_STATE = 'No mod is installed by Overtime in this game folder.'


class Cancelled(ModsError):
    """The player pressed Cancel; a ModsError so jobs treat its text as plain words."""


# --- hashing and small helpers -----------------------------------------------------------------------------------------
def hash_file(path, progress=None, cancelled=None):
    """Streaming SHA-256 (4 MiB buffer), checking cancel between chunks."""
    return _digest(path, progress, cancelled).hexdigest()


_OWN_HASH = hash_file


def _digest(path, progress=None, cancelled=None):
    h = hashlib.sha256()
    try:
        total = os.path.getsize(path)
    except OSError:
        total = 0
    done = 0
    with open(path, 'rb') as f:
        while True:
            if cancelled and cancelled():
                raise Cancelled('Cancelled.')
            chunk = f.read(BUFF)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h


def _in_threads(fn, items, cancelled=None, step=None):
    """[fn(item, halt) for item in items], HASHERS at a time. `step(i)` runs on the caller's thread before result i is
    waited for. The first error, Cancel too, stops the others and waits for them before it is raised."""
    stop = threading.Event()

    def halt():
        return stop.is_set() or bool(cancelled and cancelled())

    def one(item):
        if halt():
            raise Cancelled('Cancelled.')
        return fn(item, halt)

    pool = concurrent.futures.ThreadPoolExecutor(HASHERS)
    try:
        jobs = [pool.submit(one, item) for item in items]
        out = []
        for i, job in enumerate(jobs):
            if cancelled and cancelled():
                raise Cancelled('Cancelled.')
            if step:
                step(i)
            out.append(job.result())
        return out
    finally:
        stop.set()
        pool.shutdown(wait=True, cancel_futures=True)


def _pick_hash(given):
    return given if given is not None else globals()['hash_file']


def _call_hash(fn, path, cancelled=None, progress=None):
    try:
        params = list(inspect.signature(fn).parameters.values())
        count = len([p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        varargs = any(p.kind == p.VAR_POSITIONAL for p in params)
    except (TypeError, ValueError):
        count, varargs = 3, False
    if not varargs:
        if count <= 1:
            return fn(path)
        if count == 2:
            return fn(path, progress)
    return fn(path, progress, cancelled)


def _gb(n):
    return pcinfo.gb(n)


def _join_sentence(text, tail):
    text = str(text or '').strip()
    if not text:
        return tail
    return f'{text} {tail}' if text.endswith(('.', '!', '?')) else f'{text}. {tail}'


def _target_path(root, rel):
    norm = check_rel_path(rel)
    return os.path.join(os.path.abspath(root), *norm.split('\\'))


def _is_reparse(st):
    return bool(getattr(st, 'st_file_attributes', 0) & 0x400)


def _safe_error(rel):
    return ModsError(f'A game file this mod changes is not a plain file inside the game folder: {rel}. Nothing was changed.',
                     code='unsafe-file')


def _check_target_plain(root, rel, check_temps=True):
    """(target, exists) after the §5.7 checks; raises ModsError on unsafe path/reparse/non-plain file."""
    norm = check_rel_path(rel)
    root_abs = os.path.abspath(root)
    inside = os.path.normcase(os.path.realpath(root_abs)) + os.sep
    target = os.path.join(root_abs, *norm.split('\\'))
    real = os.path.normcase(os.path.realpath(target))
    if real == os.path.normcase(os.path.realpath(root_abs)) or not real.startswith(inside):
        raise _safe_error(rel)
    cur = root_abs
    exists = False
    parts = norm.split('\\')
    for i, seg in enumerate(parts):
        cur = os.path.join(cur, seg)
        last = i == len(parts) - 1
        if os.path.lexists(cur):
            try:
                st = os.lstat(cur)
            except OSError:
                raise _safe_error(rel)
            if os.path.islink(cur) or _is_reparse(st):
                raise _safe_error(rel)
            if last:
                if not stat.S_ISREG(st.st_mode):
                    raise _safe_error(rel)
                exists = True
            elif not stat.S_ISDIR(st.st_mode):
                raise _safe_error(rel)
    if check_temps:
        for suffix in (NEW_SUFFIX, RESTORE_SUFFIX):
            tmp = target + suffix
            if os.path.lexists(tmp):
                try:
                    st = os.lstat(tmp)
                except OSError:
                    raise _safe_error(rel)
                if os.path.islink(tmp) or _is_reparse(st) or not stat.S_ISREG(st.st_mode):
                    raise _safe_error(rel)
    return target, exists


def _remove_temp(path):
    try:
        if os.path.lexists(path):
            os.remove(path)
    except OSError:
        pass


def _copy_stream(src, dst, length, cancelled=None):
    left = length
    while left > 0:
        if cancelled and cancelled():
            raise Cancelled('Cancelled.')
        chunk = src.read(min(BUFF, left))
        if not chunk:
            raise ModsError('Unexpected end of data while copying a game file.')
        dst.write(chunk)
        left -= len(chunk)


def _copy_file(src, dst, cancelled=None):
    with open(src, 'rb') as s, open(dst, 'wb') as d:
        while True:
            if cancelled and cancelled():
                raise Cancelled('Cancelled.')
            chunk = s.read(BUFF)
            if not chunk:
                break
            d.write(chunk)


def _replace(src, dst):
    """os.replace, tried again for a moment while Windows says another program has `dst` open (an antivirus, the search
    indexer, or Overtime's own picture previews reading it), so that moment does not undo a long install."""
    for attempt in range(RETRIES):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if attempt == RETRIES - 1:
                raise
            time.sleep(RETRY_PAUSE)


def _write_json_atomic(path, data):
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1)
        durable.flush(tmp)
        _replace(tmp, path)
        durable.flush_dir(os.path.dirname(os.path.abspath(path)))
    except BaseException:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise


def _write_state(backup_dir, state):
    state['updated'] = time.time()
    _write_json_atomic(os.path.join(backup_dir, 'state.json'), state)


def _remove_backup(backup_dir):
    """Deletes a backup that is done with, its state.json first, so a backup is only ever whole or gone: a state.json left
    without the data and list it names would make Overtime call it unreadable and refuse every later install. Raises
    OSError when state.json stays (another program has it open): then the whole backup stays."""
    state_path = os.path.join(backup_dir, 'state.json')
    if os.path.lexists(state_path):
        os.remove(state_path)
    shutil.rmtree(backup_dir, ignore_errors=True)


def _drop_backup(backup_dir):
    try:
        _remove_backup(backup_dir)
    except OSError:
        pass                                # whole and readable: Revert can finish it


def _nearest_existing(path):
    p = os.path.abspath(path or '.')
    while not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def _free_space(path, disk_usage):
    usage = disk_usage or shutil.disk_usage
    return usage(_nearest_existing(path)).free


def _same_volume(a, b):
    pa, pb = _nearest_existing(a), _nearest_existing(b)
    try:
        sa, sb = os.stat(pa), os.stat(pb)
        if getattr(sa, 'st_dev', None) is not None and getattr(sb, 'st_dev', None) is not None:
            return sa.st_dev == sb.st_dev
    except OSError:
        pass
    try:
        return os.path.samefile(pa, pb)
    except OSError:
        return False


def _folder_ok(root, rel):
    """True when a created_dirs relpath passes §5.7 (folder rule, inside root, plain dir when present)."""
    try:
        norm = check_rel_path(rel, folder=True)
    except ModsError:
        return False
    root_abs = os.path.abspath(root)
    inside = os.path.normcase(os.path.realpath(root_abs)) + os.sep
    path = os.path.join(root_abs, *norm.split('\\'))
    real = os.path.normcase(os.path.realpath(path))
    if real == os.path.normcase(os.path.realpath(root_abs)) or not real.startswith(inside):
        return False
    # every existing prefix below root must be a plain directory (no link/reparse)
    cur = root_abs
    for seg in norm.split('\\'):
        cur = os.path.join(cur, seg)
        if os.path.lexists(cur):
            try:
                st = os.lstat(cur)
            except OSError:
                return False
            if os.path.islink(cur) or _is_reparse(st) or not stat.S_ISDIR(st.st_mode):
                return False
    return True


def _remove_created_dirs(root, state):
    for rel in reversed(list(state.get('created_dirs') or [])):
        if not isinstance(rel, str) or not _folder_ok(root, rel):
            continue
        path = os.path.join(os.path.abspath(root), *check_rel_path(rel, folder=True).split('\\'))
        if os.path.isdir(path):
            try:
                os.rmdir(path)
            except OSError:
                pass


# --- root detection and facts ------------------------------------------------------------------------------------------
def shape_problem(root):
    """Why `root` is not an NHL24PC game folder, or '' when it is one."""
    if not root:
        return MSG_NO_GAME
    eboot = os.path.isfile(os.path.join(root, 'game', 'eboot.bin'))
    data = os.path.isdir(os.path.join(root, 'game', 'Data'))
    if eboot and data:
        return ''
    if not eboot:
        return MSG_BAD_SHAPE
    return MSG_BAD_SHAPE_DATA


def _shape(root):
    return shape_problem(root) == ''


def _map_root(folder):
    if not folder:
        return ''
    p = os.path.abspath(os.path.normpath(str(folder)))
    if os.path.basename(p).lower() == 'eboot.bin':
        p = os.path.dirname(p)
    if _shape(p):
        return p
    if os.path.basename(p).lower() == 'game':
        return os.path.dirname(p)
    parent = os.path.dirname(p)
    if _shape(parent):
        return parent
    return p


def find_game_root(builds, setup_root):
    """Precedence: configured shared game first, then each build's eboot folder. First valid shape wins."""
    warnings = []
    candidates = []
    seen = set()
    setup_candidate = ''
    if setup_root:
        setup_candidate = _map_root(setup_root)
        if setup_candidate:
            candidates.append(setup_candidate)
            seen.add(os.path.normcase(setup_candidate))
    build_candidates = []
    for b in builds or ():
        folder = os.path.dirname(b.get('eboot') or '') if b.get('eboot') else b.get('root') or ''
        mapped = _map_root(folder) if folder else ''
        if not mapped:
            continue
        build_candidates.append((b.get('name') or b.get('label') or '', mapped))
        if os.path.normcase(mapped) not in seen:
            candidates.append(mapped)
            seen.add(os.path.normcase(mapped))
    root = ''
    for cand in candidates:
        if _shape(cand):
            root = cand
            break
    if not root:
        problem = (shape_problem(candidates[0]) or MSG_BAD_SHAPE) if candidates else MSG_NO_GAME
        return {'root': '', 'candidates': candidates, 'problem': problem, 'warnings': warnings}
    if setup_candidate and os.path.normcase(root) == os.path.normcase(setup_candidate):
        for name, mapped in build_candidates:
            if _shape(mapped) and os.path.normcase(mapped) != os.path.normcase(root):
                warnings.append(f'The game folder set in Settings is different from the one {name} uses; '
                                f'Overtime will change {root}.')
                break
    return {'root': root, 'candidates': candidates, 'problem': '', 'warnings': warnings}


def _read_package_mft(path):
    out = {'ProductCode': '', 'GameRegion': ''}
    try:
        with open(path, 'rb') as f:
            data = f.read(65536)
        text = data.decode('utf-8', 'replace')
    except OSError:
        return out
    for line in text.splitlines():
        bits = line.strip().split(None, 1)
        if len(bits) != 2:
            continue
        key = bits[0].lower()
        if key == 'productcode':
            out['ProductCode'] = bits[1].strip()
        elif key == 'gameregion':
            out['GameRegion'] = bits[1].strip()
    return out


def game_facts(root, game_info=None):
    """Read-only facts of the game root. No eboot parsing and no checksumming."""
    empty = {'title': '', 'region': '', 'version': '', 'update': '', 'product_code': '', 'game_region': '',
             'has_update': False, 'update_tree_present': False, 'shape_ok': False, 'problem': ''}
    if not root:
        return {**empty, 'problem': MSG_NO_GAME}
    if not _shape(root):
        return {**empty, 'problem': shape_problem(root) or MSG_BAD_SHAPE}
    fn = game_info if game_info is not None else builds_mod.game_info
    info = fn(os.path.join(root, 'game', 'eboot.bin')) or {}
    mft = _read_package_mft(os.path.join(root, 'game', 'package.mft'))
    has_update = os.path.isdir(os.path.join(root, 'game-UPDATE')) or os.path.isdir(os.path.join(root, 'game-patch'))
    return {
        'title': info.get('title', '') or '',
        'region': info.get('region', '') or '',
        'version': info.get('version', '') or '',
        'update': info.get('update', '') or '',
        'product_code': mft['ProductCode'],
        'game_region': mft['GameRegion'],
        'has_update': has_update,
        'update_tree_present': has_update and os.path.isdir(os.path.join(root, 'game-UPDATE', 'Patch', 'Gen4b')),
        'shape_ok': True,
        'problem': '',
    }


def gate(root, facts, state_info=None):
    """Version/region/state gates (rows 2-7, 11-13, 16). Process gates are game_problem()."""
    if not root:
        return {'gate': 'refuse', 'code': 'no-root', 'message': MSG_NO_GAME}
    if not facts or not facts.get('shape_ok'):
        return {'gate': 'refuse', 'code': 'shape',
                'message': shape_problem(root) or (facts or {}).get('problem') or MSG_BAD_SHAPE}
    title = (facts.get('title') or '').upper()
    region = (facts.get('region') or '').upper()
    product = (facts.get('product_code') or '').upper()
    version = (facts.get('version') or '').strip()
    update = (facts.get('update') or '').strip()
    if title == 'CUSA37934' or region == 'EU' or product == 'CUSA37934':
        seen_version = version or 'unknown'
        return {'gate': 'refuse', 'code': 'eu',
                'message': f'Your game is the EU {seen_version} build (CUSA37934). This mod was built for the US game '
                           f'(CUSA37933) and will not be installed here.'}
    if title != 'CUSA37933':
        return {'gate': 'refuse', 'code': 'unknown-version',
                'message': 'Your game version could not be read, so nothing was changed.'}
    if not version:
        return {'gate': 'refuse', 'code': 'unknown-version',
                'message': 'Your game version could not be read, so nothing was changed.'}
    if version != '01.00':
        return {'gate': 'refuse', 'code': 'wrong-base',
                'message': f'Your game is the US {version} build; this mod needs the US 01.00 base with the US 1.60 '
                           f'update. Nothing was changed.'}
    if not facts.get('has_update'):
        return {'gate': 'refuse', 'code': 'us-base-only',
                'message': 'Your game is the US 01.00 base only. This mod needs the US 01.00 + US 1.60 update '
                           '(game-UPDATE). Nothing was changed.'}
    if update and update != '01.60':
        return {'gate': 'refuse', 'code': 'wrong-update',
                'message': f'Your game has the US 01.00 base with update {update}; this mod needs the US 1.60 update. '
                           f'Nothing was changed.'}
    if os.path.isfile(os.path.join(root, 'user', 'cims_mod_backup', 'state.json')):
        return {'gate': 'refuse', 'code': 'centre-ice-backup', 'message': MSG_CENTRE_ICE_BACKUP}
    if state_info:
        status = state_info.get('status')
        if status == 'unreadable':
            return {'gate': 'refuse', 'code': 'backup-unreadable',
                    'message': state_info.get('problem') or MSG_BACKUP_UNREADABLE}
        if status == 'installed':
            name = state_info.get('name') or ''
            ver = state_info.get('version') or ''
            return {'gate': 'refuse', 'code': 'installed',
                    'message': f'"{name}" {ver} is already installed by Overtime. Revert it first.'}
        if status == 'installing':
            return {'gate': 'refuse', 'code': 'installing', 'message': MSG_INSTALLING}
    return {'gate': 'ok', 'code': '', 'message': ''}


def game_problem(root, build_roots=None, processes=None, program_path=None):
    """Rows 9/10/10a: '' or the exact plain refusal. Never kills anything."""
    pfn = processes if processes is not None else procs.processes
    try:
        running = pfn()
    except OSError:
        return MSG_PROCESSES
    if any(str(name).lower() in suite_engine._NAME_GAME for _pid, name in running):
        return MSG_GAME_RUNNING
    if any(str(name).lower() == 'shadps4.exe' for _pid, name in running):
        return suite_engine.MSG_SHADPS4         # the same programs the Suite tab waits for
    ppath = program_path if program_path is not None else patch_ctl.program_path
    launchers = []
    for base in [root] + list(build_roots or ()):
        if not base:
            continue
        lp = os.path.join(base, builds_mod.LAUNCHER_EXE)
        if os.path.normcase(lp) not in {os.path.normcase(x) for x in launchers}:
            launchers.append(lp)
    for pid, name in running:
        if str(name).lower() != builds_mod.LAUNCHER_EXE:
            continue
        try:
            path = ppath(pid) or ''
        except Exception:  # noqa: BLE001 (Windows did not say whose launcher it is)
            path = ''
        if not path:
            return MSG_LAUNCHER_UNKNOWN
        same = False
        for lp in launchers:
            try:
                if os.path.samefile(path, lp):
                    same = True
                    break
            except OSError:
                if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(lp)):
                    same = True
                    break
        if same:
            return MSG_LAUNCHER
    return ''


# --- entry state machine -----------------------------------------------------------------------------------------------
def _entry_state_impl(entry, root, hashfn, cancelled=None, hashes=None):
    action = entry.get('action')
    target = _target_path(root, entry['path'])
    lexists = os.path.lexists(target)
    exists = False
    actual_size = None
    st = None
    if lexists:
        try:
            st = os.lstat(target)
        except OSError:
            return {'state': 'different', 'exists': True, 'actual_size': None, 'sha256': None, 'why': 'unreadable'}
        if os.path.islink(target) or _is_reparse(st) or not stat.S_ISREG(st.st_mode):
            return {'state': 'different', 'exists': True, 'actual_size': None, 'sha256': None,
                    'why': 'not a plain file'}
        exists = True
        actual_size = st.st_size

    def digest():
        cached = None
        if hashes and exists:
            target_key = os.path.abspath(target)
            for key in (target_key, os.path.normcase(target_key), entry['path'],
                        os.path.normcase(entry['path'])):
                item = hashes.get(key)
                if isinstance(item, dict) and item.get('size') == actual_size \
                        and item.get('mtime_ns') == getattr(st, 'st_mtime_ns', None) \
                        and isinstance(item.get('sha256'), str):
                    cached = item['sha256']
                    break
        if cached is not None:
            return cached
        return _call_hash(hashfn, target, cancelled)

    stock_size = entry.get('stock_size', 0)
    mod_size = entry.get('mod_size', 0)
    stock_sha = entry.get('stock_sha256')
    mod_sha = entry.get('mod_sha256')

    if action == 'patch':
        if not exists:
            return {'state': 'missing', 'exists': False, 'actual_size': None, 'sha256': None, 'why': 'file is missing'}
        if actual_size == stock_size == mod_size:
            h = digest()
            if h == stock_sha:
                return {'state': 'stock', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'stock file matches'}
            if h == mod_sha:
                return {'state': 'installed', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'mod file matches'}
            return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                    'why': 'contents differ'}
        if actual_size == stock_size:
            h = digest()
            if h == stock_sha:
                return {'state': 'stock', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'stock file matches'}
            return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                    'why': 'contents differ'}
        if actual_size == mod_size:
            h = digest()
            if h == mod_sha:
                return {'state': 'installed', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'mod file matches'}
            return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                    'why': 'contents differ'}
        return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': None, 'why': 'size differs'}
    if action == 'add':
        if not exists:
            return {'state': 'stock', 'exists': False, 'actual_size': None, 'sha256': None, 'why': 'file is absent'}
        if actual_size == mod_size:
            h = digest()
            if h == mod_sha:        # left from an earlier install: nothing to write; Revert takes it out (stock: no file)
                return {'state': 'stock', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'already there, the same as the mod'}
            return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                    'why': 'contents differ'}
        return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': None, 'why': 'size differs'}
    if action == 'put':
        if not exists:
            return {'state': 'stock', 'exists': False, 'actual_size': None, 'sha256': None,
                    'why': 'file is absent (overwritable)'}
        if actual_size == mod_size:
            h = digest()
            if h == mod_sha:
                return {'state': 'installed', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'mod file matches'}
            return {'state': 'stock', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                    'why': 'overwritable'}
        return {'state': 'stock', 'exists': True, 'actual_size': actual_size, 'sha256': None, 'why': 'overwritable'}
    if action == 'delete':
        if not exists:
            return {'state': 'installed', 'exists': False, 'actual_size': None, 'sha256': None,
                    'why': 'file is already absent (mod state)'}
        if actual_size == stock_size:
            h = digest()
            if h == stock_sha:
                return {'state': 'stock', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                        'why': 'stock file matches'}
            return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': h,
                    'why': 'contents differ'}
        return {'state': 'different', 'exists': True, 'actual_size': actual_size, 'sha256': None, 'why': 'size differs'}
    return {'state': 'different', 'exists': exists, 'actual_size': actual_size, 'sha256': None, 'why': 'unknown action'}


def entry_state(entry, root, hash_file=None):
    return _entry_state_impl(entry, root, _pick_hash(hash_file))


def check_entries(root, entries, progress=None, cancelled=None, hash_file=None, hashes=None):
    hashfn = _pick_hash(hash_file)
    counts = {'stock': 0, 'installed': 0, 'missing': 0, 'different': 0}
    rows, problems = [], []
    total = len(entries)
    states = _in_threads(lambda entry, halt: _entry_state_impl(entry, root, hashfn, cancelled=halt, hashes=hashes),
                         entries, cancelled, step=(lambda i: progress(i, total)) if progress else None)
    for i, (entry, state) in enumerate(zip(entries, states)):
        row = {'id': entry.get('id', i), 'path': entry['path'], **state}
        rows.append(row)
        counts[state['state']] = counts.get(state['state'], 0) + 1
        if state['state'] in ('missing', 'different'):
            problems.append({'path': entry['path'], 'state': state['state']})
    if progress:
        progress(total, total)
    return {'counts': counts, 'entries': rows, 'problems': problems}


# --- disk headroom -----------------------------------------------------------------------------------------------------
def plan_entry_disk(entry, root, actual_size, hash_file=None):
    action = entry.get('action')
    stock = entry.get('stock_size', 0)
    mod = entry.get('mod_size', 0)
    eff = 'add' if action == 'put' and actual_size is None else action
    if eff == 'add' and actual_size == mod and mod:             # already there (the stock check compares its content)
        growth, saved, peak = 0, 0, 0
    elif eff == 'add':
        growth, saved, peak = mod, 0, mod
    elif eff == 'delete':
        growth, saved, peak = 0, stock, stock
    elif eff == 'put':
        growth, saved, peak = max(0, mod - actual_size), actual_size, max(actual_size, mod)
    else:
        growth, saved, peak = max(0, mod - stock), saved_bytes(entry), max(stock, mod)
    return {'growth': growth, 'saved': saved, 'peak_temp': peak, 'action': eff}


def _lookup_actual(actual_sizes, entry):
    if not actual_sizes:
        return False, None
    if entry.get('id') in actual_sizes:
        return True, actual_sizes[entry.get('id')]
    for key in (os.path.normcase(entry.get('path', '')), entry.get('path')):
        if key in actual_sizes:
            return True, actual_sizes[key]
    return False, None


def _actual_size(root, rel):
    try:
        target = _target_path(root, rel)
        return os.path.getsize(target) if os.path.isfile(target) else None
    except (OSError, ModsError):
        return None


def disk_plan(root, entries, backups_dir, actual_sizes=None, disk_usage=None, work=0):
    """`work`: bytes a format 2 package unpacks beside the backup while it installs."""
    rows = []
    growth = largest = backup_bytes = 0
    for entry in entries:
        found, given = _lookup_actual(actual_sizes, entry)
        actual = given if found else _actual_size(root, entry['path'])
        per = plan_entry_disk(entry, root, actual)
        rows.append({'id': entry.get('id'), 'path': entry['path'], 'growth': per['growth'], 'saved': per['saved'],
                     'peak_temp': per['peak_temp']})
        growth += per['growth']
        backup_bytes += per['saved']
        largest = max(largest, per['peak_temp'])
    need_game = growth + largest + SAFETY
    need_backup = backup_bytes + BACKUP_SAFETY + work
    same = _same_volume(root, backups_dir)
    free_game = _free_space(root, disk_usage)
    free_backup = _free_space(backups_dir, disk_usage)
    need_total = need_game + need_backup
    if same:
        ok = free_game >= need_total
        free = free_game
        message = '' if ok else (
            f'Not enough disk space: Overtime needs {_gb(need_total)} ({need_total:,} bytes) on that drive; '
            f'{_gb(free)} ({free:,} bytes) free.')
    else:
        ok = free_game >= need_game and free_backup >= need_backup
        if ok:
            message = ''
        else:
            free = free_game if free_game < need_game else free_backup
            message = (f'Not enough disk space: Overtime needs {_gb(need_game)} ({need_game:,} bytes) on the game drive '
                       f'and {_gb(need_backup)} ({need_backup:,} bytes) on the backup drive; '
                       f'{_gb(free)} ({free:,} bytes) free.')
    return {'growth': growth, 'largest': largest, 'need_game': need_game, 'backup_bytes': backup_bytes,
            'need_backup': need_backup, 'same_volume': same, 'need_total': need_total,
            'free_game': free_game, 'free_backup': free_backup, 'ok': ok, 'message': message, 'entries': rows}


def disk_plan_revert(root, state, backup_dir, actual_sizes=None, disk_usage=None):
    rows = []
    largest = 0
    for rec in state.get('entries') or []:
        action = rec.get('action')
        if action == 'add':
            peak = 0
        else:
            found = False
            given = None
            if actual_sizes:
                for key in (rec.get('path'), os.path.normcase(rec.get('path', ''))):
                    if key in actual_sizes:
                        found, given = True, actual_sizes[key]
                        break
            cur = (given if found else _actual_size(root, rec.get('path', ''))) or 0
            peak = max(cur, rec.get('stock_size', 0))
        rows.append({'path': rec.get('path'), 'peak': peak})
        largest = max(largest, peak)
    need = largest + SAFETY
    if largest == 0:
        return {'largest_restore': 0, 'need_game': SAFETY, 'free_game': 0, 'ok': True, 'message': '',
                'entries': rows}
    free = _free_space(root, disk_usage)
    ok = free >= need
    message = '' if ok else (
        f'Not enough disk space to put the stock files back: this needs {_gb(need)} ({need:,} bytes) on the game drive; '
        f'{_gb(free)} ({free:,} bytes) free. Nothing was changed.')
    return {'largest_restore': largest, 'need_game': need, 'free_game': free, 'ok': ok, 'message': message,
            'entries': rows}


# --- backup state scanning ---------------------------------------------------------------------------------------------
def _bad_state_entry(rec, index):
    """'' when the saved state entry is well typed, else a short reason."""
    if not isinstance(rec, dict):
        return 'entry'
    for key in ('path', 'action', 'stock_size', 'stock_sha256', 'mod_size', 'mod_sha256', 'saved'):
        if key not in rec:
            return f'missing {key}'
    try:
        check_rel_path(rec['path'])
    except ModsError:
        return 'path'
    action = rec['action']
    if action not in ('patch', 'add', 'put', 'delete'):
        return 'action'
    for key in ('stock_size', 'mod_size'):
        if type(rec[key]) is not int or not (0 <= rec[key] <= (1 << 40)):
            return key
    for key in ('stock_sha256', 'mod_sha256'):
        value = rec[key]
        if value is not None and (not isinstance(value, str) or not HASH_RE.match(value)):
            return key
    saved = rec['saved']
    if not isinstance(saved, list):
        return 'saved'
    for span in saved:
        if not isinstance(span, (list, tuple)) or len(span) != 3 or any(type(x) is not int or x < 0 for x in span):
            return 'saved'
        if span[1] <= 0 or span[0] + span[1] > rec['stock_size']:
            return 'saved'
    if action in ('patch', 'put') and (rec['stock_sha256'] is None or rec['mod_sha256'] is None or rec['mod_size'] <= 0):
        return 'hashes'
    if action == 'add' and (rec['mod_sha256'] is None or rec['stock_sha256'] is not None or rec['stock_size'] != 0):
        return 'hashes'
    if action == 'delete' and (rec['stock_sha256'] is None or rec['mod_sha256'] is not None or rec['mod_size'] != 0):
        return 'hashes'
    return ''


def _validate_state_payload(root, state, backup_dir=''):
    """'' when the state looks usable, else a reason; path rule errors on entries are reported as 'unsafe-path'."""
    if not isinstance(state, dict) or state.get('schema') != STATE_SCHEMA:
        return 'schema'
    if not isinstance(state.get('name'), str) or not isinstance(state.get('version'), str):
        return 'name'
    if not isinstance(state.get('root'), str) or not state['root'].strip():
        return 'root'
    if state.get('status') not in ('installing', 'installed'):
        return 'status'
    pkg = state.get('package')
    if not isinstance(pkg, dict) or not isinstance(pkg.get('path'), str) \
            or type(pkg.get('size')) is not int or type(pkg.get('mtime_ns')) is not int \
            or not isinstance(pkg.get('manifest_sha256'), str) or not HASH_RE.match(pkg['manifest_sha256']):
        return 'package'
    dirs = state.get('created_dirs')
    if not isinstance(dirs, list):
        return 'created_dirs'
    for rel in dirs:
        if not isinstance(rel, str):
            return 'created_dirs'
        try:
            check_rel_path(rel, folder=True)
        except ModsError:
            return 'created_dirs'
        if root and not _folder_ok(root, rel):
            return 'created_dirs'
    entries = state.get('entries')
    if not isinstance(entries, list):
        return 'entries'
    for i, rec in enumerate(entries):
        why = _bad_state_entry(rec, i)
        if why:
            return f'entry:{why}'
    return ''


def find_states(root, backups_dir):
    """Read-only scan of backups_dir/*/state.json; never creates folders and never raises for corrupt backups."""
    if not root or not isinstance(root, str) or not str(root).strip():
        return {'states': [], 'problems': []}
    states, problems = [], []
    try:
        names = sorted(os.listdir(backups_dir))
    except OSError:
        return {'states': [], 'problems': []}
    norm_root = os.path.normcase(os.path.abspath(root))
    for name in names:
        folder = os.path.join(backups_dir, name)
        if not os.path.isdir(folder):
            continue
        state_path = os.path.join(folder, 'state.json')
        if not os.path.isfile(state_path):
            continue
        parsed_root = None
        data = None
        try:
            with open(state_path, encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get('root'), str) and data['root'].strip():
                parsed_root = data['root']
        except (OSError, ValueError, RecursionError):
            data = None
        state_root = parsed_root if parsed_root else root
        why = _validate_state_payload(state_root, data) if data is not None else 'unreadable'
        manifest_ok = False
        if not why:
            try:
                with open(os.path.join(folder, 'manifest.json'), encoding='utf-8') as f:
                    manifest = json.load(f)
                manifest_ok = isinstance(manifest, dict) and isinstance(manifest.get('entries'), list)
            except (OSError, ValueError, RecursionError):
                manifest_ok = False
            if not manifest_ok:
                why = 'manifest'
        if why:
            problems.append({'dir': folder, 'root': parsed_root,
                             'message': 'A saved mod backup could not be read and was left alone.'})
            continue
        if os.path.normcase(os.path.abspath(data['root'])) != norm_root:
            continue
        try:
            started = float(data.get('started') or 0)
        except (TypeError, ValueError):
            started = 0
        when = datetime.datetime.fromtimestamp(started).strftime('%Y-%m-%d %H:%M') if started else ''
        states.append({**data, 'dir': folder, 'when': when})
    states.sort(key=lambda s: float(s.get('started') or 0), reverse=True)
    return {'states': states, 'problems': problems}


def sets_teams(root):
    """True when an installed (or half installed) mod package decides this game's team and arena colours.

    An install by type gives the databases the art of the ticked types only (mods_part), so there Rosters and ratings
    alone bring no team colours: the team, jersey and arena tables stay the original ones."""
    found = find_states(root, paths.app_path(paths.BACKUPS, 'mods'))
    here = os.path.normcase(os.path.abspath(root)) if root else ''
    if any(p.get('root') and os.path.normcase(os.path.abspath(p['root'])) == here for p in found['problems']):
        return True                         # a backup that cannot be read: something is installed, nobody knows what

    def team_art(s):
        return {'jerseys', 'arena'} if s.get('split') is True else {'jerseys', 'arena', 'rosters'}
    return any(s.get('status') != 'installed' or not isinstance(s.get('types'), list)
               or not team_art(s).isdisjoint(s['types'])
               for s in found['states'])


# --- format 2 ------------------------------------------------------------------------------------------------------------
def check_sources(root, package, cancelled=None, under=None):
    """[{path, state}] of the files a format 2 package copies from, and does not write itself, that are not as it needs
    them. `package` is a fresh read_package(). Those it does write are covered by the stock check of the entries."""
    if package.get('format') != 2:
        return []
    written = {e['path'].lower() for e in package['entries']}
    ops, out = None, []
    for i, source in enumerate(package['slim']['sources']):
        if source['path'].lower() in written:
            continue
        target, exists = _check_target_plain(root, source['path'], check_temps=False)
        if not exists:
            out.append({'path': source['path'], 'state': 'missing'})
            continue
        copy = (under or {}).get(source['path'].lower())
        target = copy[0] if copy else target
        if os.path.getsize(target) == source['size'] and hash_file(target, cancelled=cancelled) == source['sha256']:
            continue
        ops = ops or mods_slim.Ops(package, cancelled)      # only the places it copies from need to be right
        if mods_slim.used_hash(target, ops.used(i), cancelled) != source['used_sha256']:
            out.append({'path': source['path'], 'state': 'different'})
    return out


# --- apply / rollback / revert -----------------------------------------------------------------------------------------
def _write_ranges_from_inflate(package_path, entry, temp_f, cancelled):
    path = entry['path']
    ranges = entry['ranges']
    expected = entry['range_bytes']

    def damaged():
        raise ModsError(f'This mod package is damaged: its file data for {path} is not valid.', code='damaged')

    state = {'i': 0, 'pos': 0, 'written': 0}

    def place(data):
        view = memoryview(data)
        at = 0
        while at < len(view):
            if state['i'] >= len(ranges):
                damaged()
            off, length = ranges[state['i']]
            take = min(length - state['pos'], len(view) - at)
            if take <= 0:
                damaged()
            temp_f.seek(off + state['pos'])
            temp_f.write(view[at:at + take])
            at += take
            state['pos'] += take
            state['written'] += take
            if state['written'] > expected:
                damaged()
            if state['pos'] == length:
                state['i'] += 1
                state['pos'] = 0

    d = zlib.decompressobj(-15)
    remaining = entry['blob_length']
    try:
        with open(package_path, 'rb') as pf:
            pf.seek(entry['blob_offset'])
            while remaining > 0:
                if cancelled and cancelled():
                    raise Cancelled('Cancelled.')
                chunk = pf.read(min(BUFF, remaining))
                if not chunk:
                    damaged()
                remaining -= len(chunk)
                try:
                    out = d.decompress(chunk)
                except zlib.error:
                    damaged()
                if out:
                    place(out)
                if d.unused_data:
                    damaged()
                if d.eof and remaining > 0:
                    damaged()
                if d.eof and d.unused_data:
                    damaged()
        try:
            tail = d.flush()
        except zlib.error:
            damaged()
        if tail:
            place(tail)
    except zlib.error:
        damaged()
    if not d.eof or d.unused_data != b'' or state['written'] != expected \
            or state['i'] != len(ranges) or state['pos'] != 0:
        damaged()


def _saved_spans_for_patch(entry):
    stock = entry['stock_size']
    spans = []
    for off, length in entry['ranges']:
        start = max(0, min(off, stock))
        end = max(0, min(off + length, stock))
        if end > start:
            spans.append((start, end - start))
    if entry['mod_size'] < stock:
        tail = max(0, entry['mod_size'])
        start = max(0, min(tail, stock))
        if stock > start:
            spans.append((start, stock - start))
    return spans


def _ensure_parent_dirs(root, rel, state, backup_dir, cancelled):
    root_abs = os.path.abspath(root)
    segs = check_rel_path(rel).split('\\')[:-1]
    cur = root_abs
    for seg in segs:
        if cancelled and cancelled():
            raise Cancelled('Cancelled.')
        cur = os.path.join(cur, seg)
        if os.path.lexists(cur):
            try:
                st = os.lstat(cur)
            except OSError:
                raise _safe_error(rel)
            if os.path.islink(cur) or _is_reparse(st) or not stat.S_ISDIR(st.st_mode):
                raise _safe_error(rel)
        else:
            os.mkdir(cur)
            rel_dir = os.path.relpath(cur, root_abs).replace('/', '\\')
            state.setdefault('created_dirs', []).append(rel_dir)
            _write_state(backup_dir, state)


def _append_span(target, off, length, data_f, cancelled, data_pos):
    with open(target, 'rb') as src:
        src.seek(off)
        _copy_stream(src, data_f, length, cancelled)
    return [off, length, data_pos]


def _restore_entry(root, rec, data_path, hashfn, cancelled=None):
    action = rec['action']
    target, exists = _check_target_plain(root, rec['path'])
    if action == 'add':
        if exists:
            if cancelled and cancelled():
                raise Cancelled('Cancelled.')
            os.remove(target)
        if os.path.lexists(target):
            raise ModsError(f'The mod file could not be removed: {rec["path"]}.')
        return 'restored'
    stock_size = rec['stock_size']
    stock_sha = rec['stock_sha256']
    temp = target + RESTORE_SUFFIX
    try:
        _remove_temp(temp)
        with open(temp, 'wb') as out:
            if action in ('patch', 'put'):
                if os.path.isfile(target):
                    with open(target, 'rb') as src:
                        while True:
                            if cancelled and cancelled():
                                raise Cancelled('Cancelled.')
                            chunk = src.read(BUFF)
                            if not chunk:
                                break
                            out.write(chunk)
                out.truncate(stock_size)
            else:  # delete: the target is absent; the saved spans are the whole stock file
                out.truncate(stock_size)
            if rec.get('saved'):
                with open(data_path, 'rb') as dataf:
                    for off, length, pos in rec['saved']:
                        if cancelled and cancelled():
                            raise Cancelled('Cancelled.')
                        dataf.seek(pos)
                        out.seek(off)
                        _copy_stream(dataf, out, length, cancelled)
            out.truncate(stock_size)
        durable.flush(temp)
        _replace(temp, target)
        sha = _call_hash(hashfn, target, cancelled)
        if os.path.getsize(target) != stock_size or sha != stock_sha:
            raise ModsError(f'The restored file did not verify: {rec["path"]}.')
        return 'restored'
    except BaseException:
        _remove_temp(temp)
        raise


def _still_stock(root, rec, hashfn):
    """True when the file is still the original: the install stopped before it was written."""
    if rec['action'] == 'add':
        return False
    target = _target_path(root, rec['path'])
    return os.path.isfile(target) and os.path.getsize(target) == rec['stock_size'] \
        and _call_hash(hashfn, target) == rec['stock_sha256']


def _keep_added(root, entry, fill, hashfn):
    """A new file that was there before this install stays, with the content it had: the package's."""
    target, exists = _check_target_plain(root, entry['path'])
    size, sha = entry['mod_size'], entry['mod_sha256']
    if exists and os.path.getsize(target) == size and _call_hash(hashfn, target) == sha:
        return
    temp = target + RESTORE_SUFFIX
    try:
        _remove_temp(temp)
        with open(temp, 'wb') as out:
            out.truncate(size)
            fill(entry, out, None)
        durable.flush(temp)
        if _call_hash(hashfn, temp) != sha:
            raise ModsError(f'The restored file did not verify: {entry["path"]}.')
        _replace(temp, target)
    finally:
        _remove_temp(temp)


def _rollback(root, state_entries, state, backup_dir, data_path, hashfn, package, fill):
    failures = []
    there = {e['path']: e for e in package['entries']}
    for rec in reversed(list(state_entries)):
        try:
            if rec.get('was_there'):
                _keep_added(root, there[rec['path']], fill, hashfn)
                continue
            if _still_stock(root, rec, hashfn):
                continue                    # copying it again needs its size free, and another program may hold it
            _restore_entry(root, rec, data_path, hashfn, cancelled=None)
        except Exception:  # noqa: BLE001 (rollback restores the others)
            failures.append(rec.get('path', ''))
    _remove_created_dirs(root, state)
    return failures


def _stock_mismatch_message(snapshot, problems):
    lines = [f'  {p["path"]}: {p["state"]}' for p in problems[:15]]
    if len(problems) > 15:
        lines.append(f'  ... and {len(problems) - 15} more')
    requires = snapshot.get('requires', '') if isinstance(snapshot, dict) else ''
    return ('Your game files do not match the stock version this mod needs:\n' + '\n'.join(lines)
            + f'\nThis mod needs: {requires}')


def apply(root, package, snapshot, backups_dir, *, report=None, cancelled=None, game_problem=None, hash_file=None,
          skip=(), finish=None):
    """Installs the package. `skip` leaves out whole files (lower-case paths); `finish(state, save, data_path)` runs before the
    backup is marked installed and may change installed files further (mods_part): then each .toc is backed up whole."""
    say = report or (lambda text, progress=None, amount='': None)
    is_cancelled = cancelled or (lambda: False)
    hashfn = _pick_hash(hash_file)
    gp = game_problem if game_problem is not None else (lambda: globals()['game_problem'](root))

    if not isinstance(package, dict) or not isinstance(snapshot, dict):
        raise ModsError(IDENTITY_MESSAGE, code='identity')
    if package.get('package', {}).get('manifest_sha256') != snapshot.get('package', {}).get('manifest_sha256') \
            or package.get('entries') != snapshot.get('entries'):
        raise ModsError(IDENTITY_MESSAGE, code='identity')
    entries = package['entries']
    # pre-flight gates (no writes)
    facts = game_facts(root)
    backup_states = find_states(root, backups_dir)
    unreadable = next((p for p in backup_states['problems']
                       if p.get('root') and root and os.path.normcase(os.path.abspath(p['root']))
                       == os.path.normcase(os.path.abspath(root))), None)
    newest = backup_states['states'][0] if backup_states['states'] else None
    if unreadable:
        state_info = {'status': 'unreadable', 'problem': MSG_BACKUP_UNREADABLE}
    elif newest:
        state_info = {'status': newest.get('status'), 'name': newest.get('name'), 'version': newest.get('version'),
                      'problem': ''}
    else:
        state_info = None
    g = gate(root, facts, state_info)
    if g['gate'] != 'ok':
        raise ModsError(g['message'], code=g['code'])
    msg = gp()
    if msg:
        raise ModsError(msg)
    try:
        verify_package_identity(package['package']['path'], snapshot)
    except ModsError:
        raise
    # path safety and plain targets for every entry, before any write
    for entry in entries:
        _check_target_plain(root, entry['path'])
    # stock gate: re-hash every entry in this job (never the cache)
    gate_stats = {}
    for entry in entries:
        try:
            target = _target_path(root, entry['path'])
            st = os.lstat(target) if os.path.lexists(target) else None
            gate_stats[entry.get('id')] = None if st is None else (st.st_size, st.st_mtime_ns)
        except (OSError, ModsError):
            gate_stats[entry.get('id')] = None
    try:
        checked = check_entries(root, entries, cancelled=is_cancelled, hash_file=hashfn, hashes=None)
    except Cancelled as err:
        raise Cancelled('Cancelled. Nothing was changed.') from err
    if any(r['state'] != 'stock' for r in checked['entries']):
        if any(r['state'] == 'installed' for r in checked['entries']):
            raise ModsError(MSG_ALREADY_IN_PLACE, code='already-in-place')
        problems = [{'path': r['path'], 'state': r['state']} for r in checked['entries']
                    if r['state'] in ('missing', 'different')]
        raise ModsError(_stock_mismatch_message(snapshot, problems), code='stock')
    slim = package.get('format') == 2
    if slim:
        try:
            problems = check_sources(root, package, is_cancelled)
        except Cancelled as err:
            raise Cancelled('Cancelled. Nothing was changed.') from err
        if problems:
            raise ModsError(_stock_mismatch_message(snapshot, problems), code='stock')
    plan = disk_plan(root, entries, backups_dir, work=package['totals'].get('fresh_bytes', 0))
    if not plan['ok']:
        raise ModsError(plan['message'], code='disk')
    msg = gp()
    if msg:
        raise ModsError(msg)
    if is_cancelled():
        raise Cancelled('Cancelled. Nothing was changed.')
    entries = [e for e in entries if e['path'].replace('/', '\\').lower() not in skip]

    backup_dir = None
    data_path = None
    state_entries = []
    state = None
    halted = threading.Event()
    reader = concurrent.futures.ThreadPoolExecutor(HASHERS - 1)
    reading = []                                    # read-backs under way, oldest first
    verified = {}                                   # target -> (size, mtime_ns, digest) as read back
    unpacked = None                                 # format 2: the package's own bytes, unpacked

    def fill(entry, out, stop_now):
        """Writes the package's ranges of one file into `out`."""
        if unpacked is None:
            return _write_ranges_from_inflate(package['package']['path'], entry, out, stop_now)
        before = mods_slim.Files(root, records=state_entries, data_path=data_path)
        with contextlib.closing(unpacked.ranges(entry['id'], before, stop_now)) as parts:
            for off, data in parts:
                out.seek(off)
                out.write(data)

    def read_back(target, rec):
        halt = lambda: halted.is_set() or is_cancelled()  # noqa: E731
        st = os.stat(target)
        if hashfn is _OWN_HASH:
            digest = _digest(target, cancelled=halt)
            sha = digest.hexdigest()
        else:
            digest, sha = None, _call_hash(hashfn, target, halt)
        if os.path.getsize(target) != rec['mod_size'] or sha != rec['mod_sha256']:
            raise ModsError(f'The installed file did not verify: {rec["path"]}.')
        if digest is not None:
            verified[os.path.normcase(target)] = (st.st_size, st.st_mtime_ns, digest)

    def settle(keep):
        """Takes the results of finished read-backs, and waits until no more than `keep` are still under way."""
        while reading and (len(reading) > keep or reading[0].done()):
            reading.pop(0).result()

    try:
        os.makedirs(backups_dir, exist_ok=True)
        if slim:
            say('Unpacking the package...', -1, '')
            unpacked = mods_slim.Reader(package, backups_dir, cancelled=is_cancelled)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
        backup_dir = os.path.join(backups_dir, stamp)
        suffix = 1
        while os.path.exists(backup_dir):
            backup_dir = os.path.join(backups_dir, f'{stamp}-{suffix}')
            suffix += 1
        os.mkdir(backup_dir)
        _write_json_atomic(os.path.join(backup_dir, 'manifest.json'), snapshot)
        now = time.time()
        state = {'schema': STATE_SCHEMA, 'name': snapshot.get('name', ''), 'version': snapshot.get('version', ''),
                 'root': os.path.abspath(root), 'package': dict(snapshot['package']), 'status': 'installing',
                 'started': now, 'updated': now, 'created_dirs': [], 'entries': []}
        _write_state(backup_dir, state)
        data_path = os.path.join(backup_dir, 'data.bin')
        with open(data_path, 'wb'):
            pass
        total_backed = 0
        total = len(entries)
        for i, entry in enumerate(entries):
            if is_cancelled():
                raise Cancelled('Cancelled.')
            settle(HASHERS - 2)
            say(f'Installing {os.path.basename(entry["path"].replace("\\", "/"))}', i / total if total else 0,
                f'{i + 1} of {total} files')
            msg = gp()
            if msg:
                raise ModsError(msg, code='process')
            target, exists = _check_target_plain(root, entry['path'])
            action = entry['action']
            eff_action = action
            stock_size_rec = entry.get('stock_size', 0)
            stock_sha_rec = entry.get('stock_sha256')
            mod_size_rec = entry.get('mod_size', 0)
            mod_sha_rec = entry.get('mod_sha256')
            # a changed target since the stock gate is checked again before its backup
            try:
                st = os.lstat(target) if os.path.lexists(target) else None
                sig = None if st is None else (st.st_size, st.st_mtime_ns)
            except OSError:
                sig = None
            if action != 'put' and sig != gate_stats.get(entry.get('id')):
                now_state = _entry_state_impl(entry, root, hashfn, cancelled=is_cancelled, hashes=None)
                if now_state['state'] != 'stock':
                    raise ModsError(f'A game file changed while installing: {entry["path"]}.', code='changed')
            spans = []
            if action == 'put':
                if exists:
                    eff_action = 'put'
                    stock_size_rec = os.path.getsize(target)
                    stock_sha_rec = _call_hash(hashfn, target, is_cancelled)
                    if stock_size_rec > 0:
                        spans.append((0, stock_size_rec))
                else:
                    eff_action = 'add'
                    stock_size_rec, stock_sha_rec = 0, None
            elif action == 'add':
                eff_action = 'add'
            elif action == 'delete':
                eff_action = 'delete'
                spans.append((0, stock_size_rec))
            else:
                eff_action = 'patch'
                whole = finish is not None and entry['path'].lower().endswith('.toc')
                spans = [(0, stock_size_rec)] if whole and stock_size_rec else _saved_spans_for_patch(entry)
            saved = []
            try:
                data_f = open(data_path, 'ab')
            except OSError:
                raise
            try:
                for off, length in spans:
                    if is_cancelled():
                        raise Cancelled('Cancelled.')
                    pos = total_backed
                    _append_span(target, off, length, data_f, is_cancelled, pos)
                    saved.append([off, length, pos])
                    total_backed += length
                data_f.flush()
            finally:
                data_f.close()
            durable.flush(data_path)
            rec = {'path': entry['path'], 'action': eff_action, 'stock_size': stock_size_rec,
                   'stock_sha256': stock_sha_rec, 'mod_size': mod_size_rec, 'mod_sha256': mod_sha_rec,
                   'saved': saved}
            if action == 'add' and exists:
                rec['was_there'] = True             # a failed install leaves it; Revert takes it out
            state_entries.append(rec)
            state['entries'] = state_entries
            _write_state(backup_dir, state)
            temp = target + NEW_SUFFIX
            try:
                if rec.get('was_there'):
                    pass                            # the stock check read it: it is the mod's file already
                elif eff_action == 'delete':
                    if exists:
                        os.remove(target)
                    if os.path.lexists(target):
                        raise ModsError(f'The file could not be removed: {entry["path"]}.')
                else:
                    _ensure_parent_dirs(root, entry['path'], state, backup_dir, is_cancelled)
                    _remove_temp(temp)
                    with open(temp, 'wb') as out:
                        if eff_action == 'patch' or (eff_action == 'put' and exists):
                            with open(target, 'rb') as src:
                                while True:
                                    if is_cancelled():
                                        raise Cancelled('Cancelled.')
                                    chunk = src.read(BUFF)
                                    if not chunk:
                                        break
                                    out.write(chunk)
                        out.truncate(mod_size_rec)
                        fill(entry, out, is_cancelled)
                        out.truncate(mod_size_rec)
                    durable.flush(temp)
                    if is_cancelled():
                        raise Cancelled('Cancelled.')
                    _replace(temp, target)
                    reading.append(reader.submit(read_back, target, rec))
            except BaseException:
                _remove_temp(temp)
                raise
        settle(0)
        if finish is not None:
            msg = gp()                      # hashing every changed file before it took a while
            if msg:
                raise ModsError(msg, code='process')
            save = lambda: _write_state(backup_dir, state)  # noqa: E731
            save.verified = verified                # what was just read back need not be read again
            finish(state, save, data_path)
            state['left_out'] = len(package['entries']) - len(entries)
        state['status'] = 'installed'
        _write_state(backup_dir, state)
        return {'files': total, 'backup_dir': backup_dir, 'backed_up_bytes': total_backed,
                'created_dirs': list(state.get('created_dirs') or [])}
    except BaseException as err:
        halted.set()                                # nothing may still be reading a file the rollback replaces
        reader.shutdown(wait=True, cancel_futures=True)
        if backup_dir is None:
            if isinstance(err, Cancelled):
                raise Cancelled(_join_sentence('Cancelled.', 'Nothing was changed.')) from err
            if isinstance(err, ModsError):
                raise
            raise ModsError(_join_sentence(str(err) or 'The install failed.', 'Nothing was changed.')) from err
        if not state_entries:
            _drop_backup(backup_dir)
            if isinstance(err, Cancelled):
                raise Cancelled(_join_sentence('Cancelled.', 'Nothing was changed.')) from err
            why = str(err) or 'The install failed.'
            raise ModsError(_join_sentence(why, 'Nothing was changed.'), code=getattr(err, 'code', '')) from err
        failures = _rollback(root, state_entries, state or {}, backup_dir, data_path, hashfn, package, fill)
        if not failures:
            _drop_backup(backup_dir)
            if isinstance(err, Cancelled):
                raise Cancelled(_join_sentence('Cancelled.', 'The stock files were put back.')) from err
            why = str(err) or 'The install failed.'
            raise ModsError(_join_sentence(why, 'The stock files were put back.'),
                            code=getattr(err, 'code', '')) from err
        why_clean = 'Cancelled' if isinstance(err, Cancelled) else str(err or 'The install failed.').strip().rstrip('.')
        raise ModsError(f'Install failed ({why_clean}) and the stock files could not all be put back. '
                        f'The backup is kept at {backup_dir}; press Revert to try again.', code='rollback') from err
    finally:
        halted.set()
        reader.shutdown(wait=True, cancel_futures=True)
        if unpacked is not None:
            unpacked.close()


def _incomplete_backup_paths(state, backup_dir):
    data_path = os.path.join(backup_dir, 'data.bin')
    try:
        data_size = os.path.getsize(data_path)
    except OSError:
        data_size = -1
    bad = []
    for rec in state.get('entries') or []:
        saved = rec.get('saved') or []
        if saved:
            need = max(pos + length for _off, length, pos in saved)
            if data_size < need:
                bad.append(rec['path'])
    return bad


def _is_base(target, rec, cancelled):
    """True for a file an install by type was stopped in: the package's file, with or without some bytes after it."""
    base, sha = rec.get('base_size'), rec.get('base_sha256')
    if type(base) is not int or not isinstance(sha, str) or not base <= os.path.getsize(target) <= rec['mod_size']:
        return False
    digest = hashlib.sha256()
    with open(target, 'rb') as f:
        left = base
        while left > 0:
            if cancelled():
                raise Cancelled('Cancelled.')
            data = f.read(min(BUFF, left))
            digest.update(data)
            left -= len(data)
    return digest.hexdigest() == sha


def revert(root, state, backup_dir, *, report=None, cancelled=None, game_problem=None, hash_file=None):
    say = report or (lambda text, progress=None, amount='': None)
    is_cancelled = cancelled or (lambda: False)
    hashfn = _pick_hash(hash_file)
    gp = game_problem if game_problem is not None else (lambda: globals()['game_problem'](root))
    if not state or not isinstance(state, dict):
        raise ModsError(MSG_NO_OVERTIME_STATE, code='no-state')
    if not root or not _shape(root):
        raise ModsError(shape_problem(root) or MSG_BAD_SHAPE, code='shape')
    why = _validate_state_payload(root, state, backup_dir)
    if why:
        if why == 'entry:path':
            # path rule message for a state entry naming protected metadata or unsafe path
            for rec in state.get('entries') or []:
                try:
                    check_rel_path(rec.get('path', ''))
                except ModsError as err:
                    raise ModsError(str(err), code='unsafe-path')
        raise ModsError(MSG_BACKUP_UNREADABLE, code='backup-unreadable')
    for rec in state.get('entries') or []:
        try:
            _check_target_plain(root, rec['path'])
        except ModsError as err:
            if err.code == 'unsafe-path':
                raise
            raise
    if not backup_dir or not os.path.isdir(backup_dir) \
            or not os.path.isfile(os.path.join(backup_dir, 'state.json')):
        raise ModsError(MSG_NO_OVERTIME_STATE, code='no-state')
    msg = gp()
    if msg:
        raise ModsError(msg)
    plan = disk_plan_revert(root, state, backup_dir)
    if plan['largest_restore'] > 0 and not plan['ok']:
        raise ModsError(plan['message'], code='disk')
    bad_data = _incomplete_backup_paths(state, backup_dir)
    if bad_data:
        raise ModsError('The Overtime mod backup is incomplete, so its files could not be put back: '
                        + ', '.join(bad_data[:15]) + '. Nothing was changed.', code='backup-incomplete')
    recs = list(state.get('entries') or [])
    total = len(recs)
    # conflict check (read only, hashing with cancel)
    read = {}                               # (target, size, mtime_ns) -> sha256: an unchanged file is read once

    def sha_of(target, halt):
        st = os.stat(target)
        key = (os.path.normcase(target), st.st_size, st.st_mtime_ns)
        if key not in read:
            read[key] = _call_hash(hashfn, target, halt)
        return read[key]

    def unchanged(rec, halt):
        target, exists = _check_target_plain(root, rec['path'])
        action = rec['action']
        if action == 'add':
            ok = not exists
            if exists:
                ok = os.path.getsize(target) == rec['mod_size'] and sha_of(target, halt) == rec['mod_sha256']
        elif action in ('patch', 'put'):
            ok = False
            if exists:
                size = os.path.getsize(target)
                if size == rec['mod_size'] and sha_of(target, halt) == rec['mod_sha256']:
                    ok = True
                elif size == rec['stock_size'] and sha_of(target, halt) == rec['stock_sha256']:
                    ok = True
        else:  # delete
            if not exists:
                ok = True
            else:
                ok = os.path.getsize(target) == rec['stock_size'] and sha_of(target, halt) == rec['stock_sha256']
        if not ok and action != 'delete' and exists:
            ok = _is_base(target, rec, halt)
        return ok

    def step(i):
        say(f'Checking {os.path.basename(recs[i]["path"].replace("\\", "/"))}', i / total, f'{i} of {total} files')

    try:
        conflicts = [rec['path'] for rec, ok in zip(recs, _in_threads(unchanged, recs, is_cancelled, step=step)) if not ok]
    except Cancelled:
        raise Cancelled('Cancelled. Nothing was changed.')
    if conflicts:
        raise ModsError('These files were changed by something else since the mod was installed: '
                        + ', '.join(conflicts[:15]) + f'. The backup was kept at {backup_dir}.', code='conflict')
    # restore in reverse order
    k = 0
    already = 0
    failures, reasons = [], []
    for rec in recs:                        # a power cut can leave these behind (mods_part writes tables through the last)
        target = _target_path(root, rec['path'])
        for suffix in (NEW_SUFFIX, RESTORE_SUFFIX) + (('.overtime-new',) if rec['path'].lower().endswith('.toc') else ()):
            _remove_temp(target + suffix)
    data_path = os.path.join(backup_dir, 'data.bin')
    for rec in reversed(recs):
        if is_cancelled():
            raise Cancelled(f'Cancelled. Put back {k} of {total} files. Press Revert to try again; '
                            f'the backup is kept at {backup_dir}.')
        msg = gp()                          # the check above reads every file, which can take minutes
        if msg:
            raise ModsError(_join_sentence(msg, f'Put back {k} of {total} files. Press Revert to try again; '
                                                f'the backup is kept at {backup_dir}.'), code='process')
        say(f'Restoring {os.path.basename(rec["path"].replace("\\", "/"))}', k / total if total else 0,
            f'{k} of {total} files')
        if is_cancelled():
            raise Cancelled(f'Cancelled. Put back {k} of {total} files. Press Revert to try again; '
                            f'the backup is kept at {backup_dir}.')
        try:
            target, exists = _check_target_plain(root, rec['path'])
            if rec['action'] == 'add':
                if exists:
                    os.remove(target)
                if os.path.lexists(target):
                    raise ModsError(f'The mod file could not be removed: {rec["path"]}.')
                k += 1
                continue
            if exists and os.path.getsize(target) == rec['stock_size'] \
                    and sha_of(target, is_cancelled) == rec['stock_sha256']:
                already += 1
                k += 1
                continue
            _restore_entry(root, rec, data_path, hashfn, cancelled=is_cancelled)
            k += 1
        except Cancelled:
            raise Cancelled(f'Cancelled. Put back {k} of {total} files. Press Revert to try again; '
                            f'the backup is kept at {backup_dir}.')
        except Exception as err:  # noqa: BLE001 (keep restoring the others)
            failures.append(rec['path'])
            reasons.append(err)
    if failures:
        raise ModsError('These files did not come back to stock: ' + ', '.join(failures[:15])
                        + ('. Another program has game files open. Close it, then press Revert again'
                           if any(isinstance(e, PermissionError) or isinstance(e.__cause__, PermissionError) for e in reasons)
                           else f'. First problem: {str(reasons[0]).rstrip(".")}. Press Revert to try again')
                        + f'. The backup was kept in {backup_dir}.', code='restore-failed')
    _remove_created_dirs(root, state)
    try:
        _remove_backup(backup_dir)
    except OSError as err:
        raise ModsError(f'The stock game files are back, but Overtime could not remove its backup in {backup_dir} '
                        f'({err.strerror or err}). Press Revert again to finish.', code='backup-left') from err
    return {'files': total, 'already_stock': already}
