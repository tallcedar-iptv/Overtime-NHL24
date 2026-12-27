"""The Utah Mammoth texture bundle shipped inside Overtime (assets/utah, no network).

The manifest pins every file's size and SHA-256; MANIFEST_SHA256 pins the exact manifest bytes so replacing a texture
and the manifest together cannot silently change the bundle. Tests point DIR at a tiny fixture bundle.
"""
import hashlib
import json
import os
import shutil

from . import durable

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(PACKAGE_DIR, 'assets', 'utah')
BUNDLE_ID = 'utah-1'
MANIFEST_NAME = 'manifest.json'
MANIFEST_SHA256 = '5141ea0ff372af8f5d2832cb10e8308ba2ea0a7d1de22b8da36798b45a323208'
STAGED_SUFFIX = '.ot24-new'


class BundleError(Exception):
    """The bundled Utah textures are missing or damaged (plain player-facing message)."""


def _bad(detail):
    raise BundleError("Overtime's bundled Utah textures are missing or damaged "
                      f'({detail}). Reinstall Overtime. Nothing was changed.')


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _load_manifest(folder=None):
    base = os.fspath(folder) if folder else DIR
    path = os.path.join(base, MANIFEST_NAME)
    try:
        with open(path, 'rb') as f:
            raw = f.read(2 << 20)
    except OSError as exc:
        _bad('manifest.json is missing')
    raw = raw.replace(b'\r\n', b'\n')      # git on Windows may check the file out with other line endings: the same list
    if MANIFEST_SHA256 and hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        _bad('manifest.json does not match this Overtime build')
    try:
        data = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        _bad('manifest.json could not be read')
    if not isinstance(data, dict) or data.get('bundle') != BUNDLE_ID or not isinstance(data.get('files'), list):
        _bad('manifest.json is not valid')
    files = data['files']
    if not files:
        _bad('manifest.json has no textures')
    out = []
    seen = set()
    for item in files:
        if not isinstance(item, dict):
            _bad('manifest.json is not valid')
        name = item.get('name')
        size = item.get('size')
        sha = item.get('sha256')
        if (not isinstance(name, str) or not name.lower().endswith('.dds')
                or os.path.basename(name) != name or name in ('.', '..')
                or '/' in name or '\\' in name):
            _bad('a texture name in manifest.json is not safe')
        key = name.lower()
        if key in seen:
            _bad('manifest.json lists a texture twice')
        seen.add(key)
        if (not isinstance(size, int) or isinstance(size, bool) or size <= 0
                or not isinstance(sha, str) or len(sha) != 64
                or any(ch not in '0123456789abcdef' for ch in sha.lower())):
            _bad(f'manifest.json entry {name} is not valid')
        out.append({'name': name, 'size': size, 'sha256': sha.lower(),
                    'path': os.path.join(base, name)})
    return out


def entries(*, verify_hashes=True):
    """Validated manifest entries [{name,size,sha256,path}]; raises BundleError when missing/damaged."""
    out = _load_manifest()
    for item in out:
        try:
            st = os.stat(item['path'])
        except OSError:
            _bad(f'{item["name"]} is missing')
        if not os.path.isfile(item['path']) or st.st_size != item['size']:
            _bad(f'{item["name"]} has the wrong size')
        if verify_hashes:
            try:
                digest = _sha256_file(item['path'])
            except OSError:
                _bad(f'{item["name"]} could not be read')
            if digest != item['sha256']:
                _bad(f'{item["name"]} is damaged')
    return out


def quick_status(folder):
    """Cheap target check (names + sizes, no hashing): {complete, missing, wrong_size, extra}."""
    entries_ = _load_manifest()
    want = {item['name'].lower(): item for item in entries_}
    have = {}
    try:
        for name in os.listdir(folder):
            if name.lower().endswith('.dds') and os.path.isfile(os.path.join(folder, name)):
                have[name.lower()] = name
    except OSError:
        have = {}
    missing = []
    wrong = []
    for key, item in sorted(want.items()):
        if key not in have:
            missing.append(item['name'])
            continue
        try:
            size = os.path.getsize(os.path.join(folder, have[key]))
        except OSError:
            size = -1
        if size != item['size']:
            wrong.append(item['name'])
    extra = sorted(have[k] for k in have if k not in want)
    return {'complete': not missing and not wrong, 'missing': missing,
            'wrong_size': wrong, 'extra': extra}


def _is_bundle_file(path, item):
    """True when `path` holds exactly the bundle's bytes for `item`."""
    try:
        return os.path.isfile(path) and os.path.getsize(path) == item['size'] and _sha256_file(path) == item['sha256']
    except OSError:
        return False


def _keep_copy(source, backup):
    tmp_b = backup + STAGED_SUFFIX
    try:
        shutil.copyfile(source, tmp_b)
        durable.flush(tmp_b)
        durable.replace(tmp_b, backup)
    finally:
        try:
            os.remove(tmp_b)
        except OSError:
            pass


def sync_folder(folder, entries_, backup_dir=None):
    """Copy/repair the bundle into `folder` atomically; returns added/repaired/unchanged/backed_up/extra lists.

    When `backup_dir` is given, a file that already exists with different bytes is copied there first so
    restore_folder can put the player's previous file back. When an older backup of that name is still there (the
    player put their own file over the Utah one since), the older backup is kept beside it as `<name>.<sha>.older`, so
    no file of the player's is ever lost."""
    os.makedirs(folder, exist_ok=True)
    added, repaired, unchanged, backed_up = [], [], [], []
    for item in entries_:
        dest = os.path.join(folder, item['name'])
        if _is_bundle_file(dest, item):
            unchanged.append(item['name'])
            continue
        existed = os.path.exists(dest)
        if existed and backup_dir:
            os.makedirs(backup_dir, exist_ok=True)
            backup = os.path.join(backup_dir, item['name'])
            if not os.path.isfile(backup):
                _keep_copy(dest, backup)
                backed_up.append(item['name'])
            else:
                old = _sha256_file(backup)
                if old != _sha256_file(dest):
                    older = os.path.join(backup_dir, f"{item['name']}.{old[:16]}.older")
                    if not os.path.isfile(older):
                        _keep_copy(backup, older)
                    _keep_copy(dest, backup)
                    backed_up.append(item['name'])
        staged = dest + STAGED_SUFFIX
        try:
            shutil.copyfile(item['path'], staged)
            durable.flush(staged)
            if os.path.getsize(staged) != item['size'] or _sha256_file(staged) != item['sha256']:
                _bad(f'{item["name"]} could not be copied without damage')
            durable.replace(staged, dest)
        finally:
            try:
                os.remove(staged)
            except OSError:
                pass
        (repaired if existed else added).append(item['name'])
    want = {item['name'].lower() for item in entries_}
    extra = []
    try:
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith('.dds') and name.lower() not in want:
                extra.append(name)
    except OSError:
        pass
    return {'added': added, 'repaired': repaired, 'unchanged': unchanged,
            'backed_up': backed_up, 'extra': extra}


def restore_folder(folder, entries_, backup_dir=None):
    """Undo a Utah bundle copy: restore backed-up originals and remove bundle files that Overtime wrote.

    Only a file that is still the bundle's own (or is gone) is undone: a file the player put over the Utah one since
    stays, and so does its backup, for a later Restore. A backup that was put back is used up and goes, so the next
    Apply backs up whatever is there then."""
    restored, removed, skipped = [], [], []
    for item in entries_:
        dest = os.path.join(folder, item['name'])
        backup = os.path.join(backup_dir, item['name']) if backup_dir else ''
        if backup and os.path.isfile(backup):
            if os.path.lexists(dest) and not _is_bundle_file(dest, item):
                skipped.append(item['name'])
                continue
            staged = dest + STAGED_SUFFIX
            try:
                shutil.copyfile(backup, staged)
                durable.flush(staged)
                durable.replace(staged, dest)
            finally:
                try:
                    os.remove(staged)
                except OSError:
                    pass
            try:
                os.remove(backup)
            except OSError:
                pass
            restored.append(item['name'])
            continue
        try:
            if not os.path.isfile(dest):
                continue
            if os.path.getsize(dest) == item['size'] and _sha256_file(dest) == item['sha256']:
                os.remove(dest)
                removed.append(item['name'])
            else:
                skipped.append(item['name'])
        except OSError:
            skipped.append(item['name'])
    return {'restored': restored, 'removed': removed, 'skipped': skipped}
