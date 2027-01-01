"""US 1.60 update helper: install the user's fake-signed US 1.60 PKG or an extracted game-UPDATE.

The user supplies either a fake-signed US 1.60 update PKG (CUSA37933) or an already-extracted
`game-UPDATE` folder. A PKG is inspected and extracted with the bundled emulator
(`emulator\\Tallcedar-native\\nhl24.exe --extract-pkg ... --pkg-info`) into a temporary staging folder on the
game drive; the extracted `game-UPDATE` (or the user's extracted folder) is checked against the
known stock US 1.60 file sizes and SHA-256 hashes from the Centre Ice package inventory metadata
(21 patch targets, plus 3 files that stock US 1.60 must not have) and only then swapped into
`<root>\\game-UPDATE` with backup/rollback. `game\\` is never written, raw user files are never
modified, the S: drive is refused, and no network is used.

Headless and stdlib only: no Controller, no Part, no shell/window imports. All side-effecting
dependencies (runner, inspector, processes, program_path, disk_usage) can be injected for tests;
nothing runs automatically.
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

from . import builds, paths, procs, suite_common, suite_engine
from .suite_common import SuiteError

TITLE_ID = 'CUSA37933'
UPDATE_VERSION = '01.60'
UPDATE_FOLDER = 'game-UPDATE'
UPDATE_BACKUP_PREFIX = 'game-UPDATE.ot24-backup-'
MSG_MODS_PACKAGE = ('A mod package is installed in this game, and its files in game-UPDATE would be deleted with that '
                    'folder. Revert it on the Mods tab first. Nothing was changed.')
MSG_OWN_EDITS = ("Overtime's own edits are in game-UPDATE and would be deleted with that folder: {what}. Take them out on "
                 'Suite, Mods & restore first (Restore under Your changes, or Undo last change). Nothing was changed.')
MSG_OWN_EDITS_UNREADABLE = ("Overtime's list of its own changes could not be read, so the US 1.60 update was not rolled "
                            'back. Try again. Nothing was changed.')
UPDATE_NEW_PREFIX = 'game-UPDATE.ot24-new-'
UPDATE_OLD_PREFIX = 'game-UPDATE.ot24-old-'
EMULATOR_DIRS = (builds.TALL_DIR, builds.TALL_OLD)     # either one extracts; no saves are involved
EMULATOR_ENV = ('OT24_UPDATE_EMULATOR', 'OT24_EMULATOR')
UPDATE_ENV = ('OT24_UPDATE_PKG', 'OT24_UPDATE_DIR', 'OT24_US_UPDATE')
UPDATE_FREE_BYTES = 6 * 1024 ** 3          # ~6 GB free on the game drive
HASH_CHUNK = 1024 * 1024

# Metadata constants copied from 02_mods-reverse/output/package-inventory.json (the 24 game-UPDATE
# entries of the Centre Ice package). No game bytes are embedded: only relative target paths,
# stock sizes and stock SHA-256 hashes. 21 entries are stock patch targets; 3 are add targets
# that stock US 1.60 must not contain.
UPDATE_TARGETS = (
    {'path': 'game-UPDATE\\Patch\\Gen4b\\contentlaunchsb.toc', 'action': 'patch', 'stock_size': 3105681, 'stock_sha256': '82bb1f6f3c32a91c9f06008cf570cbc8f584ebe396cce507540d674b8b77851e'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\contentsb.toc', 'action': 'patch', 'stock_size': 4030673, 'stock_sha256': 'd58f12ee17c6941827576aec071e585bc9cbbb66d3b8f0bce23e0d444ee0ca93'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\globals.toc', 'action': 'patch', 'stock_size': 65804, 'stock_sha256': '9f5baf68a04de8ac7cb3791025d0fe4e6faad267365cab6367119480382c16fb'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\globalsfull.toc', 'action': 'patch', 'stock_size': 1496309, 'stock_sha256': '0e81cda21c4f82a56fb0c0e87483ef7002b29d51c90031cdc1fbe8025e9f7bc8'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\levels\\game\\game.toc', 'action': 'patch', 'stock_size': 130581, 'stock_sha256': '18a90c5391dd6aa4a9a5f06409dd6a147307452f1700213532d1c51b01f84631'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_00\\cas_01.cas', 'action': 'patch', 'stock_size': 210335525, 'stock_sha256': 'f26b32a7c00d5cb18489ffbcd26bdc04619de6d778152d8fe25a8140a57206d4'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_01.cas', 'action': 'patch', 'stock_size': 211587993, 'stock_sha256': 'e0bbbd1e3e77ecbb996902f23fe4bd0893056be5589fd1bc0990eecc8fd8693c'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_02\\cas_02.cas', 'action': 'patch', 'stock_size': 268436616, 'stock_sha256': '5ef7c9274263856c763d4c58d68304a8b3820930f041a0991cfde153ab44cde3'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_02\\cas_03.cas', 'action': 'patch', 'stock_size': 268440700, 'stock_sha256': '43aee3c5c76e661cd545b418bae344aa015a14e3cca40a66ddb9fddfe7f385c5'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_02\\cas_04.cas', 'action': 'patch', 'stock_size': 96480578, 'stock_sha256': '89ec645256bc3a57953373a1f916bce77f9ffe7f7ee1c59d6d74def51e0ac568'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_02\\cas_05.cas', 'action': 'add', 'stock_size': 0, 'stock_sha256': None},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_04\\cas_01.cas', 'action': 'patch', 'stock_size': 269650475, 'stock_sha256': 'ee2d5648760394d1dc4352374e328dbb0fd1206f77faffa266f10eb62492e2e0'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_04\\cas_02.cas', 'action': 'patch', 'stock_size': 268436086, 'stock_sha256': 'ce3f314597f7cb083e93bf99483a0bfdcd840427f4dd8fbba4d6380c8e141a2d'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_04\\cas_03.cas', 'action': 'patch', 'stock_size': 121920849, 'stock_sha256': 'eb6b4ddc1446418f1c0ff4b7b5583dffb11a0c864d0ab04459a54bbd6a76ad04'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_01.cas', 'action': 'patch', 'stock_size': 269452671, 'stock_sha256': 'd2c0abdccff32ba158d161bd248a24479bd12f77742a8f699001983c8c9f11cd'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_02.cas', 'action': 'patch', 'stock_size': 268456955, 'stock_sha256': 'ca374a2b5b9ccf66a7227b6934ebd71b356a8a1a707a882116b655b70ac19dac'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_04.cas', 'action': 'patch', 'stock_size': 268623417, 'stock_sha256': '2b3b64d5f255ef03e2b1c14c2c476f6e1ff631a9c6457d63640eeeb4866096ff'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_05.cas', 'action': 'patch', 'stock_size': 269048100, 'stock_sha256': 'fe0929886747c79c614280483ba1ff1cf3a35dcb8343cb63c3c18d25ab0f414d'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_08.cas', 'action': 'patch', 'stock_size': 269051823, 'stock_sha256': '5d9ecc3884e354e8330c69abaf7a68cfe4afc4bbc89877a088a9eb8b8a3aad42'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_09.cas', 'action': 'patch', 'stock_size': 270564912, 'stock_sha256': '49dc65af2f53c1c2d1d625694a9c0bd2cab913f48521f0f81283d4e2a2d8fa95'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_13.cas', 'action': 'add', 'stock_size': 0, 'stock_sha256': None},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_14.cas', 'action': 'add', 'stock_size': 0, 'stock_sha256': None},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_06\\cas_01.cas', 'action': 'patch', 'stock_size': 246861397, 'stock_sha256': 'a5cd2f75fe4caaa20b92bb9a5494370e22b2086c51e2766c5e697d0dedf2581f'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\worldssb.toc', 'action': 'patch', 'stock_size': 2716717, 'stock_sha256': '7059a53b6297e1e3ad8bb4f743302fe2bcebea5f61cc0492d64cda40080034f4'},
)

PATCH_TARGETS = tuple(
    (item['path'], item['stock_size'], item['stock_sha256'])
    for item in UPDATE_TARGETS if item['action'] == 'patch'
)
ADD_ABSENT_TARGETS = tuple(
    item['path'] for item in UPDATE_TARGETS if item['action'] == 'add'
)

MSG_NO_INPUT = ('No US 1.60 update package or game-UPDATE folder was found. Choose the fake-signed '
                'US 1.60 PKG or the extracted game-UPDATE folder.')
MSG_DECRYPT = ('This is a retail Sony update package; only the fake-signed (scene) update package '
               'can be installed on PC.')
MSG_NO_EMULATOR = ('The bundled US 1.60 update extractor (emulator\\Tallcedar-native\\nhl24.exe) was not found. '
                   'Keep the emulator folder beside Overtime.')
MSG_BAD_ROOT = 'This folder is not an NHL24PC game folder (no game\\eboot.bin).'
MSG_BAD_FOLDER = 'That folder is not an extracted US 1.60 game-UPDATE folder (no sce_sys\\param.sfo).'
MSG_MISSING_PKG = 'That update package is not there.'
MSG_WRONG_TITLE = 'That package is not the US NHL 24 update (CUSA37933).'
MSG_WRONG_KIND = 'That package is not an update package.'
MSG_WRONG_APPVER = 'That update package is version {version}; Overtime needs the US 1.60 update package.'
MSG_BAD_INFO = 'That update package did not report its title, kind and version.'
MSG_EXTRACT_FAILED = 'The update package could not be extracted: {reason}.'
MSG_PKG_READ_FAILED = 'That update package could not be read: {reason}.'
MSG_WRONG_TITLE_FOLDER = 'That game-UPDATE folder is not the US game (CUSA37933).'
MSG_WRONG_VERSION_FOLDER = 'That game-UPDATE folder is version {version}, not the US 1.60 update.'
MSG_NO_PARAM_FOLDER = 'That game-UPDATE folder has no US 1.60 param.sfo.'
MSG_WRONG_CATEGORY = 'That game-UPDATE folder is not an update (patch) folder.'
MSG_MISSING_TARGET = 'The extracted update is missing {path}.'
MSG_BAD_TARGET = 'The extracted update target is not a plain file: {path}.'
MSG_WRONG_SIZE = 'The extracted update does not match stock US 1.60 (wrong size): {path}.'
MSG_BAD_HASH = 'The extracted update does not match stock US 1.60 (different file data): {path}.'
MSG_ADD_PRESENT = 'The extracted update contains {path}, which stock US 1.60 does not have.'
MSG_SAFE_REL = 'That folder holds an unsafe path: {path}.'
MSG_NO_SPACE = ('Not enough disk space: installing the US 1.60 update needs at least {need} free on '
                'the game drive ({free} free).')
MSG_S_DRIVE = 'The S: drive is off-limits. Choose a folder on this PC.'
MSG_SWAP_FAILED = 'The US 1.60 update could not be moved into place. Nothing was changed.'
MSG_OLD_BACKUP_FAILED = 'The old game-UPDATE folder could not be moved aside. Nothing was changed.'
MSG_BACKUP_MISSING = 'That saved game-UPDATE backup is not there: {path}.'
MSG_BACKUP_BAD = 'That file does not look like a game-UPDATE backup folder: {path}.'
MSG_COPY_FAILED = 'The extracted update could not be copied into place: {why}. Nothing was changed.'
MSG_SWAP_RESTORE_FAILED = ('The US 1.60 update could not be moved into place, and the old game-UPDATE could not '
                           'be put back. It is kept at {backup}.')
MSG_ROLLBACK_RESTORE_FAILED = ('The previous game-UPDATE could not be put back from {backup}, and the current '
                               'game-UPDATE could not be restored. Nothing was changed.')
MSG_ORPHAN_STAGING = '.ot24-update-'


def _cancel(cancelled):
    if cancelled is not None and cancelled():
        from .suite_common import Cancelled
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


def _say(progress, text, done=None, total=None):
    if progress is not None:
        try:
            progress(text, done, total)
        except TypeError:
            progress(text)


def _is_s_path(path):
    text = str(path or '')
    if len(text) >= 2 and text[0].lower() == 's' and text[1] == ':':
        return True
    if text.startswith('\\\\?\\') and len(text) >= 6 and text[4].lower() == 's' and text[5] == ':':
        return True
    return False


def _guard_path(path):
    if path is not None and _is_s_path(path):
        raise SuiteError(MSG_S_DRIVE, 's_drive')


def _is_reparse(st):
    try:
        if hasattr(st, 'st_file_attributes'):
            return bool(st.st_file_attributes & 0x400)
        return stat.S_ISLNK(st.st_mode)
    except Exception:  # noqa: BLE001
        return False


def _plain_file_in_root(root, path):
    try:
        root_real = os.path.realpath(os.path.abspath(root))
        target_real = os.path.realpath(os.path.abspath(path))
        if os.path.commonpath([root_real, target_real]) != root_real:
            return False
        if not os.path.isfile(path) or os.path.islink(path):
            return False
        st = os.lstat(path)
        if _is_reparse(st) or not stat.S_ISREG(st.st_mode):
            return False
    except (OSError, ValueError):
        return False
    return True


def _require_root(root):
    _guard_path(root)
    if not root:
        raise SuiteError(MSG_BAD_ROOT, 'root')
    root_abs = os.path.abspath(str(root))
    if not os.path.isfile(os.path.join(root_abs, 'game', 'eboot.bin')) \
            or not os.path.isdir(os.path.join(root_abs, 'game', 'Data')):
        raise SuiteError(MSG_BAD_ROOT, 'root')
    return root_abs


def _require_update_gate(root_abs):
    """Refuse EU/unknown/wrong-base/Centre-Ice-backup roots before changing game-UPDATE."""
    facts = suite_engine.game_facts(root_abs)
    gate = suite_engine.update_write_gate_fast(root_abs, facts)
    if not gate.get('ok'):
        raise SuiteError(gate.get('message') or suite_engine.MSG_BAD_SHAPE, gate.get('code') or 'gate')


def _require_pkg(pkg_path):
    _guard_path(pkg_path)
    if not pkg_path:
        raise SuiteError(MSG_MISSING_PKG, 'missing_pkg')
    pkg = os.path.abspath(str(pkg_path))
    if not os.path.isfile(pkg):
        raise SuiteError(MSG_MISSING_PKG, 'missing_pkg')
    return pkg


def _normalize_folder(folder):
    _guard_path(folder)
    if not folder:
        raise SuiteError(MSG_BAD_FOLDER, 'shape')
    path = os.path.abspath(str(folder))
    if not os.path.isdir(path):
        raise SuiteError(MSG_BAD_FOLDER, 'shape')
    if os.path.basename(path).lower() == UPDATE_FOLDER.lower():
        return path
    child = os.path.join(path, UPDATE_FOLDER)
    if os.path.isdir(child):
        return os.path.abspath(child)
    if os.path.isfile(os.path.join(path, 'sce_sys', 'param.sfo')):
        return path
    raise SuiteError(MSG_BAD_FOLDER, 'shape')


# --- emulator and source discovery ------------------------------------------------------------------------------------
def _module_repo_root():
    here = os.path.abspath(__file__)                 # .../source/overtime_roster/app/suite_update.py
    source = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    return os.path.dirname(source)


def _default_emulator_dirs():
    dirs = []
    try:
        app = builds.app_folder()
    except Exception:  # noqa: BLE001
        app = ''
    if app:
        dirs.append(app)
    dirs.append(_module_repo_root())
    if getattr(sys, 'frozen', False):
        dirs.append(os.path.dirname(os.path.abspath(sys.executable)))
    out, seen = [], set()
    for d in dirs:
        if not d:
            continue
        key = os.path.normcase(os.path.abspath(d))
        if key not in seen:
            seen.add(key)
            out.append(os.path.abspath(d))
    return out


def _emu_from_value(value):
    if not value:
        return ''
    _guard_path(value)
    path = os.path.abspath(os.path.expanduser(str(value)))
    if os.path.isfile(path):
        return path if os.path.basename(path).lower() == 'nhl24.exe' else ''
    if os.path.isdir(path):
        for name in EMULATOR_DIRS:
            direct = os.path.join(path, builds.SHOP, name, 'nhl24.exe')
            if os.path.isfile(direct):
                return direct
        inner = os.path.join(path, 'nhl24.exe')
        if os.path.isfile(inner):
            return inner
    return ''


def find_emulator(explicit=None, *, dirs=None, env=None):
    """Existing bundled emulator\\Tallcedar-native (or dist) nhl24.exe path, or '' (fixed app/repo folders only)."""
    values = []
    if isinstance(explicit, (list, tuple)):
        values.extend(explicit)
    elif explicit:
        values.append(explicit)
    environment = os.environ if env is None else env
    for name in EMULATOR_ENV:
        if environment.get(name):
            values.append(environment.get(name))
    folders = _default_emulator_dirs() if dirs is None else list(dirs)
    for d in folders:
        if d:
            values.append(d)
    for value in values:
        if _is_s_path(value):
            continue
        found = _emu_from_value(value)
        if found:
            return found
    return ''


def _default_update_dirs():
    dirs = []
    try:
        app = builds.app_folder()
    except Exception:  # noqa: BLE001
        app = ''
    if app:
        dirs += [app, os.path.join(app, 'updates')]
    repo = _module_repo_root()
    dirs += [repo, os.path.join(os.path.dirname(repo), 'Centre Ice Mods')]
    try:
        home = paths.home_path()
    except Exception:  # noqa: BLE001
        home = ''
    if home:
        dirs += [home, os.path.join(home, 'updates'), os.path.join(home, 'centre-ice')]
    out, seen = [], set()
    for d in dirs:
        if not d or _is_s_path(d):
            continue
        key = os.path.normcase(os.path.abspath(d))
        if key not in seen:
            seen.add(key)
            out.append(os.path.abspath(d))
    return out


def _add_source(out, seen, path):
    if not path or _is_s_path(path):
        return
    try:
        p = os.path.abspath(str(path))
    except (TypeError, ValueError):
        return
    key = os.path.normcase(p)
    if key in seen:
        return
    if os.path.isfile(p) and p.lower().endswith('.pkg'):
        seen.add(key)
        out.append(p)
    elif os.path.isdir(p):
        if os.path.basename(p).lower() == UPDATE_FOLDER.lower() \
                or os.path.isdir(os.path.join(p, UPDATE_FOLDER)) \
                or os.path.isfile(os.path.join(p, 'sce_sys', 'param.sfo')):
            seen.add(key)
            out.append(p)


def _scan_update_dir(folder, out, seen):
    if not folder or _is_s_path(folder) or not os.path.isdir(folder):
        return
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return
    for name in names:
        p = os.path.join(folder, name)
        low = name.lower()
        if low.endswith('.pkg') and os.path.isfile(p):
            _add_source(out, seen, p)
        elif low == UPDATE_FOLDER.lower() and os.path.isdir(p):
            _add_source(out, seen, p)


def find_update_sources(explicit=None, *, dirs=None, env=None):
    """Candidate US 1.60 PKG files / extracted game-UPDATE folders (fixed folders only; no drive scan)."""
    out, seen = [], set()
    values = []
    if isinstance(explicit, (list, tuple)):
        values.extend(explicit)
    elif explicit:
        values.append(explicit)
    for value in values:
        if not value or _is_s_path(value):
            continue
        p = os.path.abspath(os.path.expanduser(str(value)))
        if os.path.isfile(p):
            if p.lower().endswith('.pkg'):
                _add_source(out, seen, p)
        elif os.path.isdir(p):
            _add_source(out, seen, p)
    environment = os.environ if env is None else env
    for name in UPDATE_ENV:
        value = environment.get(name)
        if not value or _is_s_path(value):
            continue
        p = os.path.abspath(os.path.expanduser(str(value)))
        if os.path.isfile(p):
            if p.lower().endswith('.pkg'):
                _add_source(out, seen, p)
        elif os.path.isdir(p):
            _add_source(out, seen, p)
            _scan_update_dir(p, out, seen)
    folders = _default_update_dirs() if dirs is None else list(dirs)
    for folder in folders:
        _scan_update_dir(folder, out, seen)
    return out


def find_update_source(explicit=None, *, dirs=None, env=None):
    """First candidate source, or '' (use MSG_NO_INPUT for the plain missing-input message)."""
    sources = find_update_sources(explicit, dirs=dirs, env=env)
    return sources[0] if sources else ''


# --- extractor output parsing and runner ------------------------------------------------------------------------------
_INFO_KEYS = ('title_id', 'kind', 'app_ver', 'category', 'content_id', 'version', 'size', 'title')


def _apply_json_obj(obj, parsed, depth=0):
    if not isinstance(obj, dict) or depth > 4:
        return
    for wrapper in ('pkg', 'package', 'info', 'result', 'data'):
        if isinstance(obj.get(wrapper), dict):
            _apply_json_obj(obj[wrapper], parsed, depth + 1)
    for key, value in obj.items():
        lk = str(key).lower()
        if lk in _INFO_KEYS:
            parsed['info'][lk] = '' if value is None else str(value)
        elif lk in ('error', 'reason', 'message'):
            if value:
                parsed['error'] = str(value)
        elif lk == 'target':
            if value:
                parsed['target'] = str(value)
        elif lk == 'done' and value:
            parsed['done'] = True


def parse_extractor_output(text):
    """Parse the emulator's plain `pkg:`/`target:`/`error:` lines or JSON output robustly."""
    raw = text if isinstance(text, str) else (text.decode('utf-8', 'replace') if isinstance(text, bytes) else str(text or ''))
    parsed = {'info': {}, 'error': '', 'target': '', 'done': False,
              'decrypt_failure': False, 'raw': raw}
    stripped = raw.strip()
    if stripped.startswith('{') and stripped.endswith('}'):
        try:
            _apply_json_obj(json.loads(stripped), parsed)
        except (ValueError, RecursionError):
            pass
    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith('{'):
            try:
                _apply_json_obj(json.loads(line), parsed)
                continue
            except (ValueError, RecursionError):
                pass
        low = line.lower()
        if low.startswith('error:'):
            parsed['error'] = line.split(':', 1)[1].strip() or 'unknown error'
            continue
        if low.startswith('pkg:'):
            rest = line[4:].strip()
            for m in re.finditer(r'([A-Za-z0-9_]+)=("([^"]*)"|[^\s]+)', rest):
                key = m.group(1).lower()
                value = m.group(3) if m.group(3) is not None else m.group(2)
                parsed['info'][key] = value
            continue
        if low.startswith('target:'):
            parsed['target'] = line.split(':', 1)[1].strip()
            continue
        if low == 'done':
            parsed['done'] = True
            continue
        if low.startswith('progress '):
            continue
        if low.startswith('files:'):
            m = re.search(r'files:\s*(\d+)\s+bytes:\s*(\d+)', line, re.I)
            if m:
                parsed['info']['files'] = m.group(1)
                parsed['info']['bytes'] = m.group(2)
            continue
    combined = raw + '\n' + str(parsed.get('error') or '')
    lower = combined.lower()
    parsed['decrypt_failure'] = ('failed to decrypt the pfs key' in lower
                                 or 'not a fake-signed package' in lower)
    return parsed


def _default_runner(argv, *, cwd=None, on_line=None):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    try:
        proc = subprocess.Popen(
            [str(a) for a in argv], cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding='utf-8', errors='replace', creationflags=flags)
    except OSError as exc:
        raise SuiteError(f'The update extractor could not start: {exc}.', 'runner') from exc
    lines = []
    try:
        for line in proc.stdout:
            text = line.rstrip('\r\n')
            lines.append(text)
            if on_line is not None:
                on_line(text)
    finally:
        try:
            proc.stdout.close()
        except Exception:  # noqa: BLE001
            pass
    rc = proc.wait()
    return {'returncode': rc, 'stdout': '\n'.join(lines), 'stderr': ''}


def _normalize_result(res):
    if res is None:
        return 0, '', ''
    if isinstance(res, dict):
        rc = res.get('returncode', res.get('rc', res.get('code', 0)))
        out = res.get('stdout', res.get('output', ''))
        err = res.get('stderr', res.get('error', ''))
    elif hasattr(res, 'returncode'):
        rc = getattr(res, 'returncode', 0)
        out = getattr(res, 'stdout', '') or ''
        err = getattr(res, 'stderr', '') or ''
    elif isinstance(res, (tuple, list)):
        if len(res) >= 3:
            rc, out, err = res[0], res[1], res[2]
        elif len(res) == 2:
            rc, out, err = res[0], res[1], ''
        elif res:
            rc, out, err = 0, res[0], ''
        else:
            rc, out, err = 0, '', ''
    elif isinstance(res, str):
        rc, out, err = 0, res, ''
    else:
        rc, out, err = 0, str(res), ''
    try:
        rc = int(rc)
    except (TypeError, ValueError):
        rc = 0
    if isinstance(out, bytes):
        out = out.decode('utf-8', 'replace')
    if isinstance(err, bytes):
        err = err.decode('utf-8', 'replace')
    if isinstance(out, (list, tuple)):
        out = '\n'.join(str(x) for x in out)
    if isinstance(err, (list, tuple)):
        err = '\n'.join(str(x) for x in err)
    return rc, str(out or ''), str(err or '')


def _call_runner(runner, argv, *, cwd=None, on_line=None):
    fn = runner or _default_runner
    try:
        result = fn([str(a) for a in argv], cwd=cwd, on_line=on_line)
    except TypeError:
        result = fn([str(a) for a in argv])
    return _normalize_result(result)


def _clean_reason(reason):
    text = ' '.join(str(reason or '').split()).strip()
    if text.endswith('.'):
        text = text[:-1]
    return text or 'unknown error'


def _emulator_or_raise(emulator=None, env=None, runner=None):
    exe = find_emulator(emulator, env=env)
    if not exe:
        raise SuiteError(MSG_NO_EMULATOR, 'no_emulator')
    if runner is None and not os.path.isfile(exe):
        raise SuiteError(MSG_NO_EMULATOR, 'no_emulator')
    return exe


# --- PKG info and extraction ------------------------------------------------------------------------------------------
def read_pkg_info(pkg_path, target_root=None, *, runner=None, emulator=None, env=None, progress=None):
    """Run `--extract-pkg <pkg> --extract-to <target-root>\\game --pkg-info` and require US 1.60 patch."""
    pkg = _require_pkg(pkg_path)
    if target_root:
        _guard_path(target_root)
        target_base = os.path.abspath(str(target_root))
    else:
        target_base = os.path.dirname(pkg)
    exe = _emulator_or_raise(emulator, env, runner)
    argv = [exe, '--extract-pkg', pkg, '--extract-to', os.path.join(target_base, 'game'), '--pkg-info']
    rc, out, err = _call_runner(runner, argv, on_line=(lambda line: _say(progress, line)))
    combined = (out or '') + '\n' + (err or '')
    parsed = parse_extractor_output(combined)
    if parsed['decrypt_failure']:
        raise SuiteError(MSG_DECRYPT, 'decrypt')
    if parsed['error'] or rc != 0:
        reason = parsed['error'] or (err.strip() or out.strip() or f'the extractor exited with code {rc}')
        raise SuiteError(MSG_PKG_READ_FAILED.format(reason=_clean_reason(reason)), 'pkg_info')
    info = parsed['info']
    if not info.get('title_id') or not info.get('kind') or not info.get('app_ver'):
        raise SuiteError(MSG_BAD_INFO, 'pkg_info')
    title_id = str(info.get('title_id') or '').strip().upper()
    kind = str(info.get('kind') or '').strip().lower()
    app_ver = str(info.get('app_ver') or '').strip()
    if title_id != TITLE_ID:
        raise SuiteError(MSG_WRONG_TITLE, 'pkg_title')
    if kind != 'patch':
        raise SuiteError(MSG_WRONG_KIND, 'pkg_kind')
    if app_ver != UPDATE_VERSION:
        raise SuiteError(MSG_WRONG_APPVER.format(version=app_ver or 'unknown'), 'pkg_version')
    return {
        'ok': True, 'pkg': pkg, 'title_id': title_id, 'kind': kind, 'app_ver': app_ver,
        'category': str(info.get('category') or ''),
        'content_id': str(info.get('content_id') or ''),
        'version': str(info.get('version') or ''),
        'size': str(info.get('size') or ''),
        'title': str(info.get('title') or ''),
        'target': parsed['target'],
        'emulator': exe,
    }


def extract_pkg(pkg_path, staging_root, target_root=None, *, runner=None, emulator=None, env=None,
                progress=None, cancelled=None):
    """Inspect then extract a US 1.60 PKG into `staging_root\\game-UPDATE` (emulator writes it)."""
    pkg = _require_pkg(pkg_path)
    _guard_path(staging_root)
    staging = os.path.abspath(str(staging_root))
    _cancel(cancelled)
    info = read_pkg_info(pkg, target_root if target_root else staging, runner=runner,
                         emulator=emulator, env=env, progress=progress)
    exe = info['emulator']
    try:
        os.makedirs(staging, exist_ok=True)
    except OSError as exc:
        raise SuiteError(f'That folder is not there.', 'staging') from exc
    game_dir = os.path.join(staging, 'game')
    argv = [exe, '--extract-pkg', pkg, '--extract-to', game_dir]
    rc, out, err = _call_runner(runner, argv, on_line=(lambda line: _say(progress, line)))
    combined = (out or '') + '\n' + (err or '')
    parsed = parse_extractor_output(combined)
    if parsed['decrypt_failure']:
        raise SuiteError(MSG_DECRYPT, 'decrypt')
    if parsed['error'] or rc != 0:
        reason = parsed['error'] or (err.strip() or out.strip() or f'the extractor exited with code {rc}')
        raise SuiteError(MSG_EXTRACT_FAILED.format(reason=_clean_reason(reason)), 'extract')
    folder = os.path.join(staging, UPDATE_FOLDER)
    if not os.path.isdir(folder):
        # Only trust a reported target when it stays inside our staging folder.
        target = parsed.get('target') or ''
        if target:
            try:
                target_abs = os.path.abspath(target)
                if os.path.commonpath([staging, target_abs]) == staging and os.path.isdir(target_abs):
                    folder = target_abs
            except (OSError, ValueError):
                pass
    if not os.path.isdir(folder):
        raise SuiteError(MSG_BAD_FOLDER, 'shape')
    _cancel(cancelled)
    return {'ok': True, 'folder': os.path.abspath(folder), 'info': info,
            'target': parsed.get('target') or '', 'raw': combined}


# --- expected stock verification --------------------------------------------------------------------------------------
def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            block = f.read(HASH_CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _rel_in_update(path):
    if isinstance(path, dict):
        path = path.get('path', '')
    text = str(path or '').replace('/', '\\')
    low = text.lower()
    if low == 'game-update':
        text = ''
    elif low.startswith('game-update\\'):
        text = text[len('game-update\\'):]
    if not text:
        raise SuiteError(MSG_SAFE_REL.format(path=path), 'path')
    if text.startswith('\\') or ':' in text:
        raise SuiteError(MSG_SAFE_REL.format(path=path), 'path')
    for seg in text.split('\\'):
        if seg in ('', '.', '..') or seg.endswith('.') or seg.endswith(' '):
            raise SuiteError(MSG_SAFE_REL.format(path=path), 'path')
    return text


def _normalize_patch_item(item):
    if isinstance(item, dict):
        path = item.get('path', '')
        size = item.get('stock_size', item.get('size', 0))
        sha = item.get('stock_sha256', item.get('sha256', ''))
    else:
        path, size, sha = item[0], item[1], item[2]
    if not isinstance(sha, str) or not sha:
        raise SuiteError(MSG_SAFE_REL.format(path=path), 'path')
    return str(path), int(size), sha.lower()


def _normalize_add_item(item):
    if isinstance(item, dict):
        return str(item.get('path', ''))
    return str(item)


def _default_inspect_folder(folder):
    sfo = os.path.join(folder, 'sce_sys', 'param.sfo')
    if not _plain_file_in_root(folder, sfo):
        return {'ok': False, 'problem': MSG_NO_PARAM_FOLDER}
    info = builds._sfo(sfo)
    if not info:
        return {'ok': False, 'problem': MSG_BAD_FOLDER}
    return {
        'ok': True,
        'title_id': str(info.get('TITLE_ID') or ''),
        'app_ver': str(info.get('APP_VER') or ''),
        'category': str(info.get('CATEGORY') or ''),
    }


def _inspect_folder(folder, inspector=None):
    if inspector is None:
        raw = _default_inspect_folder(folder)
    else:
        try:
            raw = inspector(folder)
        except SuiteError as exc:
            return {'ok': False, 'problem': str(exc)}
        except Exception as exc:  # noqa: BLE001
            return {'ok': False, 'problem': f'{MSG_BAD_FOLDER} ({exc})'}
    if not isinstance(raw, dict):
        return {'ok': False, 'problem': MSG_BAD_FOLDER}
    if raw.get('ok') is False:
        return {'ok': False, 'problem': str(raw.get('problem') or MSG_BAD_FOLDER)}
    low = {str(k).lower(): v for k, v in raw.items()}
    return {
        'ok': True,
        'title_id': str(low.get('title_id') or ''),
        'app_ver': str(low.get('app_ver') or '').strip(),
        'category': str(low.get('category') or '').strip().lower(),
    }


def verify_update_folder(folder, *, inspector=None, expected_patch=None, expected_add=None,
                         hash_file=None):
    """Validate an extracted `game-UPDATE` folder against param.sfo and the stock US 1.60 metadata."""
    result = {
        'ok': False, 'problem': '', 'folder': '', 'app_ver': '', 'title_id': '',
        'category': '', 'checked': 0, 'patch': 0, 'add': 0,
    }
    try:
        folder_abs = _normalize_folder(folder)
    except SuiteError as exc:
        if folder and not _is_s_path(folder) and os.path.isdir(str(folder)):
            folder_abs = os.path.abspath(str(folder))
        else:
            result['problem'] = str(exc)
            return result
    result['folder'] = folder_abs
    fact = _inspect_folder(folder_abs, inspector)
    if not fact.get('ok'):
        result['problem'] = fact.get('problem') or MSG_BAD_FOLDER
        return result
    title = fact.get('title_id') or ''
    app_ver = fact.get('app_ver') or ''
    category = fact.get('category') or ''
    result['title_id'], result['app_ver'], result['category'] = title, app_ver, category
    if not title:
        result['problem'] = MSG_NO_PARAM_FOLDER
        return result
    if title.upper() != TITLE_ID:
        result['problem'] = MSG_WRONG_TITLE_FOLDER
        return result
    if not app_ver:
        result['problem'] = MSG_NO_PARAM_FOLDER
        return result
    if app_ver != UPDATE_VERSION:
        result['problem'] = MSG_WRONG_VERSION_FOLDER.format(version=app_ver)
        return result
    if category and category != 'gp':
        result['problem'] = MSG_WRONG_CATEGORY
        return result

    patches = PATCH_TARGETS if expected_patch is None else expected_patch
    adds = ADD_ABSENT_TARGETS if expected_add is None else expected_add
    sha_fn = hash_file or _sha256_file
    try:
        patch_items = [_normalize_patch_item(item) for item in patches]
        add_items = [_normalize_add_item(item) for item in adds]
    except (SuiteError, TypeError, ValueError, IndexError) as exc:
        result['problem'] = str(exc) if isinstance(exc, SuiteError) else MSG_SAFE_REL.format(path=str(exc))
        return result

    for path, size, sha in patch_items:
        try:
            rel = _rel_in_update(path)
        except SuiteError as exc:
            result['problem'] = str(exc)
            return result
        target = os.path.join(folder_abs, *rel.split('\\'))
        if not _plain_file_in_root(folder_abs, target):
            result['problem'] = (MSG_BAD_TARGET.format(path=rel) if os.path.lexists(target)
                                 else MSG_MISSING_TARGET.format(path=rel))
            return result
        try:
            actual_size = os.path.getsize(target)
        except OSError:
            result['problem'] = MSG_MISSING_TARGET.format(path=rel)
            return result
        if actual_size != size:
            result['problem'] = MSG_WRONG_SIZE.format(path=rel)
            return result
        try:
            actual_sha = sha_fn(target)
        except OSError:
            result['problem'] = MSG_MISSING_TARGET.format(path=rel)
            return result
        if str(actual_sha).lower() != sha:
            result['problem'] = MSG_BAD_HASH.format(path=rel)
            return result
        result['patch'] += 1
        result['checked'] += 1

    for path in add_items:
        try:
            rel = _rel_in_update(path)
        except SuiteError as exc:
            result['problem'] = str(exc)
            return result
        target = os.path.join(folder_abs, *rel.split('\\'))
        if os.path.lexists(target):
            result['problem'] = MSG_ADD_PRESENT.format(path=rel)
            return result
        result['add'] += 1
        result['checked'] += 1

    result['ok'] = True
    return result


# --- preflight, swap and rollback -------------------------------------------------------------------------------------
def _check_processes(root, processes=None, program_path=None):
    problem = suite_engine.game_problem(root, processes=processes, program_path=program_path)
    if problem:
        raise SuiteError(problem, 'process')


def _free_space(path, disk_usage=None):
    return suite_engine._free_space(path, disk_usage)


def _check_disk(root, disk_usage=None):
    free = _free_space(root, disk_usage)
    need = int(UPDATE_FREE_BYTES)
    if free < need:
        raise SuiteError(MSG_NO_SPACE.format(need=suite_common.fmt_gb(need),
                                             free=suite_common.fmt_gb(free)), 'disk')


def _preflight(root, processes=None, program_path=None, disk_usage=None):
    _check_processes(root, processes, program_path)
    _check_disk(root, disk_usage)


def _swap_in(new_dir, root, token=None):
    token = token or uuid.uuid4().hex[:10]
    target = os.path.join(root, UPDATE_FOLDER)
    backup = ''
    if os.path.lexists(target):
        if os.path.islink(target) or not os.path.isdir(target):
            raise SuiteError(MSG_BAD_ROOT, 'shape')
        backup = os.path.join(root, UPDATE_BACKUP_PREFIX + token)
        try:
            os.rename(target, backup)
        except OSError as exc:
            raise SuiteError(MSG_OLD_BACKUP_FAILED, 'swap') from exc
    try:
        os.rename(new_dir, target)
    except OSError as exc:
        restored = True
        if backup:
            try:
                os.rename(backup, target)
                backup = ''
            except OSError:
                restored = False
        if not restored:
            raise SuiteError(MSG_SWAP_RESTORE_FAILED.format(backup=backup), 'swap') from exc
        raise SuiteError(MSG_SWAP_FAILED, 'swap') from exc
    return {
        'ok': True, 'installed': True, 'already': False, 'root': root, 'path': target,
        'backup': backup, 'replaced': bool(backup), 'version': UPDATE_VERSION,
        'title_id': TITLE_ID,
    }


def place_update_folder(folder, root, *, processes=None, program_path=None, disk_usage=None,
                        inspector=None, expected_patch=None, expected_add=None, progress=None,
                        cancelled=None, hash_file=None):
    """Verify an extracted `game-UPDATE` folder and place it at `<root>/game-UPDATE` with backup."""
    root_abs = _require_root(root)
    _require_update_gate(root_abs)
    source = _normalize_folder(folder)
    _cancel(cancelled)
    verify = verify_update_folder(source, inspector=inspector, expected_patch=expected_patch,
                                  expected_add=expected_add, hash_file=hash_file)
    if not verify['ok']:
        raise SuiteError(verify['problem'], 'verify')
    target = os.path.join(root_abs, UPDATE_FOLDER)
    if os.path.normcase(source) == os.path.normcase(os.path.abspath(target)):
        _check_processes(root_abs, processes, program_path)
        return {
            'ok': True, 'installed': True, 'already': True, 'root': root_abs, 'path': target,
            'backup': '', 'replaced': False, 'version': UPDATE_VERSION, 'title_id': TITLE_ID,
            'source': source, 'files': verify['checked'],
        }
    _preflight(root_abs, processes, program_path, disk_usage)
    _say(progress, 'Copying the extracted update into the game folder…', 0, 1)
    token = uuid.uuid4().hex[:10]
    new_dir = os.path.join(root_abs, UPDATE_NEW_PREFIX + token)
    moved = False
    try:
        try:
            shutil.copytree(source, new_dir)
        except (OSError, shutil.Error) as exc:
            raise SuiteError(MSG_COPY_FAILED.format(why=str(exc)), 'copy') from exc
        _cancel(cancelled)
        verify2 = verify_update_folder(new_dir, inspector=inspector, expected_patch=expected_patch,
                                       expected_add=expected_add, hash_file=hash_file)
        if not verify2['ok']:
            raise SuiteError(verify2['problem'], 'verify')
        _check_processes(root_abs, processes, program_path)
        result = _swap_in(new_dir, root_abs, token)
        moved = True
        result['source'] = source
        result['files'] = verify['checked']
        _say(progress, 'US 1.60 update placed.', 1, 1)
        return result
    finally:
        if not moved and os.path.lexists(new_dir):
            shutil.rmtree(new_dir, ignore_errors=True)


def is_update_backup(path, root):
    """True when `path` is a plain game-UPDATE backup folder directly under `root`."""
    if not path or not root:
        return False
    backup_abs = os.path.abspath(str(path))
    root_abs = os.path.abspath(str(root))
    if _is_s_path(backup_abs) or _is_s_path(root_abs):
        return False
    name = os.path.basename(backup_abs.rstrip('\\/'))
    if not name.startswith(UPDATE_BACKUP_PREFIX):
        return False
    if os.path.normcase(os.path.dirname(backup_abs)) != os.path.normcase(root_abs):
        return False
    try:
        if not os.path.isdir(backup_abs) or os.path.islink(backup_abs):
            return False
        return not _is_reparse(os.lstat(backup_abs))
    except OSError:
        return False


def find_update_backups(root):
    """Existing game-UPDATE backup folders directly under `root`, newest first."""
    if not root:
        return []
    root_abs = os.path.abspath(str(root))
    if _is_s_path(root_abs) or not os.path.isdir(root_abs):
        return []
    found = []
    try:
        names = os.listdir(root_abs)
    except OSError:
        return []
    for name in names:
        if not name.startswith(UPDATE_BACKUP_PREFIX):
            continue
        path = os.path.join(root_abs, name)
        if not is_update_backup(path, root_abs):
            continue
        try:
            when = os.stat(path).st_mtime_ns
        except OSError:
            when = 0
        found.append((when, path))
    found.sort(reverse=True)
    return [path for _when, path in found]


def own_edits_in_update(root, backups_dir=None):
    """The names of Overtime's own Suite edits that are in the game and wrote into game-UPDATE ([]: none). A picture that the
    update also has is written there (the game shows the update's copy), so rolling the update back would delete the edit
    while its undo record stays: Undo and Restore stock then refuse for good. An undo list that cannot be read or is
    locked stops the rollback with a plain sentence (it might hold edits that would be deleted)."""
    from . import suite_keep
    backups_dir = backups_dir or paths.app_path(paths.BACKUPS, 'suite')
    try:
        undo = suite_engine.read_undo(root, backups_dir)
    except OSError as err:
        raise SuiteError(MSG_OWN_EDITS_UNREADABLE, 'suite_edits_unreadable') from err
    if undo['problem']:
        raise SuiteError(MSG_OWN_EDITS_UNREADABLE, 'suite_edits_unreadable')
    try:
        out = []
        for entry, recipe in suite_keep.in_place(undo['entries']):
            if any(suite_common.norm_rel(rel).lower().startswith(UPDATE_FOLDER.lower() + '\\')
                   for rel in entry.get('toc_written') or ()):
                out.append(suite_keep.label_of(entry, recipe))
        return out
    except (SuiteError, OSError, KeyError, TypeError, ValueError) as err:
        raise SuiteError(MSG_OWN_EDITS_UNREADABLE, 'suite_edits_unreadable') from err


def rollback_update(root, backup='', *, processes=None, program_path=None, backups_dir=None):
    """Put the previous game-UPDATE back (or remove it when there was none). Never touches game/."""
    root_abs = _require_root(root)
    _require_update_gate(root_abs)
    if suite_engine.mods_installed_state(root_abs):
        raise SuiteError(MSG_MODS_PACKAGE, 'mods_installed')     # its files in game-UPDATE would be deleted
    own = own_edits_in_update(root_abs, backups_dir)
    if own:
        raise SuiteError(MSG_OWN_EDITS.format(what=', '.join(own)), 'suite_edits')     # the same for Overtime's own edits
    _check_processes(root_abs, processes, program_path)
    target = os.path.join(root_abs, UPDATE_FOLDER)
    if backup:
        _guard_path(backup)
        backup_abs = os.path.abspath(str(backup))
        if not os.path.isdir(backup_abs) or os.path.islink(backup_abs):
            raise SuiteError(MSG_BACKUP_MISSING.format(path=backup_abs), 'backup')
        if _is_reparse(os.lstat(backup_abs)):
            raise SuiteError(MSG_BACKUP_BAD.format(path=backup_abs), 'backup')
        if not is_update_backup(backup_abs, root_abs):
            raise SuiteError(MSG_BACKUP_BAD.format(path=backup_abs), 'backup')
        token = uuid.uuid4().hex[:10]
        old = os.path.join(root_abs, UPDATE_OLD_PREFIX + token)
        moved_old = False
        if os.path.lexists(target):
            if os.path.islink(target) or not os.path.isdir(target):
                raise SuiteError(MSG_BAD_ROOT, 'shape')
            try:
                os.rename(target, old)
                moved_old = True
            except OSError as exc:
                raise SuiteError(MSG_OLD_BACKUP_FAILED, 'swap') from exc
        try:
            os.rename(backup_abs, target)
        except OSError as exc:
            restored = True
            if moved_old:
                try:
                    os.rename(old, target)
                except OSError:
                    restored = False
            raise SuiteError(MSG_ROLLBACK_RESTORE_FAILED.format(backup=backup_abs) if not restored
                             else MSG_SWAP_FAILED, 'swap') from exc
        if moved_old:
            shutil.rmtree(old, ignore_errors=True)
        return {'ok': True, 'restored': True, 'removed': False, 'root': root_abs, 'path': target}
    removed = False
    if os.path.lexists(target):
        if os.path.islink(target) or not os.path.isdir(target):
            raise SuiteError(MSG_BAD_ROOT, 'shape')
        try:
            shutil.rmtree(target)
        except OSError as exc:
            raise SuiteError(f'The game-UPDATE folder could not be removed: {exc}.', 'rollback') from exc
        removed = True
    return {'ok': True, 'restored': False, 'removed': removed, 'root': root_abs, 'path': target}


def install_from_folder(folder, root, **kwargs):
    """Install an already extracted `game-UPDATE` folder (user's folder is left untouched)."""
    return place_update_folder(folder, root, **kwargs)


def find_orphan_staging(root):
    """Staging trees left directly under `root` by an interrupted update extraction."""
    if not root:
        return []
    root_abs = os.path.abspath(str(root))
    if _is_s_path(root_abs) or not os.path.isdir(root_abs):
        return []
    out = []
    try:
        names = os.listdir(root_abs)
    except OSError:
        return []
    for name in names:
        if not name.startswith(MSG_ORPHAN_STAGING):
            continue
        path = os.path.join(root_abs, name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode) and not os.path.islink(path) and not _is_reparse(st):
            out.append(path)
    return out


def cleanup_orphan_staging(root):
    """Remove plain `.ot24-update-*` staging folders left by a hard crash; returns removed paths."""
    removed = []
    for path in find_orphan_staging(root):
        try:
            shutil.rmtree(path)
            removed.append(path)
        except OSError:
            pass
    return removed


def install_from_pkg(pkg_path, root, *, runner=None, emulator=None, processes=None,
                     program_path=None, disk_usage=None, inspector=None, expected_patch=None,
                     expected_add=None, progress=None, cancelled=None, env=None, hash_file=None):
    """Inspect, stage-extract, verify and swap a user-supplied fake-signed US 1.60 PKG."""
    root_abs = _require_root(root)
    _require_update_gate(root_abs)
    pkg = _require_pkg(pkg_path)
    cleanup_orphan_staging(root_abs)
    _preflight(root_abs, processes, program_path, disk_usage)
    exe = _emulator_or_raise(emulator, env, runner)
    _cancel(cancelled)
    staging = tempfile.mkdtemp(prefix='.ot24-update-', dir=root_abs)
    try:
        extracted = extract_pkg(pkg, staging, target_root=root_abs, runner=runner,
                                emulator=exe, env=env, progress=progress, cancelled=cancelled)
        folder = extracted['folder']
        verify = verify_update_folder(folder, inspector=inspector, expected_patch=expected_patch,
                                      expected_add=expected_add, hash_file=hash_file)
        if not verify['ok']:
            raise SuiteError(verify['problem'], 'verify')
        _cancel(cancelled)
        _check_processes(root_abs, processes, program_path)
        token = uuid.uuid4().hex[:10]
        result = _swap_in(folder, root_abs, token)
        result['pkg'] = pkg
        result['source'] = pkg
        result['files'] = verify['checked']
        result['info'] = {k: extracted['info'].get(k) for k in
                          ('title_id', 'kind', 'app_ver', 'category', 'content_id', 'version', 'title')}
        return result
    finally:
        if os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)


def install_update(source, root, **kwargs):
    """Install either a US 1.60 PKG file or an extracted game-UPDATE folder."""
    if not source:
        raise SuiteError(MSG_NO_INPUT, 'no_input')
    _guard_path(source)
    if os.path.isdir(str(source)):
        return install_from_folder(source, root, **kwargs)
    if os.path.isfile(str(source)):
        return install_from_pkg(source, root, **kwargs)
    raise SuiteError(MSG_NO_INPUT, 'no_input')
