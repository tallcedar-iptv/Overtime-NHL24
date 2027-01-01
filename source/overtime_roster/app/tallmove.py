"""Saves and settings from `emulator\\dist` (the Tallcedar-native folder up to 0.2.0) into `emulator\\Tallcedar-native`, on the
player's press. The old folder is only read and stays. What the new one had goes to the backups folder first, and the
marker that makes the app use the new folder (builds.MOVED) is written last: a copy that stops half way changes nothing
of what the app uses."""
import json
import os
import shutil
import stat
import time

from . import builds, configfile, durable, franchise_backup, ghrelease as gh, paths

SKIP_DIRS = ('log',)                                        # in user\: the emulator's logs
SHIPPED = os.path.join('patches', 'nhl24.xml')              # the new release's game patches stay


class MoveError(RuntimeError):
    """Nothing the app uses was changed; the text is for the player."""


def _files(user):
    """[path relative to `user`] of every file to carry over."""
    def stop(err):
        raise err
    out = []
    for top, dirs, names in os.walk(user, onerror=stop):
        if top == user:
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        out += [os.path.relpath(os.path.join(top, n), user) for n in names if n != builds.MOVED]
    return out


def _copy(source, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    temp = dest + '.ot24-new'
    shutil.copy2(source, temp)
    os.chmod(temp, stat.S_IREAD | stat.S_IWRITE)      # a read-only save must still be flushed, and written to later
    durable.flush(temp)
    if gh.sha256_of(temp) != gh.sha256_of(source):
        os.remove(temp)
        raise MoveError(f'{os.path.basename(dest)} could not be copied without damage.')
    if os.path.exists(dest):
        os.chmod(dest, stat.S_IREAD | stat.S_IWRITE)   # an earlier read-only save must still be replaced
    durable.replace(temp, dest)


def _backup_dir():
    """A new backup folder for this copy: a second copy in the same second must not reuse the first one."""
    root = paths.app_dir(paths.BACKUPS, 'tallcedar-move')
    stamp = time.strftime('%Y%m%d-%H%M%S')
    folder = os.path.join(root, stamp)
    n = 2
    while os.path.exists(folder):
        folder = os.path.join(root, f'{stamp}-{n}')
        n += 1
    os.makedirs(folder, exist_ok=True)
    return folder


def _game_free():
    why = configfile.blocked()
    if why:
        raise MoveError('NHL 24 is running. Close it first, then copy.')


def copy_across(old, new):
    """Copy `old`\\user into `new`\\user. Returns the folder with what `new` had before ('' when it had nothing)."""
    _game_free()
    source, target = os.path.join(old, 'user'), os.path.join(new, 'user')
    try:
        files, there = _files(source), _files(target) if os.path.isdir(target) else []
        os.makedirs(target, exist_ok=True)
        gh.room_for(new, sum(os.path.getsize(os.path.join(source, n)) for n in files))
        backup = ''
        if there:
            backup = _backup_dir()
            gh.room_for(backup, sum(os.path.getsize(os.path.join(target, n)) for n in there))
            for name in there:
                _copy(os.path.join(target, name), os.path.join(backup, 'user', name))
        for name in files:
            if os.path.normcase(name) == os.path.normcase(SHIPPED) and os.path.isfile(os.path.join(target, name)):
                continue
            _game_free()
            _copy(os.path.join(source, name), os.path.join(target, name))
        was, now = builds.read(old, builds.VRAM), builds.read(new, builds.VRAM)
        if was and now and was.eboot and os.path.normcase(was.eboot) != os.path.normcase(now.eboot):
            # the game was found from the old folder itself (its own game folder): it stays there, and is named
            with open(os.path.join(target, 'game_path.txt'), 'wb') as f:
                f.write((was.eboot + '\r\n').encode('utf-8'))
        if was and now:
            franchise_backup.adopt(was, builds.read(new, builds.VRAM))
        with open(os.path.join(target, builds.MOVED), 'w', encoding='utf-8') as f:
            json.dump({'from': old, 'when': time.time()}, f)
            f.flush()
            os.fsync(f.fileno())
    except gh.ReleaseError as err:
        raise MoveError(str(err)) from None
    except (OSError, shutil.Error, franchise_backup.CopyError) as err:
        raise MoveError(f'Your saves and settings could not all be copied ({getattr(err, "strerror", None) or err}). '
                        'The old folder is as it was, and the app goes on using it.') from None
    return backup
