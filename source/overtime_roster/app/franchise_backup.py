"""Copies of Franchise saves (`BeAGM<n>`) before Play, listed in Settings and put back safely.

A copy is the whole save folder (DATA, INDEX, NAME, sce_sys) plus `copy.json`, written whole to a temp folder and
renamed in only when complete, so a power cut leaves no half copy that the list would show. Copies live under the
app's backups folder, one folder per build and save folder, so two builds never share them. `Put back` uses
nhl24_core.slots.swap_folder (the same lock, refusal while playing and swap as roster saves) and copies the save that
is there now first, so it can itself be taken back. The Settings builder owns this module.
"""
import hashlib
import json
import os
import re
import shutil
import time
import uuid

from nhl24_core import slots
from nhl24_core.errors import CoreError, GameRunningError, SaveError

from . import durable, paths

NAME = re.compile(r'BeAGM\d+')
NOTE = 'copy.json'
TEMP = '.tmp-'
KEEP = 10
MIN_FREE = 2 << 30          # bytes: under this free, Play skips the copy and says so


class CopyError(RuntimeError):
    """Nothing was copied or put back; the text is for the player."""


def _key(build):
    return hashlib.sha1(slots._home(build.save_dir).encode('utf-8')).hexdigest()[:16]


def root(build):
    """Where this build's and save folder's copies are kept (not made)."""
    return paths.app_path(paths.BACKUPS, 'franchises', build.id, _key(build))


def _hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _manifest(folder):
    """{relative path with '/': {sha256, size}} for every file under `folder` (empty when it cannot be listed)."""
    out = {}
    for top, _dirs, names in os.walk(folder):
        for name in names:
            path = os.path.join(top, name)
            rel = os.path.relpath(path, folder).replace(os.sep, '/')
            if rel == NOTE:
                continue
            try:
                size = os.path.getsize(path)
                out[rel] = {'sha256': _hash(path), 'size': size}
            except OSError:
                raise
    return out


def _read_note(folder):
    """The copy's note when it is whole and of the right shape, else None."""
    try:
        with open(os.path.join(folder, NOTE), encoding='utf-8') as f:
            note = json.load(f)
        if (not isinstance(note, dict) or not isinstance(note.get('build'), str) or not isinstance(note.get('savedata'), str)
                or not NAME.fullmatch(str(note.get('slot') or '')) or not isinstance(note.get('created'), (int, float))
                or note['created'] <= 0 or not isinstance(note.get('reason'), str)
                or not isinstance(note.get('files'), dict)):
            return None
        for rel, meta in note['files'].items():
            if (not isinstance(rel, str) or not isinstance(meta, dict) or not isinstance(meta.get('sha256'), str)
                    or not isinstance(meta.get('size'), int) or meta['size'] < 0):
                return None
        return note
    except (OSError, ValueError, TypeError):
        return None


def _complete(folder, note):
    """True when every file the note names is there with the size it had."""
    for rel, meta in note['files'].items():
        path = os.path.join(folder, rel.replace('/', os.sep))
        try:
            if not os.path.isfile(path) or os.path.getsize(path) != meta['size']:
                return False
        except OSError:
            return False
    return True


def _size_text(size):
    if size >= 1 << 30:
        return f'{size / (1 << 30):.1f} GB'
    if size >= 1 << 20:
        return f'{size / (1 << 20):.1f} MB'
    if size >= 1 << 10:
        return f'{size / (1 << 10):.0f} KB'
    return f'{size} B'


def _rows(root_dir, build, slot=None):
    """Valid, complete copies for this build and save folder, newest first."""
    try:
        names = os.listdir(root_dir)
    except OSError:
        return []
    out = []
    for name in names:
        if name.startswith(TEMP):
            continue
        folder = os.path.join(root_dir, name)
        note = _read_note(folder)
        if (note is None or note['build'] != build.id or note['savedata'] != slots._home(build.save_dir)
                or (slot is not None and note['slot'] != slot) or not _complete(folder, note)):
            continue
        out.append((note['created'], name, note, folder))
    out.sort(key=lambda x: (-x[0], x[1]))
    return out


def list_copies(build):
    """[{id, slot, label, created, when, size, size_text, reason, folder}], newest first. Read only."""
    if build is None:
        return []
    root_dir = root(build)
    rows = []
    for created, name, note, folder in _rows(root_dir, build):
        size = sum(meta['size'] for meta in note['files'].values())
        rows.append({'id': name, 'slot': note['slot'], 'label': note['slot'], 'created': note['created'],
                     'when': slots.when(note['created']), 'size': size, 'size_text': _size_text(size),
                     'reason': note['reason'], 'folder': folder})
    return rows


def adopt(old, new):
    """The copies of `old`'s saves are listed for `new` too, whose save folder is another one (tallmove). Copied, not moved."""
    for _created, name, note, folder in _rows(root(old), old):
        home = paths.app_dir(paths.BACKUPS, 'franchises', new.id, _key(new))
        final, temp = os.path.join(home, name), os.path.join(home, TEMP + uuid.uuid4().hex[:12])
        if os.path.lexists(final):
            continue
        shutil.copytree(folder, temp)
        with open(os.path.join(temp, NOTE), 'w', encoding='utf-8') as f:
            json.dump({**note, 'savedata': slots._home(new.save_dir)}, f)
        os.rename(temp, final)


def _prune(root_dir, slot, protect=None):
    """Drop copies of `slot` above KEEP, newest kept; never `protect` (the copy just made) or the last one."""
    # prune by reading notes directly for this slot
    try:
        names = os.listdir(root_dir)
    except OSError:
        return
    copies = []
    for name in names:
        if name.startswith(TEMP):
            continue
        folder = os.path.join(root_dir, name)
        note = _read_note(folder)
        if (note is None or note['slot'] != slot or not _complete(folder, note)):
            continue
        copies.append((note['created'], name, folder))
    copies.sort(key=lambda x: (-x[0], x[1]))
    keep = max(1, KEEP)
    for _created, name, folder in reversed(list(copies)):
        if len(copies) <= keep:
            break
        if name == protect:
            continue
        slots._remove_own(folder)
        copies.remove((_created, name, folder))


def _make_copy(build, slot, source, reason, manifest, prune=True, require_complete=True):
    """Copy `source` into a new complete copy folder; returns its id. Raises CopyError."""
    if require_complete and ('DATA' not in manifest or 'INDEX' not in manifest):
        raise CopyError(f'{slot} has no DATA and INDEX to copy.')
    root_dir = paths.app_dir(paths.BACKUPS, 'franchises', build.id, _key(build))
    now = time.time()
    stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
    name, n = f'{slot}_{stamp}', 1
    while os.path.lexists(os.path.join(root_dir, name)):
        n += 1
        name = f'{slot}_{stamp}_{n}'
    temp = os.path.join(root_dir, TEMP + uuid.uuid4().hex[:12])
    final = os.path.join(root_dir, name)
    try:
        shutil.copytree(source, temp)
        copied = _manifest(temp)
        if copied != manifest:
            raise CopyError(f'The copy of {slot} differs from the save, so it was left out.')
        for top, _dirs, names in os.walk(temp):
            for leaf in names:
                path = os.path.join(top, leaf)
                slots._writable(path)
                with open(path, 'rb+') as f:
                    os.fsync(f.fileno())
        note = {'build': build.id, 'savedata': slots._home(build.save_dir), 'slot': slot, 'created': now,
                'reason': reason, 'files': manifest}
        note_path = os.path.join(temp, NOTE)
        with open(note_path, 'w', encoding='utf-8') as f:
            json.dump(note, f)
            f.flush()
            os.fsync(f.fileno())
        os.rename(temp, final)
        durable.flush_dir(root_dir)
    except CopyError:
        slots._remove_own(temp)
        raise
    except (OSError, shutil.Error) as err:
        slots._remove_own(temp)
        raise CopyError(f'A Franchise copy of {slot} could not be made. Is the disk full?') from err
    if prune:
        _prune(root_dir, slot, protect=name)
    return name


def before_play(build):
    """Copy every changed Franchise save. Returns (copied slot names, one-line problem or ''); never raises for a bad save."""
    if build is None:
        return [], ''
    try:
        entries = sorted(n for n in os.listdir(build.save_dir)
                         if NAME.fullmatch(n) and os.path.isdir(os.path.join(build.save_dir, n))
                         and not slots.is_link(os.path.join(build.save_dir, n)))
    except OSError:
        return [], ''
    if not entries:
        return [], ''
    root_dir = root(build)
    latest = {}
    for _created, name, note, _folder in _rows(root_dir, build):
        latest.setdefault(note['slot'], note)
    changed = []
    for slot in entries:
        source = os.path.join(build.save_dir, slot)
        try:
            manifest = _manifest(source)
        except OSError:
            return [], f'A Franchise copy of {slot} could not be made: its files could not be read.'
        old = latest.get(slot)
        if old is not None and old['files'] == manifest:
            continue
        changed.append((slot, source, manifest))
    if not changed:
        return [], ''
    try:
        free = shutil.disk_usage(paths.app_home()).free
    except OSError:
        return [], 'Franchise copies were skipped: Windows did not say how much disk space is free.'
    if free < MIN_FREE:
        return [], 'Franchise copies were skipped: less than 2 GB is free.'
    copied, problem = [], ''
    for slot, source, manifest in changed:
        try:
            _make_copy(build, slot, source, 'play', manifest)
        except CopyError as err:
            problem = str(err)
            break
        copied.append(slot)
    return copied, problem


def put_back(build, ident):
    """Put copy `ident` back into `build`'s save folder. Copies the save there now first. Returns {slot, backup}."""
    if build is None or not ident or os.path.basename(ident) != ident or ident.startswith(TEMP):
        raise CopyError('There is no such Franchise copy.')
    root_dir = root(build)
    folder = os.path.join(root_dir, ident)
    note = _read_note(folder)
    if (note is None or note['build'] != build.id or note['savedata'] != slots._home(build.save_dir)):
        raise CopyError('That Franchise copy is not there any more.')
    slot = note['slot']
    if not _complete(folder, note):
        raise CopyError('That Franchise copy is not complete any more, so it was not put back.')
    try:
        if _manifest(folder) != note['files']:
            raise CopyError('That Franchise copy is damaged, so it was not put back.')
    except OSError as err:
        raise CopyError('That Franchise copy could not be read, so it was not put back.') from err
    try:
        slots.refuse_while_playing()
    except GameRunningError:
        raise CopyError('NHL 24 is running. Close it first, then put a Franchise copy back.') from None
    except SaveError:
        raise CopyError('Windows did not say whether NHL 24 is running, so nothing was put back.') from None
    target = os.path.join(build.save_dir, slot)
    if os.path.lexists(target) and (slots.is_link(target) or not os.path.isdir(target)):
        raise CopyError(f'{slot} is a link to another folder, so it was not put back.')
    backup_id = ''
    try:
        if os.path.isdir(target):
            backup_id = _make_copy(build, slot, target, 'before put back', _manifest(target), prune=False,
                                   require_complete=False)
        slots.swap_folder(folder, build.save_dir, slot, skip=(NOTE,))
    except CoreError as err:
        raise CopyError(str(err)) from None
    except OSError as err:
        raise CopyError(f'{slot} was not put back. Is the disk full?') from err
    _prune(root_dir, slot, protect=backup_id or None)
    return {'slot': slot, 'backup': backup_id}
