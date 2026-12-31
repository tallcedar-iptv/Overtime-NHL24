"""Writing a build's own settings files (user\\config.json, user\\input_config\\*.ini, user\\game_path.txt). The Settings builder owns
this module.

Every write goes through `write`: never while NHL 24 runs (it reads these files at its start and may write them back), never
over a file that changed since the page read it, a copy of the old file first, then whole or not at all.
"""
import glob
import hashlib
import os
import threading
import time

from . import durable, paths, procs

KEPT = 5                # the newest copies of each file, besides the very first one
TEMP = '.overtime-new'
_lock = threading.RLock()


class SettingsError(ValueError):
    """Nothing was written; the text is for the player."""


class ChangedError(SettingsError):
    """The file is not the one the page showed."""


def load(path):
    """(bytes, rev): the file as it is now. A file that is not there is (None, '')."""
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except FileNotFoundError:
        return None, ''
    except OSError as err:
        raise SettingsError(f'{os.path.basename(path)} cannot be read ({err.strerror or err}).') from None
    return data, hashlib.sha1(data).hexdigest()


def blocked():
    """Why nothing may be written now, or ''."""
    try:
        if procs.game_running():
            return 'Close NHL 24 first: it reads its settings when it starts and may write over them.'
    except OSError:
        return 'Windows did not say whether NHL 24 is running, so nothing can be changed now.'
    return ''


def backups(build_id):
    return paths.app_dir(paths.BACKUPS, 'settings', build_id)


def keep(path, data, build_id):
    """A copy of the file before its first change by this app (kept for good), and of the newest few before a change."""
    folder, name = backups(build_id), os.path.basename(path)
    first = os.path.join(folder, f'first-{name}')
    if not os.path.exists(first):
        _whole(first, data)
        return first
    now = time.time_ns()
    while True:                 # Windows' clock stands still for up to 16 ms: never write over another copy
        dest = os.path.join(folder, f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now // 10**9))}-{now % 10**9:09d}-{name}")
        if not os.path.exists(dest):
            break
        now += 1
    _whole(dest, data)
    old = sorted(p for p in glob.glob(os.path.join(glob.escape(folder), f'*-{glob.escape(name)}'))
                 if os.path.basename(p)[:1].isdigit())
    for p in old[:-KEPT]:
        try:
            os.remove(p)
        except OSError:
            pass
    return dest


def _whole(path, data):
    """Write beside the file, read it back, then swap it in."""
    temp = path + TEMP
    try:
        with open(temp, 'wb') as f:
            f.write(data)
        with open(temp, 'rb') as f:
            if f.read() != data:
                raise OSError('the new file does not read back as it was written')
        durable.replace(temp, path)
    finally:
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass


def write(build, path, data, rev):
    """Put `data` (bytes; None: take the file away) at `path` in the build's user folder. `rev`: what the caller read.
    Returns the new rev. SettingsError / ChangedError: nothing was changed."""
    if not os.path.isdir(build.user_dir):
        raise SettingsError(f'{build.name} has no user folder, so there is nowhere to keep its settings.')
    with _lock:
        why = blocked()
        if why:
            raise SettingsError(why)
        old, now = load(path)
        if now != rev:
            raise ChangedError(f'{os.path.basename(path)} was changed outside this app meanwhile. It is loaded again: look at it, '
                               'then change it once more.')
        if old == data:
            return now
        try:
            if old is not None:
                keep(path, old, build.id)
            if data is None:
                os.remove(path)
                return ''
            os.makedirs(os.path.dirname(path), exist_ok=True)
            _whole(path, data)
        except OSError as err:
            raise SettingsError(f'{os.path.basename(path)} could not be written, so it is as it was ({err.strerror or err}).') from None
        return hashlib.sha1(data).hexdigest()
