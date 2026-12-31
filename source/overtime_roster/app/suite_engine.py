"""Suite engine: game facts, write gates, snapshots/journal, undo/restore and the single write transaction.

Plain data in and out: no Controller and no Part. Every injectable dependency (processes, program_path, game_info,
disk_usage) defaults to None and is resolved inside the call at call time so tests can monkeypatch after import.
Headless and stdlib-only; docs/CONTRACT.md "Suite".
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import time

from . import suite_common, suite_gen4b
from .suite_common import (
    Cancelled, RestoreConflict, SuiteError, TMP_SUFFIX,
    PENDING_MARK, RESTORED_MARK,
)

MSG_NO_GAME = 'No game folder was found. Set the game in Settings first.'
MSG_BAD_SHAPE = 'This folder is not an NHL24PC game folder (no game\\eboot.bin).'
MSG_GAME_RUNNING = 'NHL 24 is running. Close it first, then try again.'
MSG_SHADPS4 = 'The PS4 emulator (shadps4.exe) is running. Close it first, then try again.'
MSG_LAUNCHER = "The game's launcher is open. Close it first, then try again."
MSG_LAUNCHER_UNKNOWN = 'A program named launcher.exe is running and Windows does not say whose it is. Close it first.'
MSG_PROCESSES = 'Windows does not say which programs run, so the game files were not touched. Try again.'
MSG_MODS_INSTALLED = 'A mod package is installed by the Mods tab. Revert it on the Mods tab first. Nothing was changed.'
MSG_MODS_LAYERED = ('A mod package is installed by the Mods tab. Suite changes are layered on top of it; '
                    'revert the mod on the Mods tab to put the stock game files back.')
MSG_CENTRE_ICE_BACKUP = ("Centre Ice's own installer has a backup in this game folder. Overtime will not change it; "
                         "use Centre Ice's Uninstall first or leave it alone.")
MSG_EU = ('Your game is the EU build (CUSA37934). Overtime was built for the US game (CUSA37933) and will not change '
          'it. Nothing was changed.')
MSG_UNKNOWN_VERSION = 'Your game version could not be read, so nothing was changed.'
MSG_BASE_ONLY = ('Your game is the US 01.00 base only (no game-UPDATE\\Patch). Changing game files needs the US 1.60 '
                 'update. Nothing was changed.')
MSG_BASE_PATCH_ONLY = ('Your game has a game\\Patch folder but no game-UPDATE folder (the US 1.60 update). Changing '
                       'game files needs the US 1.60 update. Nothing was changed.')
MSG_NO_PATCH = ('Your game has no Patch layer (game-UPDATE\\Patch). Changing game files needs the US 1.60 update. '
                'Nothing was changed.')
MSG_NO_TOC_CAS = 'No TOC or CAS files found.'
MSG_TOC_CHANGED = 'The TOC changed after Overtime read it. Nothing was changed.'
MSG_SHORTER_CAS = ("The game's CAS files are shorter than when Overtime changed them, so they cannot be put back "
                   'safely. Nothing was changed.')
MSG_UNDO_COVERED = ('Something else changed the game files after that unfinished change, so it cannot be put back now. '
                    'If a mod package is installed, revert it on the Mods tab first, then press Undo last again. '
                    'Nothing was changed.')
MSG_UNDER_PACKAGE = ('A mod package was installed after that change, so putting the older files back would break it. Revert the '
                     'package on the Mods tab first, then try again. Nothing was changed.')
MSG_NOTHING_UNDO = 'There is nothing to undo for this game folder.'
MSG_UNDO_CONFLICT = ('The game files changed after that change was applied, so Overtime will not undo it. Undo only '
                     'the newest change.')
MSG_HALF_UNDONE = ('Putting the files back stopped half way ({why}). Press "Undo last change" to finish it.')
MSG_HALF_STOCK = 'Putting the stock files back stopped half way{why}. Press "Restore stock game" to finish it.'
MSG_ORPHAN_NOTHING = 'The unfinished change had not written anything. Nothing was changed.'
MSG_ORPHAN_RESTORED = 'Put the game back to how it was before the unfinished change.'
MSG_PUTBACK_FAILED = ('Overtime could not put the stock files back. The backup is kept at backups\\suite\\{folder}; '
                      'use Undo or Restore stock to try again.')

_MODS_STATE_SCAN = 64
_MODS_STATE_MAX = 1024 * 1024

_NAME_GAME = {'nhl24.exe', 'nhl24_new.exe', 'nhl24pc.exe'}


# --- path safety ------------------------------------------------------------------------------------------------------
def _is_reparse(st):
    try:
        if hasattr(st, 'st_file_attributes'):
            return bool(st.st_file_attributes & 0x400)
    except Exception:
        pass
    try:
        return stat.S_ISLNK(st.st_mode)
    except Exception:
        return False


def _normcase_path(path):
    return os.path.normcase(os.path.abspath(path))


def plain_file_in_root(root, abs_path):
    """True when abs_path is a plain existing file (not symlink/reparse) inside root."""
    try:
        if not os.path.isfile(abs_path):
            return False
        st = os.lstat(abs_path)
        if os.path.islink(abs_path) or _is_reparse(st) or not stat.S_ISREG(st.st_mode):
            return False
        root_real = os.path.realpath(os.path.abspath(root))
        target_real = os.path.realpath(os.path.abspath(abs_path))
        if os.path.commonpath([root_real, target_real]) != root_real:
            return False
    except (OSError, ValueError):
        return False
    return True


def _plain_dir_in_root(root, abs_path):
    try:
        if not os.path.isdir(abs_path) or os.path.islink(abs_path):
            return False
        st = os.lstat(abs_path)
        if _is_reparse(st) or not stat.S_ISDIR(st.st_mode):
            return False
        root_real = os.path.realpath(os.path.abspath(root))
        target_real = os.path.realpath(os.path.abspath(abs_path))
        return os.path.commonpath([root_real, target_real]) == root_real
    except (OSError, ValueError):
        return False


def _path_error(path):
    return SuiteError(f'A game file this change writes is not a plain file inside the game folder: {path}. '
                      f'Nothing was changed.', 'path')


def safe_rel(root, rel):
    """Validate a relative game path and return its absolute path under root (no folders created)."""
    norm = suite_common.norm_rel(rel)
    if suite_common.is_protected(norm):
        raise _path_error(norm)
    root_abs = os.path.abspath(root)
    segs = norm.split('\\')
    cur = root_abs
    for i, seg in enumerate(segs):
        cur = os.path.join(cur, seg)
        last = (i == len(segs) - 1)
        if os.path.lexists(cur):
            try:
                st = os.lstat(cur)
            except OSError as exc:
                raise _path_error(norm) from exc
            if os.path.islink(cur) or _is_reparse(st):
                raise _path_error(norm)
            if last:
                if not stat.S_ISREG(st.st_mode) or not plain_file_in_root(root_abs, cur):
                    raise _path_error(norm)
            else:
                if not stat.S_ISDIR(st.st_mode):
                    raise _path_error(norm)
        else:
            if not last:
                raise _path_error(norm)
            parent = os.path.dirname(cur)
            if not _plain_dir_in_root(root_abs, parent):
                raise _path_error(norm)
    return cur


# --- root and facts ---------------------------------------------------------------------------------------------------
def _shape(root):
    return bool(root) and os.path.isfile(os.path.join(root, 'game', 'eboot.bin')) \
        and os.path.isdir(os.path.join(root, 'game', 'Data'))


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
            seen.add(_normcase_path(setup_candidate))
    build_candidates = []
    for b in builds or ():
        folder = os.path.dirname(b.get('eboot') or '') if b.get('eboot') else b.get('root') or ''
        mapped = _map_root(folder) if folder else ''
        if not mapped:
            continue
        build_candidates.append((b.get('name') or b.get('label') or '', mapped))
        if _normcase_path(mapped) not in seen:
            candidates.append(mapped)
            seen.add(_normcase_path(mapped))
    root = ''
    for cand in candidates:
        if _shape(cand):
            root = cand
            break
    if not root:
        problem = MSG_BAD_SHAPE if candidates else MSG_NO_GAME
        return {'root': '', 'candidates': candidates, 'problem': problem, 'warnings': warnings}
    if setup_candidate and _normcase_path(root) == _normcase_path(setup_candidate):
        for name, mapped in build_candidates:
            if _shape(mapped) and _normcase_path(mapped) != _normcase_path(root):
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
    """Read-only facts of the game root (fast; no TOC/CAS open and no hashing)."""
    empty = {
        'root': root or '', 'game_dir': os.path.join(root, 'game') if root else '',
        'title': '', 'region': '', 'version': '', 'update': '', 'product_code': '', 'game_region': '',
        'has_update': False, 'patch_layer': False, 'update_present': False, 'shape_ok': False,
        'mods_installed': False, 'mods_state': '', 'mods_note': '',
        'read_only_reason': MSG_NO_GAME if not root else MSG_BAD_SHAPE,
        'writable': False, 'write_problem': MSG_NO_GAME if not root else MSG_BAD_SHAPE,
    }
    if not root:
        return empty
    root = os.path.abspath(str(root))
    if not _shape(root):
        return {**empty, 'root': root, 'game_dir': os.path.join(root, 'game')}
    if game_info is None:
        from . import builds as builds_mod
        game_info = builds_mod.game_info
    info = game_info(os.path.join(root, 'game', 'eboot.bin')) or {}
    mft = _read_package_mft(os.path.join(root, 'game', 'package.mft'))
    has_update = os.path.isdir(os.path.join(root, 'game-UPDATE')) or os.path.isdir(os.path.join(root, 'game-patch'))
    patch_layer = os.path.isdir(os.path.join(root, 'game', 'Patch')) or \
        os.path.isdir(os.path.join(root, 'game-UPDATE', 'Patch'))
    update = info.get('update', '') or ''
    update_present = bool(has_update and patch_layer and str(update).strip() == '01.60')
    mods_state = mods_installed_state(root)
    mods_installed = bool(mods_state)
    facts = {
        'root': root,
        'game_dir': os.path.join(root, 'game'),
        'title': info.get('title', '') or '',
        'region': info.get('region', '') or '',
        'version': info.get('version', '') or '',
        'update': update,
        'product_code': mft['ProductCode'],
        'game_region': mft['GameRegion'],
        'has_update': has_update,
        'patch_layer': patch_layer,
        'update_present': update_present,
        'mods_installed': mods_installed,
        'mods_state': mods_state,
        'mods_note': MSG_MODS_LAYERED if mods_installed else '',
        'shape_ok': True,
        'read_only_reason': '',
        'writable': False,
        'write_problem': '',
    }
    fast = write_gate_fast(root, facts)
    proc = game_problem(root)
    problem = fast['message'] or proc
    facts['read_only_reason'] = fast['message'] if not fast['ok'] else ''
    facts['write_problem'] = problem
    facts['writable'] = problem == ''
    return facts


# --- gates ------------------------------------------------------------------------------------------------------------
def _refuse(code, message):
    return {'ok': False, 'code': code, 'message': message}


def _ok():
    return {'ok': True, 'code': '', 'message': ''}


def mods_installed_state(root, backups_dir=None):
    """'installed', 'installing' or '' for the newest parent-Mods state matching this root."""
    if not root:
        return ''
    try:
        root = os.fspath(root)
    except TypeError:
        return ''
    if not isinstance(root, str) or not root.strip():
        return ''
    if backups_dir is None:
        from . import paths
        backups_dir = paths.app_path(paths.BACKUPS, 'mods')
    want = _normcase_path(root)
    try:
        names = os.listdir(backups_dir)
    except OSError:
        return ''
    folders = []
    for name in names:
        folder = os.path.join(backups_dir, name)
        try:
            if not os.path.isdir(folder):
                continue
            st = os.stat(folder)
            folders.append((getattr(st, 'st_mtime_ns', 0), name, folder))
        except OSError:
            continue
    folders.sort(key=lambda item: (item[0], item[1]), reverse=True)
    parsed = 0
    for _mtime, _name, folder in folders:
        if parsed >= _MODS_STATE_SCAN:
            break
        state_path = os.path.join(folder, 'state.json')
        try:
            if not os.path.isfile(state_path):
                continue
            if os.path.getsize(state_path) > _MODS_STATE_MAX:
                continue
        except OSError:
            continue
        parsed += 1
        try:
            with open(state_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError, UnicodeDecodeError, RecursionError):
            continue
        if not isinstance(data, dict):
            continue
        state_root = data.get('root')
        status = data.get('status')
        if not isinstance(state_root, str) or not state_root.strip():
            continue
        if status not in ('installed', 'installing'):
            continue
        if _normcase_path(state_root) != want:
            continue
        return status
    return ''


def mods_installed_problem(root, backups_dir=None):
    """'' or the M6 message when the parent Mods tab has an installed/installing state for this root."""
    return MSG_MODS_INSTALLED if mods_installed_state(root, backups_dir) else ''


def write_gate_fast(root, facts):
    """Rows 1-11 (incl. 6a) of the Suite write gate (stat/small reads only).

    An installed parent-Mods package does not refuse Suite writes: Suite changes are layered on top of the
    installed mod and the mods state is exposed in game_facts for the UI. The US 1.60 update helper is layered too.
    """
    if not root:
        return _refuse('no_root', MSG_NO_GAME)
    facts = facts or {}
    if not facts.get('shape_ok', False) and not _shape(root):
        return _refuse('shape', MSG_BAD_SHAPE)
    title = str(facts.get('title', '') or '').upper()
    region = str(facts.get('region', '') or '').upper()
    product = str(facts.get('product_code', '') or '').upper()
    version = str(facts.get('version', '') or '').strip()
    update = str(facts.get('update', '') or '').strip()
    if title == 'CUSA37934' or region == 'EU' or product == 'CUSA37934':
        return _refuse('eu', MSG_EU)
    if title != 'CUSA37933':
        return _refuse('unknown-version', MSG_UNKNOWN_VERSION)
    if not version:
        return _refuse('unknown-version', MSG_UNKNOWN_VERSION)
    if version != '01.00':
        return _refuse('wrong-base', f'Your game is the US {version} build; changing game files needs the US 01.00 '
                                    f'base with the US 1.60 update. Nothing was changed.')
    has_update = facts.get('has_update')
    patch_layer = facts.get('patch_layer')
    if has_update is None:
        has_update = os.path.isdir(os.path.join(root, 'game-UPDATE')) or \
            os.path.isdir(os.path.join(root, 'game-patch'))
    if patch_layer is None:
        patch_layer = os.path.isdir(os.path.join(root, 'game', 'Patch')) or \
            os.path.isdir(os.path.join(root, 'game-UPDATE', 'Patch'))
    if not has_update:
        if patch_layer:
            return _refuse('base-patch-only', MSG_BASE_PATCH_ONLY)
        return _refuse('base-only', MSG_BASE_ONLY)
    if not patch_layer:
        return _refuse('no-patch', MSG_NO_PATCH)
    if update and update != '01.60':
        return _refuse('wrong-update', f'Your game has the US 01.00 base with update {update}; changing game files '
                                      f'needs the US 1.60 update. Nothing was changed.')
    if os.path.isdir(str(root) + '-mods'):
        return _refuse('mods_dir', f'{root}-mods exists; shadPS4 would load it over the game. Remove it first.')
    if os.path.isfile(os.path.join(root, 'user', 'cims_mod_backup', 'state.json')):
        return _refuse('centre_ice_backup', MSG_CENTRE_ICE_BACKUP)
    return _ok()


def _layer_dirs(root):
    out = []
    for rel in ('game', 'game\\Data', 'game\\Patch', 'game-UPDATE', 'game-UPDATE\\Patch'):
        out.append((rel, os.path.join(root, *rel.split('\\'))))
    return out


def update_write_gate_fast(root, facts):
    """Write gate for the US 1.60 update helper: US 01.00 base allowed with or without game-UPDATE,
    refuses EU/unknown/wrong base, <root>-mods and Centre Ice's backup. An installed parent-Mods package does
    not block it: Suite changes are layered on top of the installed mod, like every other Suite write."""
    if not root:
        return _refuse('no_root', MSG_NO_GAME)
    facts = facts or {}
    if not facts.get('shape_ok', False) and not _shape(root):
        return _refuse('shape', MSG_BAD_SHAPE)
    title = str(facts.get('title', '') or '').upper()
    region = str(facts.get('region', '') or '').upper()
    product = str(facts.get('product_code', '') or '').upper()
    version = str(facts.get('version', '') or '').strip()
    update = str(facts.get('update', '') or '').strip()
    if title == 'CUSA37934' or region == 'EU' or product == 'CUSA37934':
        return _refuse('eu', MSG_EU)
    if title != 'CUSA37933':
        return _refuse('unknown-version', MSG_UNKNOWN_VERSION)
    if not version:
        return _refuse('unknown-version', MSG_UNKNOWN_VERSION)
    if version != '01.00':
        return _refuse('wrong-base', f'Your game is the US {version} build; installing the US 1.60 update needs '
                                    f'the US 01.00 base. Nothing was changed.')
    if update and update != '01.60':
        return _refuse('wrong-update', f'Your game has the US 01.00 base with update {update}; Overtime installs '
                                      f'the US 1.60 update. Nothing was changed.')
    if os.path.isdir(str(root) + '-mods'):
        return _refuse('mods_dir', f'{root}-mods exists; shadPS4 would load it over the game. Remove it first.')
    if os.path.isfile(os.path.join(root, 'user', 'cims_mod_backup', 'state.json')):
        return _refuse('centre_ice_backup', MSG_CENTRE_ICE_BACKUP)
    return _ok()


def write_gate(root, facts):
    """Full Suite write gate: fast rows plus rows 12-13 (TOC/CAS present, read-write, plain)."""
    fast = write_gate_fast(root, facts)
    if not fast['ok']:
        return fast
    for rel, path in _layer_dirs(root):
        if os.path.lexists(path):
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if os.path.islink(path) or _is_reparse(st):
                return _refuse('link', f'Link found ({path})')
    tocs = suite_gen4b.list_tocs(root)
    cas_files = suite_gen4b.list_cas(root)
    if not tocs or not cas_files:
        return _refuse('no_toc_cas', MSG_NO_TOC_CAS)
    for _rel, path in list(tocs) + list(cas_files):
        try:
            st = os.lstat(path)
        except OSError:
            return _refuse('no_toc_cas', MSG_NO_TOC_CAS)
        if os.path.islink(path) or _is_reparse(st):
            return _refuse('link', f'Link found ({path})')
    for _rel, path in list(tocs) + list(cas_files):
        if not os.access(path, os.W_OK):
            return _refuse('read_only', f'Read-only file: {path}')
    for _rel, path in tocs:
        try:
            with open(path, 'r+b'):
                pass
        except OSError:
            return _refuse('toc_open', f'The TOC file could not be opened for writing: {path}')
    for _rel, path in cas_files:
        try:
            with open(path, 'r+b'):
                pass
        except OSError:
            return _refuse('cas_open', f'The CAS file could not be opened for writing: {path}')
    return _ok()


def game_problem(root, build_roots=None, processes=None, program_path=None):
    """Rows 14: game/emulator/launcher running. Returns '' or the exact plain refusal; never kills."""
    if processes is None:
        from . import procs
        processes = procs.processes
    try:
        running = processes()
    except OSError:
        return MSG_PROCESSES
    if any(str(name).lower() in _NAME_GAME for _pid, name in running):
        return MSG_GAME_RUNNING
    if any(str(name).lower() == 'shadps4.exe' for _pid, name in running):
        return MSG_SHADPS4
    launchers = []
    seen = set()
    for base in [root] + list(build_roots or ()):
        if not base:
            continue
        lp = os.path.join(base, 'launcher.exe')
        key = _normcase_path(lp)
        if key not in seen:
            seen.add(key)
            launchers.append(lp)
    for pid, name in running:
        if str(name).lower() != 'launcher.exe':
            continue
        ppath = program_path
        if ppath is None:
            from . import patch_ctl
            ppath = patch_ctl.program_path
        try:
            path = ppath(pid) or ''
        except Exception:  # noqa: BLE001 - Windows did not say whose launcher it is
            path = ''
        if not path:
            return MSG_LAUNCHER_UNKNOWN
        same = False
        for lp in launchers:
            try:
                if _normcase_path(path) == _normcase_path(lp):
                    same = True
                    break
            except (OSError, ValueError):
                pass
            try:
                if os.path.isfile(lp) and os.path.samefile(path, lp):
                    same = True
                    break
            except OSError:
                pass
        if same:
            return MSG_LAUNCHER
    return ''


# --- disk -------------------------------------------------------------------------------------------------------------
def _existing_ancestor(path):
    p = os.path.abspath(str(path))
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def _same_volume(a, b):
    ea, eb = _existing_ancestor(a), _existing_ancestor(b)
    try:
        if os.path.exists(ea) and os.path.exists(eb) and os.path.samefile(ea, eb):
            return True
    except OSError:
        pass
    if os.name == 'nt':
        return os.path.splitdrive(ea)[0].lower() == os.path.splitdrive(eb)[0].lower()
    return os.path.realpath(ea) == os.path.realpath(eb)


def _free_space(path, disk_usage=None):
    fn = disk_usage if disk_usage is not None else shutil.disk_usage
    target = _existing_ancestor(path) or os.path.abspath(str(path))
    try:
        usage = fn(target)
    except OSError:
        return 0
    if hasattr(usage, 'free'):
        return int(usage.free)
    try:
        return int(usage[2])
    except (TypeError, IndexError, ValueError):
        return 0


def disk_plan(root, growth_bytes, toc_bytes, backups_dir, disk_usage=None):
    growth_bytes = int(growth_bytes)
    toc_bytes = int(toc_bytes)
    need_game = growth_bytes + suite_common.MARGIN_GAME
    need_backup = toc_bytes + suite_common.MARGIN_BACKUP
    same = _same_volume(root, backups_dir)
    free_game = _free_space(root, disk_usage)
    free_backup = _free_space(backups_dir, disk_usage)
    need_total = need_game + need_backup
    if same:
        ok = free_game >= need_total
        free = free_game
        message = '' if ok else (
            f'Not enough disk space: Overtime needs {suite_common.fmt_gb(need_total)} ({need_total} bytes) on that '
            f'drive; {suite_common.fmt_gb(free)} ({free} bytes) free.')
    else:
        ok = free_game >= need_game and free_backup >= need_backup
        free = free_game if free_game < need_game else free_backup
        message = '' if ok else (
            f'Not enough disk space: Overtime needs {suite_common.fmt_gb(need_game)} ({need_game} bytes) on the game '
            f'drive and {suite_common.fmt_gb(need_backup)} ({need_backup} bytes) on the backup drive; '
            f'{suite_common.fmt_gb(free)} ({free} bytes) free.')
    return {'need_game': need_game, 'need_backup': need_backup, 'same_volume': same, 'need_total': need_total,
            'free_game': free_game, 'free_backup': free_backup, 'ok': ok, 'message': message}


# --- filesystem helpers ------------------------------------------------------------------------------------------------
def _sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, 'rb') as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def _sha256_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def _read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def _write_json_atomic(path, obj):
    data = json.dumps(obj, separators=(',', ':')).encode('utf-8')
    suite_common.write_atomic(path, data)


def _remove_quiet(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _retire_folder(folder, reason, outcome=None):
    payload = {'when': time.time(), 'reason': reason}
    if outcome:
        payload['outcome'] = outcome
    try:
        if os.path.isdir(folder):
            _write_json_atomic(os.path.join(folder, RESTORED_MARK), payload)
            _remove_quiet(os.path.join(folder, PENDING_MARK))
    except OSError:
        pass


def _backup_folder_name(when):
    return datetime.datetime.fromtimestamp(float(when), datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')


def snapshot(root, backups_dir, kind, note, mod=None, now=None):
    """Create a snapshot folder (tocs + snapshot.json + pending.txt journal)."""
    root_abs = os.path.abspath(str(root))
    when = time.time() if now is None else float(now)
    os.makedirs(backups_dir, exist_ok=True)
    stamp = _backup_folder_name(when)
    name = stamp
    suffix = 2
    while True:
        folder = os.path.join(backups_dir, name)
        if not os.path.exists(folder):
            break
        name = f'{stamp}-{suffix}'
        suffix += 1
    os.makedirs(folder)
    tocs = []
    for i, (rel, path) in enumerate(suite_gen4b.list_tocs(root_abs)):
        data = _read_bytes(path)
        copy_rel = f'toc/{i}.toc'
        copy_abs = os.path.join(folder, 'toc', f'{i}.toc')
        os.makedirs(os.path.dirname(copy_abs), exist_ok=True)
        suite_common.write_atomic(copy_abs, data)
        tocs.append({'rel': rel, 'sha256': _sha256_bytes(data), 'size': len(data), 'copy': copy_rel})
    cas_list = []
    for rel, path in suite_gen4b.list_cas(root_abs):
        try:
            length = os.path.getsize(path)
        except OSError:
            length = 0
        cas_list.append({'rel': rel, 'length': int(length)})
    snap = {
        'schema': 1,
        'root': root_abs,
        'when': when,
        'kind': str(kind or ''),
        'note': str(note or ''),
        'mod': mod,
        'tocs': tocs,
        'cas': cas_list,
    }
    _write_json_atomic(os.path.join(folder, 'snapshot.json'), snap)
    journal = {'schema': 1, 'when': when, 'appends': {}, 'toc_written': []}
    _write_json_atomic(os.path.join(folder, PENDING_MARK), journal)
    out = dict(snap)
    out['dir'] = folder
    return out


def append_cas(path, data):
    """Append bytes to a CAS file, flush+fsync; returns (before, after)."""
    data = bytes(data)
    with open(path, 'r+b') as f:
        f.seek(0, os.SEEK_END)
        before = f.tell()
        after = before + len(data)
        if after > suite_common.CAS_LIMIT:
            raise SuiteError(f'{path} would grow past 4 GB. Nothing was changed.', 'cas_cap')
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return before, after


# --- snapshots: containment and validation ----------------------------------------------------------------------------
def _damaged(what):
    return SuiteError(f"Overtime's backup for this change is missing or damaged ({what}). Nothing was changed.",
                      'backup_damaged')


def _validate_folder_contained(backups_dir, folder):
    """Validate folder is a direct plain child of backups_dir; returns abs folder."""
    try:
        abs_backups = os.path.abspath(str(backups_dir))
        abs_folder = os.path.abspath(str(folder))
    except (TypeError, ValueError) as exc:
        raise _damaged('the backup folder path is not valid') from exc
    if _normcase_path(os.path.dirname(abs_folder)) != _normcase_path(abs_backups):
        raise _damaged('the backup folder is outside the backup folder')
    if os.path.basename(abs_folder) != os.path.basename(os.path.normpath(str(folder))):
        raise _damaged('the backup folder path is not valid')
    if not os.path.isdir(abs_folder) or os.path.islink(abs_folder):
        raise _damaged('the backup folder is missing')
    try:
        st = os.lstat(abs_folder)
    except OSError as exc:
        raise _damaged('the backup folder is missing') from exc
    if _is_reparse(st) or not stat.S_ISDIR(st.st_mode):
        raise _damaged('the backup folder is not a plain folder')
    return abs_folder


def _validate_snapshot_dict(snap, folder):
    if not isinstance(snap, dict) or snap.get('schema') != 1:
        raise _damaged('snapshot.json could not be read')
    if not isinstance(snap.get('tocs'), list) or not isinstance(snap.get('cas'), list):
        raise _damaged('snapshot.json is not valid')
    seen = set()
    for toc in snap['tocs']:
        if not isinstance(toc, dict):
            raise _damaged('snapshot.json is not valid')
        rel = toc.get('rel')
        copy_rel = toc.get('copy')
        if not isinstance(rel, str) or not isinstance(copy_rel, str):
            raise _damaged('snapshot.json is not valid')
        try:
            suite_common.norm_rel(rel)
            norm_copy = suite_common.norm_rel(copy_rel)
        except SuiteError as exc:
            raise _damaged('a snapshot path is not safe') from exc
        if not re.fullmatch(r'toc\\\d+\.toc', norm_copy, flags=re.IGNORECASE):
            raise _damaged('a snapshot copy path is not safe')
        if norm_copy in seen:
            raise _damaged('snapshot.json is not valid')
        seen.add(norm_copy)
        copy_abs = os.path.join(folder, *norm_copy.split('\\'))
        if not plain_file_in_root(folder, copy_abs):
            raise _damaged(f'the TOC copy {norm_copy} is missing')
        if not isinstance(toc.get('sha256'), str) or len(toc['sha256']) != 64:
            raise _damaged('snapshot.json is not valid')
    for cas in snap['cas']:
        if not isinstance(cas, dict) or not isinstance(cas.get('rel'), str) \
                or not isinstance(cas.get('length'), int):
            raise _damaged('snapshot.json is not valid')
        suite_common.norm_rel(cas['rel'])
    return snap


def _load_snapshot(backups_dir, folder):
    """Read and validate a snapshot folder (containment + snapshot.json + copy paths, no hashing of copies)."""
    abs_folder = _validate_folder_contained(backups_dir, folder)
    snap_path = os.path.join(abs_folder, 'snapshot.json')
    if not plain_file_in_root(abs_folder, snap_path):
        raise _damaged('snapshot.json is missing')
    try:
        with open(snap_path, 'r', encoding='utf-8') as f:
            snap = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise _damaged('snapshot.json could not be read') from exc
    _validate_snapshot_dict(snap, abs_folder)
    out = dict(snap)
    out['dir'] = abs_folder
    return out


def _validate_snapshot_copies(snap):
    folder = snap['dir']
    for toc in snap.get('tocs', []):
        copy_rel = suite_common.norm_rel(toc['copy'])
        copy_abs = os.path.join(folder, *copy_rel.split('\\'))
        if not plain_file_in_root(folder, copy_abs):
            raise _damaged(f'the TOC copy {copy_rel} is missing')
        digest = _sha256_file(copy_abs)
        if digest != toc['sha256']:
            raise _damaged(f'the TOC copy {copy_rel} is damaged')
    return True


def _read_journal(folder):
    """Return (journal, problem) for pending.txt; journal None when absent."""
    path = os.path.join(folder, PENDING_MARK)
    if not os.path.isfile(path):
        return None, ''
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return None, 'the pending journal could not be read'
    if not isinstance(data, dict) or data.get('schema') != 1:
        return None, 'the pending journal is not valid'
    appends = data.get('appends')
    written = data.get('toc_written')
    if not isinstance(appends, dict) or not isinstance(written, list):
        return None, 'the pending journal is not valid'
    for rel, rec in appends.items():
        if not isinstance(rel, str) or not isinstance(rec, dict):
            return None, 'the pending journal is not valid'
        if not isinstance(rec.get('before'), int) or not isinstance(rec.get('after'), int):
            return None, 'the pending journal is not valid'
    if not all(isinstance(rel, str) for rel in written):
        return None, 'the pending journal is not valid'
    return data, ''


def _write_journal(folder, journal):
    _write_json_atomic(os.path.join(folder, PENDING_MARK), journal)


# --- rollback ---------------------------------------------------------------------------------------------------------
def rollback(root, snap, journal, *, oodle=None):
    """Restore only the journaled TOC rels and truncate only journaled CAS appends at the recorded after length."""
    root_abs = os.path.abspath(str(root))
    folder = snap.get('dir')
    toc_by_rel = {t['rel']: t for t in snap.get('tocs', [])}
    journal = journal or {}
    written = list(journal.get('toc_written') or [])
    appends = dict(journal.get('appends') or {})
    try:
        for rel in written:
            entry = toc_by_rel.get(rel)
            if entry is None:
                raise _damaged('the snapshot is missing a TOC copy')
            copy_abs = os.path.join(folder, *suite_common.norm_rel(entry['copy']).split('\\'))
            if not plain_file_in_root(folder, copy_abs):
                raise _damaged(f'the TOC copy {entry["copy"]} is missing')
            data = _read_bytes(copy_abs)
            if _sha256_bytes(data) != entry['sha256']:
                raise _damaged(f'the TOC copy {entry["copy"]} is damaged')
            target = safe_rel(root_abs, rel)
            suite_common.write_atomic(target, data)
            if _sha256_file(target) != entry['sha256']:
                raise _damaged('the restored TOC did not match the backup')
        for rel, rec in appends.items():
            path = safe_rel(root_abs, rel)
            try:
                cur_len = os.path.getsize(path)
            except OSError:
                continue
            if int(rec['before']) < cur_len <= int(rec['after']):       # it may have stopped half way
                with open(path, 'r+b') as f:
                    f.truncate(int(rec['before']))
                    f.flush()
                    os.fsync(f.fileno())
            else:
                # Another writer appended in the meantime: leave the CAS untouched (orphan bytes harmless).
                continue
        _write_json_atomic(os.path.join(folder, RESTORED_MARK), {'when': time.time(), 'reason': 'rollback'})
        _remove_quiet(os.path.join(folder, PENDING_MARK))
    except SuiteError:
        raise
    except OSError as exc:
        raise SuiteError('Overtime could not put the stock files back. The backup is kept at backups\\suite\\'
                         f'{os.path.basename(folder)}; use Undo or Restore stock to try again.', 'rollback') from exc


# --- undo stack -------------------------------------------------------------------------------------------------------
def _undo_path(root, backups_dir):
    key = hashlib.sha1(os.path.normcase(os.path.abspath(str(root))).encode('utf-8')).hexdigest()[:12]
    return os.path.join(backups_dir, f'undo-{key}.json')


def _valid_undo_entry(entry):
    if not isinstance(entry, dict):
        return False
    if not isinstance(entry.get('dir'), str) or not entry['dir']:
        return False
    when = entry.get('when')
    if isinstance(when, bool) or not isinstance(when, (int, float)):
        return False
    if not isinstance(entry.get('kind'), str) or not isinstance(entry.get('note'), str):
        return False
    toc_after = entry.get('toc_after')
    toc_written = entry.get('toc_written')
    cas_after = entry.get('cas_after')
    if not isinstance(toc_after, list) or not isinstance(toc_written, list) or not isinstance(cas_after, list):
        return False
    for item in toc_after:
        if not isinstance(item, dict) or not isinstance(item.get('rel'), str) \
                or not isinstance(item.get('sha256'), str) or len(item['sha256']) != 64:
            return False
    for rel in toc_written:
        if not isinstance(rel, str):
            return False
    for item in cas_after:
        if not isinstance(item, dict) or not isinstance(item.get('rel'), str) \
                or not isinstance(item.get('length'), int) or isinstance(item.get('length'), bool):
            return False
    return True


def read_undo(root, backups_dir):
    """Read the root's undo stack; corrupt/unparseable JSON sets a non-empty problem."""
    path = _undo_path(root, backups_dir)
    if not os.path.isfile(path):
        return {'entries': [], 'problem': ''}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return {'entries': [], 'problem': 'the undo list could not be read'}
    if not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('entries'), list):
        return {'entries': [], 'problem': 'the undo list could not be read'}
    entries = data['entries']
    for entry in entries:
        if not _valid_undo_entry(entry):
            return {'entries': [], 'problem': 'the undo list is not valid'}
    return {'entries': entries, 'problem': ''}


def _save_undo_entries(root, backups_dir, entries):
    os.makedirs(backups_dir, exist_ok=True)
    data = {'schema': 1, 'root': os.path.abspath(str(root)), 'entries': list(entries)}
    _write_json_atomic(_undo_path(root, backups_dir), data)


def write_undo(root, backups_dir, entry):
    """Append one undo entry atomically (refuses when the existing list is damaged)."""
    if not _valid_undo_entry(entry):
        raise SuiteError('That undo entry is not valid.', 'undo')
    current = read_undo(root, backups_dir)
    if current['problem']:
        raise _damaged(current['problem'])
    entries = list(current['entries'])
    entries.append(entry)
    _save_undo_entries(root, backups_dir, entries)


# --- backups scan -----------------------------------------------------------------------------------------------------
def find_backups(root, backups_dir):
    """Read-only scan of backups_dir; always includes undo-referenced and pending folders, newest 256 others."""
    undo = read_undo(root, backups_dir)
    entries_list = undo['entries'] if not undo['problem'] else []
    referenced = {}
    for entry in entries_list:
        if isinstance(entry.get('dir'), str):
            referenced[_normcase_path(entry['dir'])] = entry
    try:
        names = os.listdir(backups_dir)
    except OSError:
        names = []
    folders = []
    for name in names:
        folder = os.path.join(backups_dir, name)
        try:
            if os.path.isdir(folder):
                folders.append((name, folder))
        except OSError:
            continue
    def when_hint(folder):
        try:
            with open(os.path.join(folder, 'snapshot.json'), 'r', encoding='utf-8') as f:
                data = json.load(f)
            when = data.get('when') if isinstance(data, dict) else None
            if isinstance(when, (int, float)) and not isinstance(when, bool):
                return float(when)
        except (OSError, ValueError, UnicodeDecodeError, RecursionError):
            pass
        try:
            return float(os.path.getmtime(folder))
        except OSError:
            return 0.0

    always = []
    other = []
    for name, folder in folders:
        nc = _normcase_path(folder)
        has_pending = os.path.isfile(os.path.join(folder, PENDING_MARK)) and \
            not os.path.isfile(os.path.join(folder, RESTORED_MARK))
        if nc in referenced or has_pending:
            always.append((name, folder))
        elif os.path.isfile(os.path.join(folder, 'snapshot.json')):
            other.append((name, folder, when_hint(folder)))
    other.sort(key=lambda item: (item[2], item[0]), reverse=True)
    hidden = max(0, len(other) - 256)
    selected_other = other[:256]
    out = []
    seen = set()

    def build(folder, committed, name):
        nc = _normcase_path(folder)
        if nc in seen:
            return None
        seen.add(nc)
        dam = ''
        snap = None
        try:
            snap = _load_snapshot(backups_dir, folder)
        except SuiteError as exc:
            dam = str(exc)
        journal, journal_problem = _read_journal(folder)
        restored = os.path.isfile(os.path.join(folder, RESTORED_MARK))
        pending_present = os.path.isfile(os.path.join(folder, PENDING_MARK))
        orphan = pending_present and not restored and not committed
        if orphan and snap is not None and snap.get('root') \
                and _normcase_path(snap['root']) != _normcase_path(root):
            orphan = False                  # an unfinished change of another game folder: that folder's to repair
        if snap is not None:
            when = snap.get('when', 0.0)
        elif isinstance(journal, dict) and isinstance(journal.get('when'), (int, float)):
            when = journal['when']
        else:
            try:
                when = os.path.getmtime(folder)
            except OSError:
                when = 0.0
        entry = dict(snap or {})
        entry.update({
            'dir': folder if snap is not None else os.path.join(backups_dir, name),
            'when': when,
            'orphan': orphan,
            'committed': bool(committed),
            'retired': restored,
            'journal': journal,
            'journal_problem': journal_problem,
        })
        if dam:
            entry['damaged'] = dam
        return entry

    for name, folder in sorted(always):
        e = build(folder, _normcase_path(folder) in referenced, name)
        if e is not None:
            out.append(e)
    for name, folder, _when in selected_other:
        e = build(folder, _normcase_path(folder) in referenced, name)
        if e is not None:
            out.append(e)
    # Referenced folders missing from backups_dir get a damaged placeholder so undo refuses.
    present = {_normcase_path(f) for _n, f in folders}
    for nc, entry in referenced.items():
        if nc not in present:
            out.append({
                'dir': entry['dir'], 'when': entry.get('when', 0.0), 'orphan': False,
                'committed': True, 'retired': False, 'journal': None, 'journal_problem': '',
                'damaged': _damaged('the backup folder is missing').__str__(),
            })
    out.sort(key=lambda e: (float(e.get('when') or 0.0), os.path.basename(str(e.get('dir', '')))),
             reverse=True)
    problem = 'Older backups than the newest 256 are not listed.' if hidden else ''
    return {'entries': out, 'problem': problem}


# --- state matching ---------------------------------------------------------------------------------------------------
def current_state(root, snap):
    """{'toc_sha256': {rel: hex|None}, 'cas_len': {rel: int|None}} over the union of snapshot/entry rels."""
    root_abs = os.path.abspath(str(root))
    toc_rels = []
    cas_rels = []
    for key in ('tocs', 'toc_after'):
        for item in (snap.get(key) or []):
            rel = item.get('rel') if isinstance(item, dict) else None
            if isinstance(rel, str) and rel not in toc_rels:
                toc_rels.append(rel)
    for key in ('cas', 'cas_after'):
        for item in (snap.get(key) or []):
            rel = item.get('rel') if isinstance(item, dict) else None
            if isinstance(rel, str) and rel not in cas_rels:
                cas_rels.append(rel)
    toc_state = {}
    for rel in toc_rels:
        try:
            path = os.path.join(root_abs, *suite_common.norm_rel(rel).split('\\'))
        except SuiteError:
            toc_state[rel] = None
            continue
        toc_state[rel] = _sha256_file(path) if os.path.isfile(path) else None
    cas_state = {}
    for rel in cas_rels:
        try:
            path = os.path.join(root_abs, *suite_common.norm_rel(rel).split('\\'))
        except SuiteError:
            cas_state[rel] = None
            continue
        try:
            cas_state[rel] = int(os.path.getsize(path)) if os.path.isfile(path) else None
        except OSError:
            cas_state[rel] = None
    return {'toc_sha256': toc_state, 'cas_len': cas_state}


def matches_after(root, entry):
    """(ok, changed rels); compares every rel in toc_after (written + untouched) and every cas_after length."""
    state = current_state(root, entry)
    changed = []
    for item in entry.get('toc_after') or []:
        rel = item.get('rel')
        if state['toc_sha256'].get(rel) != item.get('sha256'):
            changed.append(rel)
    for item in entry.get('cas_after') or []:
        rel = item.get('rel')
        if state['cas_len'].get(rel) != item.get('length'):
            changed.append(rel)
    return (not changed), changed


def matches_before(root, snap):
    """True when every snapshot TOC hash and every snapshot CAS length still equals the snapshot."""
    state = current_state(root, snap)
    for toc in snap.get('tocs') or []:
        if state['toc_sha256'].get(toc.get('rel')) != toc.get('sha256'):
            return False
    for cas in snap.get('cas') or []:
        if state['cas_len'].get(cas.get('rel')) != cas.get('length'):
            return False
    return True


def expected_state(root, backups_dir):
    undo = read_undo(root, backups_dir)
    entries = undo['entries']
    backups = find_backups(root, backups_dir)
    orphans = [b for b in backups['entries'] if b.get('orphan')]
    newest_entry = entries[-1] if entries else None
    newest_orphan = orphans[0] if orphans else None
    match = 'none'
    if newest_entry is not None:
        ok, _changed = matches_after(root, newest_entry)
        if ok:
            match = 'after'
        else:
            try:
                snap = _load_snapshot(backups_dir, newest_entry['dir'])
                if matches_before(root, snap):
                    match = 'before'
            except SuiteError:
                pass
    elif newest_orphan is not None:
        try:
            snap = _load_snapshot(backups_dir, newest_orphan['dir'])
            if matches_before(root, snap):
                match = 'before'
        except SuiteError:
            pass
    return {'entry': newest_entry, 'orphan': newest_orphan, 'match': match}


# --- engine-level gating for undo/restore -----------------------------------------------------------------------------
def _check_engine_gate(root, facts_fn, build_roots, processes, program_path):
    fn = facts_fn if facts_fn is not None else game_facts
    facts = fn(root)
    gate = write_gate(root, facts)
    if not gate['ok']:
        raise SuiteError(gate['message'], gate.get('code', ''))
    problem = game_problem(root, build_roots, processes, program_path)
    if problem:
        raise SuiteError(problem, 'process')


def _current_cas_len(root, rel):
    path = os.path.join(os.path.abspath(str(root)), *suite_common.norm_rel(rel).split('\\'))
    try:
        return int(os.path.getsize(path)) if os.path.isfile(path) else 0
    except OSError:
        return 0


def _truncate_cas(root, rel, length):
    path = safe_rel(root, rel)
    with open(path, 'r+b') as f:
        f.truncate(int(length))
        f.flush()
        os.fsync(f.fileno())


def _restore_toc_copy(root, snap, toc_entry):
    folder = snap['dir']
    copy_rel = suite_common.norm_rel(toc_entry['copy'])
    copy_abs = os.path.join(folder, *copy_rel.split('\\'))
    if not plain_file_in_root(folder, copy_abs):
        raise _damaged(f'the TOC copy {copy_rel} is missing')
    data = _read_bytes(copy_abs)
    if _sha256_bytes(data) != toc_entry['sha256']:
        raise _damaged(f'the TOC copy {copy_rel} is damaged')
    target = safe_rel(root, toc_entry['rel'])
    suite_common.write_atomic(target, data)
    if _sha256_file(target) != toc_entry['sha256']:
        raise _damaged(f'the TOC {toc_entry["rel"]} did not restore as expected')


def _put_back(root, snap, rels, lengths, half_text=MSG_HALF_UNDONE):
    """These .toc files as the snapshot has them, then the .cas files cut to `lengths` {rel: bytes}. Returns how many .toc files
    were written. When a file cannot be written, the ones before it are put back as they were and nothing was changed; when
    even that fails, SuiteError 'half_undone': half_undone() knows that state and undo_last goes on from it."""
    held, was = [], {rel: _current_cas_len(root, rel) for rel in lengths}
    try:
        for toc_entry in snap.get('tocs', []):
            if toc_entry['rel'] in rels:
                target = safe_rel(root, toc_entry['rel'])
                now = _read_bytes(target) if os.path.exists(target) else None
                if now is None or _sha256_bytes(now) != toc_entry['sha256']:
                    held.append((target, now))
                    _restore_toc_copy(root, snap, toc_entry)
        for rel, length in lengths.items():
            if was[rel] > length:
                _truncate_cas(root, rel, length)
        for toc_entry in snap.get('tocs', []):
            if toc_entry['rel'] in rels and _sha256_file(safe_rel(root, toc_entry['rel'])) != toc_entry['sha256']:
                raise _damaged('the restored TOC did not match the backup')
    except (OSError, SuiteError) as err:
        why = str(getattr(err, 'strerror', None) or err).strip().rstrip('.')
        half = SuiteError(half_text.format(why=why), 'half_undone')
        if any(_current_cas_len(root, rel) != length for rel, length in was.items()):
            raise half from err                 # the .toc files as they were would point past the end of a .cas file
        try:
            for target, data in reversed(held):
                if data is None:
                    if os.path.exists(target):
                        os.remove(target)
                elif _read_bytes(target) != data:
                    suite_common.write_atomic(target, data)
        except OSError:
            raise half from err
        name = os.path.basename(str(getattr(err, 'filename2', None) or getattr(err, 'filename', None) or ''))
        raise SuiteError(f"The game files could not be put back{f' ({name})' if name else ''}: {why}. Nothing was changed.",
                         getattr(err, 'code', '') or 'write') from err
    return len(held)


def half_undone(root, backups_dir, entry):
    """True when an undo of `entry` stopped on its way: every .toc file and every .cas length is as it was either before or
    after that edit, and there are some of each. It is seen in the files alone, so it holds after a restart too."""
    try:
        snap = _load_snapshot(backups_dir, entry['dir'])
        now = current_state(root, {'tocs': snap.get('tocs'), 'cas': snap.get('cas'),
                                   'toc_after': entry.get('toc_after'), 'cas_after': entry.get('cas_after')})
        for have, key, before, after in (('toc_sha256', 'sha256', 'tocs', 'toc_after'), ('cas_len', 'length', 'cas', 'cas_after')):
            ends = [{i['rel']: i[key] for i in items or []} for items in (snap.get(before), entry.get(after))]
            if any(value is None or value not in (ends[0].get(rel), ends[1].get(rel)) for rel, value in now[have].items()):
                return False
        return not matches_after(root, entry)[0] and not matches_before(root, snap)
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return False


def half_stock(root, backups_dir, entries):
    """The same for Restore stock over several edits: each file is as it was before the oldest one or after the newest."""
    return len(entries) > 1 and half_undone(root, backups_dir, {**entries[-1], 'dir': entries[0]['dir']})


def _finish_undo(root, backups_dir, snap, entries, reason):
    """The files are back: the backup is marked and the undo list written."""
    try:
        _write_json_atomic(os.path.join(snap['dir'], RESTORED_MARK), {'when': time.time(), 'reason': reason})
        _remove_quiet(os.path.join(snap['dir'], PENDING_MARK))
        if entries is not None:
            _save_undo_entries(root, backups_dir, entries)
    except OSError as err:
        raise SuiteError(MSG_HALF_UNDONE.format(why=err.strerror or err), 'half_undone') from err


def _snapshot_from_entry(backups_dir, entry):
    if not isinstance(entry, dict) or not isinstance(entry.get('dir'), str):
        raise _damaged('the undo entry is not valid')
    snap = _load_snapshot(backups_dir, entry['dir'])
    _validate_snapshot_copies(snap)
    return snap


def retire_unfinished(root, backups_dir, proven):
    """Voids this folder's unfinished changes that wrote only to `proven` files (lower-case paths just found original).
    One that touched any other file keeps its record: it is the only way to repair that file."""
    for b in find_backups(root, backups_dir)['entries']:
        journal = b.get('journal')
        if not b.get('orphan') or b.get('damaged') or b.get('journal_problem') or not isinstance(journal, dict):
            continue
        wrote = [*(journal.get('toc_written') or []), *(journal.get('appends') or {})]
        if all(suite_common.norm_rel(rel).lower() in proven for rel in wrote):
            _write_json_atomic(os.path.join(b['dir'], RESTORED_MARK),
                               {'when': time.time(), 'reason': 'files-original', 'outcome': 'nothing-written'})
            _remove_quiet(os.path.join(b['dir'], PENDING_MARK))


def _package_since(root, backups_dir):
    """When the mod package that is in this game folder was installed, or 0.0. Read-only: the Mods tab keeps the backup of
    an installed package, with its state.json, in a folder beside ours until it is reverted."""
    folder, since = os.path.join(os.path.dirname(os.path.abspath(backups_dir)), 'mods'), 0.0
    try:
        names = [n for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n))]
    except OSError:
        return since
    for name in names:
        try:
            with open(os.path.join(folder, name, 'state.json'), encoding='utf-8') as f:
                state = json.load(f)
            if _normcase_path(state['root']) == _normcase_path(str(root)) and state['status'] in ('installing', 'installed'):
                since = max(since, float(state.get('started') or 0.0))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as err:                  # another program has it open: not a moment to guess
            raise SuiteError(f"Overtime's record of an installed mod package could not be read ({err.strerror or err}). Try "
                             'again. Nothing was changed.', 'process') from err
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return since


def undo_last(root, backups_dir, *, facts_fn=None, build_roots=None, processes=None,
              program_path=None, cache_dir=None, progress=None, cancelled=None, since=0.0):
    """Orphan-first undo with engine-level gate. Unfinished changes older than `since` are left alone."""
    _check_engine_gate(root, facts_fn, build_roots, processes, program_path)
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
    undo = read_undo(root, backups_dir)
    if undo['problem']:
        raise _damaged(undo['problem'])
    entries = list(undo['entries'])
    backups = find_backups(root, backups_dir)
    orphans = [b for b in backups['entries'] if b.get('orphan') and float(b.get('when') or 0.0) >= since]
    if orphans and entries and (matches_after(root, entries[-1])[0] or half_undone(root, backups_dir, entries[-1])):
        # The files are as the newest finished change left them, or its undo stopped half way. An unfinished one from before it is not on top of them
        # (fresh files were copied in since, or it lies underneath), and a record nobody can read has nothing to repair.
        orphans = [b for b in orphans if not b.get('damaged')
                   and (float(b.get('when') or 0.0) > float(entries[-1].get('when') or 0.0)
                        or matches_before(root, b))]         # it wrote nothing: only its record is cleared
    if orphans:
        orphan = max(orphans, key=lambda b: (float(b.get('when') or 0.0), os.path.basename(str(b.get('dir', '')))))
        if orphan.get('damaged'):
            raise _damaged('the snapshot could not be read')
        if orphan.get('journal_problem'):
            raise _damaged(orphan['journal_problem'])
        if float(orphan.get('when') or 0.0) < _package_since(root, backups_dir):
            raise SuiteError(MSG_UNDER_PACKAGE, 'undo_conflict')
        folder = orphan['dir']
        snap = _load_snapshot(backups_dir, folder)
        _validate_snapshot_copies(snap)
        journal, problem = _read_journal(folder)
        if problem or journal is None:
            raise _damaged(problem or 'the pending journal is missing')
        for toc_entry in snap.get('tocs', []):
            if _sha256_file(os.path.join(snap['dir'], *suite_common.norm_rel(toc_entry['copy']).split('\\'))) \
                    != toc_entry['sha256']:
                raise _damaged(f'the TOC copy {toc_entry["copy"]} is damaged')
        # CAS shorter refusal first.
        appends = {suite_common.norm_rel(rel).lower(): rec for rel, rec in (journal.get('appends') or {}).items()}
        for cas in snap.get('cas', []):
            cur, before = _current_cas_len(root, cas['rel']), int(cas['length'])
            if cur < before:
                raise SuiteError(MSG_SHORTER_CAS, 'cas_shorter')
            # longer than this change can have made it: something else, such as a mod package, is on top
            if cur > int((appends.get(suite_common.norm_rel(cas['rel']).lower()) or {}).get('after') or before):
                raise SuiteError(MSG_UNDO_COVERED, 'undo_conflict')
        if matches_before(root, snap):
            _write_json_atomic(os.path.join(folder, RESTORED_MARK),
                               {'when': time.time(), 'reason': 'undo', 'outcome': 'nothing-written'})
            _remove_quiet(os.path.join(folder, PENDING_MARK))
            return {'ok': True, 'outcome': 'nothing-written', 'dir': folder, 'message': MSG_ORPHAN_NOTHING}
        toc_by_rel = {t['rel']: t for t in snap.get('tocs', [])}
        written = set(journal.get('toc_written') or [])
        if written - set(toc_by_rel):
            raise _damaged('the snapshot is missing a TOC copy')
        _put_back(root, snap, written, {rel: int(rec.get('before')) for rel, rec in (journal.get('appends') or {}).items()
                                        if _current_cas_len(root, rel) <= int(rec.get('after'))})      # it may have stopped half way
        _finish_undo(root, backups_dir, snap, None, 'undo')
        return {'ok': True, 'outcome': 'restored', 'dir': folder, 'kind': snap.get('kind', ''), 'message': MSG_ORPHAN_RESTORED}
    if entries:
        entry = entries[-1]
        snap = _snapshot_from_entry(backups_dir, entry)
        for cas in snap.get('cas', []):
            cur = _current_cas_len(root, cas['rel'])
            if cur < int(cas['length']):
                raise SuiteError(MSG_SHORTER_CAS, 'cas_shorter')
        ok_after, _changed = matches_after(root, entry)
        before_ok = False
        if not ok_after:
            before_ok = matches_before(root, snap)
            # Files exactly as the edit left them need no look at the dates: the PC clock can have been set back.
            if not before_ok and float(entry.get('when') or 0.0) < _package_since(root, backups_dir):
                raise SuiteError(MSG_UNDER_PACKAGE, 'undo_conflict')
            if not before_ok and not half_undone(root, backups_dir, entry):
                if half_stock(root, backups_dir, entries):
                    raise SuiteError(MSG_HALF_STOCK.format(why=''), 'undo_conflict')
                raise SuiteError(MSG_UNDO_CONFLICT, 'undo_conflict')
        rels = {t['rel'] for t in snap.get('tocs', [])}
        if set(entry.get('toc_written') or []) - rels:
            raise _damaged('the snapshot is missing a TOC copy')
        _put_back(root, snap, rels, {cas['rel']: int(cas['length']) for cas in snap.get('cas', [])})
        entries.pop()
        _finish_undo(root, backups_dir, snap, entries, 'undo')
        return {'ok': True, 'outcome': 'undone', 'dir': snap['dir'], 'kind': entry['kind'],
                'message': f'Put the game back to how it was before: {entry.get("note", "")}.'}
    raise SuiteError(MSG_NOTHING_UNDO, 'nothing_to_undo')


def _restore_conflict(changed):
    what = ', '.join(str(x) for x in changed)
    message = (f'The game files changed after Overtime last wrote them ({what}), so Overtime will not put the stock '
               f'files back over them. Revert the other change first, or confirm to restore the stock files anyway.')
    return RestoreConflict(message, changed)


def restore_stock(root, backups_dir, *, override=False, facts_fn=None, build_roots=None,
                  processes=None, program_path=None, cache_dir=None, progress=None, cancelled=None):
    """Restore the oldest active snapshot after exact-state guard (override=True to force)."""
    _check_engine_gate(root, facts_fn, build_roots, processes, program_path)
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
    undo = read_undo(root, backups_dir)
    if undo['problem']:
        raise _damaged(undo['problem'])
    entries = list(undo['entries'])
    backups = find_backups(root, backups_dir)
    orphans = [b for b in backups['entries'] if b.get('orphan')]
    if not entries and not orphans:
        raise SuiteError(MSG_NOTHING_UNDO, 'nothing_to_undo')

    # Validate every referenced snapshot before any write.
    entry_snaps = []
    for entry in entries:
        snap = _snapshot_from_entry(backups_dir, entry)
        entry_snaps.append((entry, snap))
    orphan_snaps = []
    for orphan in orphans:
        if orphan.get('damaged'):
            raise _damaged('the snapshot could not be read')
        if orphan.get('journal_problem'):
            raise _damaged(orphan['journal_problem'])
        snap = _load_snapshot(backups_dir, orphan['dir'])
        _validate_snapshot_copies(snap)
        journal, problem = _read_journal(snap['dir'])
        if problem or journal is None:
            raise _damaged(problem or 'the pending journal is missing')
        orphan_snaps.append((orphan, snap, journal))

    # Oldest active snapshot among entries and orphans.
    candidates = []
    for entry, snap in entry_snaps:
        candidates.append((float(snap.get('when', 0.0)), os.path.basename(snap['dir']), snap))
    for orphan, snap, journal in orphan_snaps:
        candidates.append((float(snap.get('when', 0.0)), os.path.basename(snap['dir']), snap))
    candidates.sort(key=lambda c: (c[0], c[1]))
    oldest = candidates[0][2]
    if candidates[0][0] < _package_since(root, backups_dir):        # not even with `override`: Revert could not follow
        raise SuiteError(MSG_UNDER_PACKAGE, 'undo_conflict')
    oldest_dir = _normcase_path(oldest['dir'])

    # Find the journal for the oldest snapshot if it is an orphan.
    oldest_journal = None
    for orphan, snap, journal in orphan_snaps:
        if _normcase_path(snap['dir']) == oldest_dir:
            oldest_journal = journal
            break

    for cas in oldest.get('cas', []):
        cur = _current_cas_len(root, cas['rel'])
        if cur < int(cas['length']):
            raise SuiteError(MSG_SHORTER_CAS, 'cas_shorter')

    changed_list = []
    already_back = matches_before(root, oldest)
    if entries:
        newest_entry = entries[-1]
        newest_snap = entry_snaps[-1][1]
        ok, changed = matches_after(root, newest_entry)
        if not ok:
            changed_list = changed
            if not override and not (already_back or matches_before(root, newest_snap)
                                     or half_undone(root, backups_dir, newest_entry)
                                     or half_stock(root, backups_dir, entries)):
                raise _restore_conflict(changed_list)
    else:
        # Orphan-only C-M1 exact length guard.
        journal = oldest_journal or {}
        written = set(journal.get('toc_written') or [])
        appends = journal.get('appends') or {}
        for toc_entry in oldest.get('tocs', []):
            rel = toc_entry['rel']
            if rel in written:
                continue
            path = os.path.join(os.path.abspath(str(root)), *suite_common.norm_rel(rel).split('\\'))
            if _sha256_file(path) != toc_entry['sha256']:
                changed_list.append(rel)
        for cas in oldest.get('cas', []):
            rel = cas['rel']
            cur = _current_cas_len(root, rel)
            snap_len = int(cas['length'])
            if cur < snap_len:
                raise SuiteError(MSG_SHORTER_CAS, 'cas_shorter')
            if cur == snap_len:
                continue
            rec = appends.get(rel) if isinstance(appends, dict) else None
            if isinstance(rec, dict) and cur == int(rec.get('after', -1)):
                continue
            changed_list.append(rel)
        if changed_list and not override:
            raise _restore_conflict(changed_list)

    # Restore the oldest snapshot.
    appends, lengths = (oldest_journal or {}).get('appends') or {}, {}
    for cas in oldest.get('cas', []):
        rel, snap_len = cas['rel'], int(cas['length'])
        rec = appends.get(rel) if isinstance(appends, dict) else None
        made = isinstance(rec, dict) and _current_cas_len(root, rel) == int(rec.get('after', -1))
        lengths[rel] = int(rec.get('before', snap_len)) if made else snap_len
    written_count = _put_back(root, oldest, {t['rel'] for t in oldest.get('tocs', [])}, lengths, MSG_HALF_STOCK.replace('{why}', ' ({why})'))

    # Retire the restored folder and every other folder of cleared entries/orphans.
    retired_dirs = set()
    for _entry, snap in entry_snaps:
        retired_dirs.add(snap['dir'])
    for _orphan, snap, _journal in orphan_snaps:
        retired_dirs.add(snap['dir'])
    retired_dirs.add(oldest['dir'])
    for folder in retired_dirs:
        try:
            _write_json_atomic(os.path.join(folder, RESTORED_MARK), {'when': time.time(), 'reason': 'restore'})
            _remove_quiet(os.path.join(folder, PENDING_MARK))
        except OSError:
            pass
    try:
        _save_undo_entries(root, backups_dir, [])
    except OSError as err:
        raise SuiteError(MSG_HALF_STOCK.format(why=f' ({err.strerror or err})'), 'half_undone') from err
    return {'ok': True, 'tocs_restored': written_count, 'changed': changed_list,
            'message': f'Put the stock game files back ({written_count} TOC file(s) restored).'}


# --- write transaction ------------------------------------------------------------------------------------------------
def _validate_plan(root, plan):
    if not isinstance(plan, dict):
        raise SuiteError('The write plan is not valid.', 'plan')
    appended = plan.get('appended')
    appends = plan.get('appends')
    toc_writes = plan.get('toc_writes')
    toc_before = plan.get('toc_before')
    after_state = plan.get('after_state')
    if not isinstance(appended, list) or not isinstance(appends, dict) or not isinstance(toc_writes, dict):
        raise SuiteError('The write plan is not valid.', 'plan')
    if not isinstance(toc_before, dict) or not isinstance(after_state, dict):
        raise SuiteError('The write plan is not valid.', 'plan')
    if 'toc_after' not in after_state or 'toc_written' not in after_state or 'cas_after' not in after_state:
        raise SuiteError('The write plan is not valid.', 'plan')
    sums = {}
    for item in appended:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise SuiteError('The write plan is not valid.', 'plan')
        cas_rel, data = item
        if not isinstance(cas_rel, str) or not isinstance(data, (bytes, bytearray)):
            raise SuiteError('The write plan is not valid.', 'plan')
        sums[cas_rel] = sums.get(cas_rel, 0) + len(data)
    if set(appends.keys()) != set(sums.keys()) or any(int(appends[k]) != sums[k] for k in sums):
        raise SuiteError('The write plan is not valid.', 'plan')
    for rel in toc_writes:
        if not isinstance(rel, str) or not isinstance(toc_writes[rel], (bytes, bytearray)):
            raise SuiteError('The write plan is not valid.', 'plan')
        if rel not in toc_before:
            raise SuiteError('The write plan is not valid.', 'plan')
    toc_written = after_state.get('toc_written')
    if not isinstance(toc_written, list):
        raise SuiteError('The write plan is not valid.', 'plan')
    if not set(toc_written).issubset(set(toc_writes.keys())):
        raise SuiteError('The write plan is not valid.', 'plan')
    toc_after_rels = set()
    for item in after_state.get('toc_after') or []:
        if not isinstance(item, dict) or not isinstance(item.get('rel'), str):
            raise SuiteError('The write plan is not valid.', 'plan')
        toc_after_rels.add(item['rel'])
    if not set(toc_writes.keys()).issubset(toc_after_rels):
        raise SuiteError('The write plan is not valid.', 'plan')
    if not isinstance(after_state.get('cas_after'), list):
        raise SuiteError('The write plan is not valid.', 'plan')
    # Path safety on every rel the plan would write.
    for cas_rel, _data in appended:
        safe_rel(root, cas_rel)
    for rel in toc_writes:
        safe_rel(root, rel)
    return True


def write_transaction(root, backups_dir, kind, note, planner, *, mod=None, build_roots=None,
                      facts_fn=None, processes=None, program_path=None, disk_usage=None,
                      oodle=None, cache_dir=None, progress=None, cancelled=None, known_index=None, follow=False):
    """The single Suite writer: gate, fresh index, pure planner, disk plan, snapshot, writes, readback, undo.

    known_index: optional callable(root) -> (index, key) or None, the caller's in-memory index. It is used only when
    its key equals the current index_key of the game files; otherwise the index is loaded or built as before.
    follow: the result also has the index of the game as it is now ('index', 'index_key'), or None when that failed.
    """
    root_abs = os.path.abspath(str(root))

    def _check():
        fn = facts_fn if facts_fn is not None else game_facts
        facts = fn(root)
        gate = write_gate(root, facts)
        if not gate['ok']:
            raise SuiteError(gate['message'], gate.get('code', ''))
        problem = game_problem(root, build_roots, processes, program_path)
        if problem:
            raise SuiteError(problem, 'process')

    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
    _check()
    made_from = suite_gen4b.toc_digests(root_abs) if follow else None       # first: the index is of these files or of newer ones
    idx = None
    if known_index is not None:
        try:
            held = known_index(root_abs)
            if held and isinstance(held[0], dict) and held[1] == suite_gen4b.index_key(root_abs):
                idx = held[0]
        except Exception:  # noqa: BLE001 (a hint that fails is just not used)
            idx = None
    if idx is None:
        idx = suite_gen4b.load_or_build_index(root_abs, cache_dir=cache_dir, progress=progress,
                                              cancelled=cancelled)

    def read_toc_bytes(rel):
        path = safe_rel(root_abs, rel)
        return _read_bytes(path)

    ctx = {
        'root': root_abs,
        'index': idx,
        'oodle': oodle,
        'progress': progress,
        'cancelled': cancelled,
        'cache_dir': cache_dir,
        'read_location': lambda loc: suite_gen4b.read_location(idx, loc),
        'toc_bytes': read_toc_bytes,
    }
    plan = planner(ctx)
    _validate_plan(root_abs, plan)
    if (not plan.get('changed')) or (not plan.get('appended') and not plan.get('toc_writes')):
        return {'changed': 0, 'noop': True}
    _check()
    growth = int(sum(int(v) for v in plan['appends'].values()))
    toc_bytes = int(plan.get('toc_bytes') or 0)
    dp = disk_plan(root_abs, growth, toc_bytes, backups_dir, disk_usage=disk_usage)
    if not dp['ok']:
        raise SuiteError(dp['message'], 'disk')
    snap = snapshot(root_abs, backups_dir, kind, note, mod=mod)
    try:
        plan_toc_rels = {item['rel'] for item in plan['after_state']['toc_after']}
        snap_toc_rels = {item['rel'] for item in snap['tocs']}
        if plan_toc_rels != snap_toc_rels:
            _retire_folder(snap['dir'], 'cancel')
            raise SuiteError(MSG_TOC_CHANGED, 'toc_changed')
        if cancelled is not None and cancelled():
            _retire_folder(snap['dir'], 'cancel')
            raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
        folder = snap['dir']
        journal = {'schema': 1, 'when': snap['when'], 'appends': {}, 'toc_written': []}
        _write_journal(folder, journal)
        try:
            cas_offsets = {}
            for cas_rel, data in plan['appended']:
                _check()
                cas_path = safe_rel(root_abs, cas_rel)
                try:
                    cur = os.path.getsize(cas_path)
                except OSError:
                    cur = 0
                if cas_rel not in cas_offsets:
                    cas_offsets[cas_rel] = cur
                if cur + len(data) > suite_common.CAS_LIMIT:
                    raise SuiteError(f'{cas_rel} would grow past 4 GB. Nothing was changed.', 'cas_cap')
                rec = journal['appends'].get(cas_rel)
                before = int(rec['before']) if rec else cur
                after = cur + len(data)
                journal['appends'][cas_rel] = {'before': before, 'after': after}
                _write_journal(folder, journal)
                append_cas(cas_path, data)
            for toc_rel in sorted(plan['toc_writes'].keys()):
                data = plan['toc_writes'][toc_rel]
                _check()
                toc_path = safe_rel(root_abs, toc_rel)
                cur_hash = _sha256_file(toc_path)
                if cur_hash != plan['toc_before'].get(toc_rel):
                    raise SuiteError(MSG_TOC_CHANGED, 'toc_changed')
                if toc_rel not in journal['toc_written']:
                    journal['toc_written'].append(toc_rel)
                _write_journal(folder, journal)
                suite_common.write_atomic(toc_path, bytes(data))
            readback = plan.get('readback')
            if callable(readback):
                readback()
            # Verify every rel in toc_after (written and untouched) and every cas_after length.
            state = current_state(root_abs, {'toc_after': plan['after_state']['toc_after'],
                                             'cas_after': plan['after_state']['cas_after']})
            for item in plan['after_state']['toc_after']:
                if state['toc_sha256'].get(item['rel']) != item['sha256']:
                    raise SuiteError(MSG_TOC_CHANGED, 'toc_changed')
            for item in plan['after_state']['cas_after']:
                if state['cas_len'].get(item['rel']) != item['length']:
                    raise SuiteError(MSG_TOC_CHANGED, 'toc_changed')
            entry = {
                'dir': folder,
                'when': snap['when'],
                'kind': str(kind),
                'note': str(note),
                'toc_after': plan['after_state']['toc_after'],
                'toc_written': list(plan['after_state']['toc_written']),
                'cas_after': plan['after_state']['cas_after'],
            }
            write_undo(root_abs, backups_dir, entry)
            _remove_quiet(os.path.join(folder, PENDING_MARK))
        except Cancelled:
            try:
                rollback(root_abs, snap, journal, oodle=oodle)
            except Exception as exc:  # noqa: BLE001
                raise SuiteError(MSG_PUTBACK_FAILED.format(folder=os.path.basename(folder)),
                                 'rollback') from exc
            raise Cancelled('Cancelled. The stock files were put back.', 'cancelled')
        except Exception as exc:  # noqa: BLE001
            try:
                rollback(root_abs, snap, journal, oodle=oodle)
            except Exception as rexc:  # noqa: BLE001
                raise SuiteError(MSG_PUTBACK_FAILED.format(folder=os.path.basename(folder)),
                                 'rollback') from rexc
            why = str(exc).strip() or 'The change did not finish.'
            if not why.endswith('The stock files were put back.'):
                why = f'{why} The stock files were put back.'
            raise SuiteError(why, getattr(exc, 'code', 'write')) from exc
    except (SuiteError, Cancelled):
        raise
    items = plan.get('items') or []
    changed_count = len(items) if items else (len(plan['appended']) + len(plan['toc_writes']))
    out = {'changed': changed_count, 'noop': False, 'dir': snap['dir'],
           'backup': os.path.basename(snap['dir']), 'kind': kind, 'note': note,
           'after_state': plan['after_state']}
    if follow:
        try:
            out['index_key'], out['index'] = suite_gen4b.follow(idx, root_abs, plan['toc_writes'], made_from), idx
        except (SuiteError, OSError, KeyError, struct.error):
            out['index'] = None                 # the change is written; the index is read again when it is needed
    return out
