"""Suite mod library: mod files under the app's mods/suite folder, history, listing and apply planning.

Headless and stdlib only; no network, no game writes. Mod files are JSON (format 1) holding texture
replacements and optional legacy entries. Applying them is a pure plan_apply plus suite_texture's
pure plan_textures; suite_engine.write_transaction is the only writer. Credit: Centre Ice Mods for
the mod file layout and history behaviour.
"""
import json
import os
import re
import time

from . import paths, suite_common
from .suite_common import SuiteError

MOD_FORMAT = 1
MOD_KINDS = ('textures', 'legacy', 'rosters')
MOD_LIST_CAP = 200
MOD_MAX_BYTES = 4 * 1024 * 1024
MOD_HISTORY_KEEP = 30

MSG_MOD_UNREADABLE = 'The mod file could not be read: {name}.'
MSG_MOD_MISSING = 'That mod is not in the list.'
MSG_BASE_COEFF = 'Base coeff sheets stay stock: {slots}.'
MSG_MISSING_FILES = 'Some files in the mod list are missing: {names}.'
MSG_LEGACY = ('This mod list has legacy file changes that this version cannot apply. Remove them or '
              'use the Scorebug or Teams & DB pages.')
MSG_EMPTY_PLAN = 'Nothing in the mod list changes the game.'

_BAD_CHARS = '\\/:*?"<>|'
_RESERVED_NAMES = frozenset(
    ['CON', 'PRN', 'AUX', 'NUL']
    + [f'COM{i}' for i in range(1, 10)]
    + [f'LPT{i}' for i in range(1, 10)]
)


def _bad(name):
    return SuiteError(MSG_MOD_UNREADABLE.format(name=name), 'mod_read')


def _mods_dir(folder=None):
    if folder is not None:
        return os.fspath(folder)
    return paths.app_path('mods', 'suite')


def _history_dir(folder=None):
    return os.path.join(_mods_dir(folder), 'history')


def sanitize_name(name):
    """Sanitise a mod name into a safe Windows file name stem (reserved names get a trailing _)."""
    text = '' if name is None else str(name)
    for ch in _BAD_CHARS:
        text = text.replace(ch, '_')
    text = text.strip().rstrip('. ').strip()
    if not text:
        text = 'mod'
    base, dot, rest = text.partition('.')
    if base.strip().upper() in _RESERVED_NAMES:
        base = base + '_'
        text = base + (dot + rest if dot else '')
    return text


def mods_dir():
    """The folder holding Suite mod files (not created by this call)."""
    return _mods_dir()


def history_dir():
    """The folder holding mod history copies (not created by this call)."""
    return _history_dir()


def mod_path_for(name, *, folder=None):
    """Absolute path of the mod file for a mod name (sanitised; never joins user path parts)."""
    return os.path.join(_mods_dir(folder), sanitize_name(name) + '.json')


def _normalize_replacement(raw, fallback_name):
    if not isinstance(raw, dict):
        raise _bad(fallback_name)
    slot = raw.get('slot')
    if not isinstance(slot, str) or not slot:
        raise _bad(fallback_name)
    source = raw.get('source')
    if source is not None:
        if isinstance(source, os.PathLike):
            source = os.fspath(source)
        if not isinstance(source, str):
            raise _bad(fallback_name)
    entry = {'slot': slot, 'source': source}
    layers_raw = raw.get('layers')
    if layers_raw is not None:
        if not isinstance(layers_raw, dict):
            raise _bad(fallback_name)
        layers = {}
        for key, value in layers_raw.items():
            if isinstance(value, os.PathLike):
                value = os.fspath(value)
            if not isinstance(value, str):
                raise _bad(fallback_name)
            layers[str(key)] = value
        if layers:
            entry['layers'] = layers
    return entry


def _normalize_mod(data, fallback_name, *, require_format=False):
    """Validate and normalise a mod file dict (format 1); raises the pinned unreadable message."""
    if not isinstance(data, dict):
        raise _bad(fallback_name)
    if require_format and 'format' not in data:
        raise _bad(fallback_name)
    fmt = data.get('format', MOD_FORMAT)
    if isinstance(fmt, bool) or not isinstance(fmt, int) or fmt != MOD_FORMAT:
        raise _bad(fallback_name)
    raw_name = data.get('name')
    if raw_name is None or str(raw_name).strip() == '':
        name = sanitize_name(fallback_name)
    else:
        if not isinstance(raw_name, str):
            raise _bad(fallback_name)
        name = sanitize_name(raw_name)
    kind = data.get('kind')
    if kind is None or kind == '':
        kind = 'textures'
    if not isinstance(kind, str) or kind not in MOD_KINDS:
        raise _bad(fallback_name)
    comment = data.get('comment')
    if comment is None:
        comment = ''
    if not isinstance(comment, str):
        raise _bad(fallback_name)
    saved = data.get('saved')
    if saved is None:
        saved = ''
    if not isinstance(saved, str):
        raise _bad(fallback_name)
    reps_raw = data.get('replacements')
    if reps_raw is None:
        reps_raw = []
    if not isinstance(reps_raw, list):
        raise _bad(fallback_name)
    replacements = [_normalize_replacement(item, fallback_name) for item in reps_raw]
    legacy_raw = data.get('legacy')
    if legacy_raw is None:
        legacy_raw = []
    if not isinstance(legacy_raw, list):
        raise _bad(fallback_name)
    legacy = []
    for item in legacy_raw:
        if not isinstance(item, dict):
            raise _bad(fallback_name)
        nm = item.get('name')
        src = item.get('source')
        if nm is None:
            nm = ''
        if src is None:
            src = ''
        if not isinstance(nm, str) or not isinstance(src, str):
            raise _bad(fallback_name)
        legacy.append({'name': nm, 'source': src})
    return {
        'format': MOD_FORMAT,
        'name': name,
        'kind': kind,
        'comment': comment,
        'saved': saved,
        'replacements': replacements,
        'legacy': legacy,
    }


def _stored_name(path, fallback):
    try:
        stem = os.path.splitext(os.path.basename(path))[0]
    except Exception:  # noqa: BLE001
        stem = fallback
    return stem or fallback


def _read_mod_path(path, *, name=None):
    """Read and validate one mod JSON file; bounded to MOD_MAX_BYTES."""
    label = name if name is not None else _stored_name(path, 'mod')
    limit = int(MOD_MAX_BYTES)
    raw = None
    try:
        if not os.path.isfile(path):
            raise _bad(label)
        if os.path.getsize(path) > limit:
            raise _bad(label)
        with open(path, 'rb') as f:
            raw = f.read(limit + 1)
        if len(raw) > limit:
            raise _bad(label)
        text = raw.decode('utf-8-sig')
        obj = json.loads(text)
    except SuiteError:
        raise
    except (OSError, UnicodeDecodeError, ValueError, TypeError, RecursionError, MemoryError):
        raise _bad(label)
    return _normalize_mod(obj, label, require_format=True)


def _replacement_paths(replacement):
    """Every source picture path referenced by one replacement entry (source + layers)."""
    out = []
    if not isinstance(replacement, dict):
        return out
    source = replacement.get('source')
    if source is not None:
        out.append(source)
    layers = replacement.get('layers')
    if isinstance(layers, dict):
        for value in layers.values():
            if value is not None:
                out.append(value)
    return out


def _missing_for(data):
    missing = set()
    for rep in data.get('replacements') or []:
        for path in _replacement_paths(rep):
            try:
                text = os.fspath(path)
            except TypeError:
                text = str(path)
            if not isinstance(text, str) or not text or not os.path.isfile(text):
                missing.add(text if isinstance(text, str) else str(text))
    return sorted(missing)


def _scan_mod_files(folder=None):
    """[(basename, path, mod_dict)] for the listed mod files (bounded, sorted by filename)."""
    base = _mods_dir(folder)
    if not os.path.isdir(base):
        return []
    cap = max(0, int(MOD_LIST_CAP))
    names = []
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return []
    for entry in entries:
        if not entry.lower().endswith('.json'):
            continue
        path = os.path.join(base, entry)
        if not os.path.isfile(path):
            continue
        names.append(entry)
        if len(names) >= cap:
            break
    result = []
    for entry in names:
        path = os.path.join(base, entry)
        label = entry[:-5] if entry.lower().endswith('.json') else entry
        data = _read_mod_path(path, name=label)
        result.append((entry, path, data))
    return result


def list_mods(*, folder=None):
    """List mod files sorted by saved time then name, each with a dynamic `missing` path list."""
    items = []
    for _entry, _path, data in _scan_mod_files(folder):
        item = dict(data)
        item['missing'] = _missing_for(data)
        items.append(item)
    items.sort(key=lambda m: (str(m.get('saved', '')), str(m.get('name', ''))))
    return items


def load_mod(name, *, folder=None):
    """Load one mod by name (sanitised, resolved under mods/suite); None if the file is absent."""
    path = mod_path_for(name, folder=folder)
    if not os.path.isfile(path):
        return None
    return _read_mod_path(path, name=sanitize_name(name))


def load_file(path):
    """Load one mod file by path (raises the pinned unreadable message on corrupt/invalid JSON)."""
    return _read_mod_path(path)


def _history_re(base):
    return re.compile(r'^' + re.escape(base) + r'\.(\d{8}-\d{6})(?:-(\d+))?\.json$')


def _history_key(name, base):
    match = _history_re(base).match(name)
    if not match:
        return (0, '', 0, name)
    return (1, match.group(1), int(match.group(2) or 0), name)


def _prune_history(hist_dir, base):
    keep = max(0, int(MOD_HISTORY_KEEP))
    try:
        names = [n for n in os.listdir(hist_dir) if _history_re(base).match(n)]
    except OSError:
        return
    names.sort(key=lambda n: _history_key(n, base))
    excess = len(names) - keep
    for name in names[:max(0, excess)]:
        try:
            os.remove(os.path.join(hist_dir, name))
        except OSError:
            pass


def _archive_history(existing_path, folder=None):
    hist_dir = _history_dir(folder)
    try:
        os.makedirs(hist_dir, exist_ok=True)
    except OSError:
        return
    base = os.path.splitext(os.path.basename(existing_path))[0]
    try:
        with open(existing_path, 'rb') as f:
            old = f.read()
    except OSError:
        return
    try:
        mtime = os.path.getmtime(existing_path)
    except OSError:
        mtime = time.time()
    stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(mtime))
    max_seq = -1
    try:
        for name in os.listdir(hist_dir):
            match = _history_re(base).match(name)
            if match:
                max_seq = max(max_seq, int(match.group(2) or 0))
    except OSError:
        max_seq = -1
    seq = max_seq + 1
    while True:
        suffix = f'-{seq}' if seq else ''
        target = os.path.join(hist_dir, f'{base}.{stamp}{suffix}.json')
        if not os.path.exists(target):
            break
        seq += 1
    try:
        suite_common.write_atomic(target, old)
    except OSError:
        return
    _prune_history(hist_dir, base)


def save_mod(file, *, folder=None, now=None):
    """Save a mod file (format 1) under mods/suite; archives the previous file into history (30)."""
    if isinstance(file, (str, os.PathLike)):
        data = load_file(file)
    else:
        data = file
    fallback = 'mod'
    if isinstance(data, dict):
        try:
            fallback = sanitize_name(data.get('name') or 'mod')
        except Exception:  # noqa: BLE001
            fallback = 'mod'
    normalized = _normalize_mod(data, fallback)
    normalized['saved'] = str(now) if now is not None else time.strftime('%Y-%m-%d %H:%M:%S')
    base = _mods_dir(folder)
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, normalized['name'] + '.json')
    if os.path.isfile(path):
        _archive_history(path, folder)
    payload = json.dumps(normalized, ensure_ascii=False, indent=2).encode('utf-8')
    suite_common.write_atomic(path, payload)
    return normalized


def delete_mod(name, *, folder=None):
    """Delete a listed mod file by sanitised basename; history is kept."""
    wanted = sanitize_name(name) + '.json'
    wanted_key = os.path.normcase(wanted)
    for entry, path, data in _scan_mod_files(folder):
        if os.path.normcase(entry) == wanted_key:
            try:
                os.remove(path)
            except OSError:
                raise
            return {'name': data.get('name', sanitize_name(name)), 'deleted': True}
    raise SuiteError(MSG_MOD_MISSING, 'mod_missing')


def _coerce_mod(item):
    if isinstance(item, dict):
        return item
    if isinstance(item, str):
        loaded = load_mod(item)
        if loaded is None:
            raise SuiteError(MSG_MOD_MISSING, 'mod_missing')
        return loaded
    raise SuiteError(MSG_MOD_UNREADABLE.format(name='mod'), 'mod_read')


def _int_or_raw(key):
    try:
        if isinstance(key, bool):
            raise ValueError('bool')
        return int(key)
    except (TypeError, ValueError):
        return key


def plan_apply(mods, root, index, *, oodle=None):
    """Build the pure apply plan for a list of mods.

    Dedupes replacements by slot (last listed mod wins) and returns the Source+Layers specs once
    per slot plus the legacy entries; conflicts between chunks are detected later in plan_textures.
    No writes happen here.
    """
    del root, index, oodle
    if mods is None:
        items = []
    elif isinstance(mods, (dict, str)):
        items = [mods]
    else:
        items = list(mods)
    selected = [_coerce_mod(item) for item in items]

    dedupe = {}
    legacy = []
    has_legacy = False
    for mod in selected:
        for entry in mod.get('legacy') or []:
            legacy.append(entry)
            has_legacy = True
        for raw in mod.get('replacements') or []:
            if not isinstance(raw, dict):
                continue
            slot = str(raw.get('slot', ''))
            source = raw.get('source')
            layers_raw = raw.get('layers') or {}
            layers = {}
            if isinstance(layers_raw, dict):
                for key, value in layers_raw.items():
                    layers[_int_or_raw(key)] = value
            dedupe[slot] = {'source': source, 'layers': layers}

    base_slots = sorted({slot for slot in dedupe if slot.lower().endswith('_base_coeff')})
    missing = []
    seen_missing = set()
    sources = 0
    for slot, spec in dedupe.items():
        for path in _replacement_paths(spec):
            sources += 1
            try:
                text = os.fspath(path)
            except TypeError:
                text = str(path)
            if not isinstance(text, str) or not text or not os.path.isfile(text):
                if text not in seen_missing:
                    seen_missing.add(text)
                    missing.append(text)

    if base_slots:
        raise SuiteError(MSG_BASE_COEFF.format(slots=', '.join(base_slots)), 'base_coeff')
    if missing:
        raise SuiteError(MSG_MISSING_FILES.format(names=', '.join(sorted(missing))), 'missing')
    if has_legacy:
        raise SuiteError(MSG_LEGACY, 'legacy')
    if not dedupe:
        raise SuiteError(MSG_EMPTY_PLAN, 'empty_plan')

    replacements = [(slot, spec) for slot, spec in dedupe.items()]
    return {'replacements': replacements, 'legacy': legacy, 'sources': sources}
