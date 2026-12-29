"""Roster slots on disk: list them, back them up, and swap a finished new slot in for the old one."""
import contextlib
import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import tempfile
import time
import uuid

from . import codec
from .errors import GameRunningError, SaveError, SlotError

SLOTS = 15              # NHL 19 lists RosterCustom0-14; NHL 24 is taken to do the same
NAME = re.compile(r'RosterCustom(\d+)')
FRANCHISE = re.compile(r'BeAGM\d+')
FRANCHISE_SLOTS = 15        # BeAGM0 to BeAGM14: BeAGM15 and up are the game's backups, never written
GAME = 'nhl24.exe'
NEW, OLD = '.overtime-new-', '.overtime-old-'
INTENT = '.overtime-saving-'        # says which old folder belongs to a slot while it is being swapped
LOCK_WAIT = 10.0
NOTE = 'backup.json'
PARTS = ('DATA', 'INDEX', 'NAME')
BUSY = 'Another Overtime window is saving to this save folder. Try again in a moment.'


def app_dir(part):
    """The app's own folder (as overtime_roster.app.paths has it), for callers that name none."""
    home = os.environ.get('OT24_APP_DIR')
    if not home:
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
        home = os.path.join(base, 'OvertimeNHL24')
    return os.path.join(home, part)


# --- the game --------------------------------------------------------------------------------------
def process_names():
    """Lower-case program names of the running processes (Windows; [] elsewhere)."""
    if os.name != 'nt':
        return []
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                    ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                    ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                    ('pcPriClassBase', wintypes.LONG), ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if snap in (None, ctypes.c_void_p(-1).value):
        raise OSError('the list of running programs is not available')
    names, e = [], Entry()
    e.dwSize = ctypes.sizeof(Entry)
    try:
        more = k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            names.append(e.szExeFile.lower())
            more = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return names


def game_running():
    return GAME in process_names()


def refuse_while_playing():
    try:
        running = game_running()
    except OSError as e:
        raise SaveError('Windows does not say whether NHL 24 is running, so nothing was saved. Try again.',
                        detail=f'{type(e).__name__}: {e}') from None
    if running:
        raise GameRunningError('NHL 24 is running. Close it first, then save.')


# --- reading ---------------------------------------------------------------------------------------
def is_link(path):
    return os.path.islink(path) or os.path.isjunction(path)


@contextlib.contextmanager
def locked(savedata, wait=LOCK_WAIT):
    """One window at a time writes to a save folder. Yields whether the lock was had (always, with wait > 0: else
    SaveError). Windows frees it when the program ends, however it ends."""
    folder = os.path.join(tempfile.gettempdir(), 'overtime-nhl24-locks')
    f = None
    try:
        os.makedirs(folder, exist_ok=True)
        f = open(os.path.join(folder, hashlib.sha1(_home(savedata).encode()).hexdigest()[:20] + '.lock'), 'a+b')
        end = time.monotonic() + wait
        while not _try_lock(f):
            if time.monotonic() >= end:
                f.close()
                f = None
                break
            time.sleep(.05)
    except OSError:
        f = None
    if f is None and wait:
        raise SaveError(BUSY, 'busy')
    try:
        yield f is not None
    finally:
        if f is not None:
            f.close()


def _try_lock(f):
    try:
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def tidy(savedata):
    """Put back a slot whose save died between its two renames, and clear what earlier saves could not delete. Does
    nothing while a save is running. Never raises."""
    try:
        names = os.listdir(savedata)
    except OSError:
        return
    if any(n.startswith((NEW, OLD, INTENT)) for n in names):
        with locked(savedata, wait=0) as mine:
            if mine:
                _tidy(savedata)


def _tidy(savedata):
    """`tidy` for who holds the lock. An old folder comes back only when a note says its save was not finished, the slot is
    gone and the folder is whole: a slot the player deleted stays deleted."""
    try:
        names = os.listdir(savedata)
    except OSError:
        return
    keep = set()
    for n in names:
        if not n.startswith(INTENT):
            continue
        note, slot = os.path.join(savedata, n), n[len(INTENT):]
        target = os.path.join(savedata, slot)
        if (NAME.fullmatch(slot) or FRANCHISE.fullmatch(slot)) and not os.path.lexists(target):
            try:
                with open(note, encoding='utf-8') as f:
                    old = json.load(f)['old']
                if os.path.basename(old) != old or not old.startswith(OLD):
                    raise ValueError(old)
                keep.add(old)
                if NAME.fullmatch(slot):
                    read(os.path.join(savedata, old))
                elif not (os.path.isdir(os.path.join(savedata, old))
                          and os.path.isfile(os.path.join(savedata, old, 'DATA'))
                          and os.path.isfile(os.path.join(savedata, old, 'INDEX'))):
                    raise ValueError(old)
                os.rename(os.path.join(savedata, old), target)
            except (OSError, ValueError, KeyError, TypeError):      # SlotError is a ValueError: not whole, so not used
                continue                                            # the note stays, and so does the folder
        with contextlib.suppress(OSError):
            os.remove(note)
    for n in names:
        if n.startswith(NEW) or (n.startswith(OLD) and n not in keep):
            slot = re.sub(r'-[0-9a-f]{8}$', '', n[len(NEW if n.startswith(NEW) else OLD):])
            # an old folder without its slot and without a note is nobody's to delete
            if n.startswith(NEW) or os.path.lexists(os.path.join(savedata, slot)):
                _remove_own(os.path.join(savedata, n))


def slot_path(savedata, slot):
    m = NAME.fullmatch(slot or '')
    if not m or int(m[1]) >= SLOTS or slot != f'RosterCustom{int(m[1])}':
        raise SaveError(f"{slot!r} is not one of the game's roster slots (RosterCustom0 to RosterCustom{SLOTS - 1}).",
                        'slot')
    return os.path.join(savedata, slot)


def when(t):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(t))


def sentence(e):
    s = str(e)
    return s[:1].upper() + s[1:] + ('' if s.endswith(('.', ')')) else '.')


def read(folder):
    name = os.path.basename(os.path.normpath(folder))
    if not os.path.isdir(folder):
        raise SlotError(f'There is no {name} in this save folder.', 'missing')
    if is_link(folder):
        raise SlotError(f'{name} is a link to another folder, so it is left alone.', 'link')
    try:
        save = codec.SaveFile(folder)
        if codec.bad_crcs(save.db):
            raise SlotError('the roster database is damaged (its check numbers are wrong)')
    except SlotError as e:
        raise SlotError(sentence(e), e.code) from None
    return save


def list_slots(savedata):
    tidy(savedata)
    try:
        names = [n for n in os.listdir(savedata) if NAME.fullmatch(n) and os.path.isdir(os.path.join(savedata, n))]
    except OSError:
        return []
    out = []
    for n in sorted(names, key=lambda n: int(NAME.fullmatch(n)[1])):
        folder = os.path.join(savedata, n)
        d = {'slot': n, 'label': codec.label(n), 'name': '', 'folder': folder, 'modified': 0.0, 'modified_text': '',
             'readable': False, 'problem': ''}
        try:
            d['modified'] = os.path.getmtime(os.path.join(folder, 'DATA'))
            d['modified_text'] = when(d['modified'])
        except OSError:
            pass
        try:
            d.update(name=read(folder).display_name, readable=True)
        except SlotError as e:
            d['problem'] = str(e)
        out.append(d)
    return out


def next_free_slot(savedata):
    for i in range(SLOTS):
        if not os.path.lexists(os.path.join(savedata, f'RosterCustom{i}')):
            return f'RosterCustom{i}'
    return None


# --- backups ---------------------------------------------------------------------------------------
def _same_tree(a, b):
    def files(top):
        return {os.path.relpath(os.path.join(d, n), top): os.path.join(d, n) for d, _s, ns in os.walk(top) for n in ns}
    fa, fb = files(a), files(b)
    if set(fa) != set(fb):
        return False
    for k in fa:
        with open(fa[k], 'rb') as x, open(fb[k], 'rb') as y:
            if x.read() != y.read():
                return False
    return True


def _home(savedata):
    return os.path.normcase(os.path.abspath(savedata))


def back_up(folder, backups, reason):
    """Copy a slot into the backup folder and compare the copy with it. Returns the backup's id."""
    slot, now = os.path.basename(folder), time.time()
    stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
    name, n = f'{slot}_{stamp}', 1
    while os.path.lexists(os.path.join(backups, name)):
        n += 1
        name = f'{slot}_{stamp}_{n}'
    dest = os.path.join(backups, name)
    try:
        os.makedirs(backups, exist_ok=True)
        shutil.copytree(folder, dest)
        if not _same_tree(folder, dest):
            raise OSError('the copy differs from the slot')
        for top, _dirs, names in os.walk(dest):
            for n in names:
                _writable(os.path.join(top, n))
                with open(os.path.join(top, n), 'rb+') as f:
                    os.fsync(f.fileno())            # on the disk before the slot is touched
        with open(os.path.join(dest, NOTE), 'w', encoding='utf-8') as f:
            json.dump({'slot': slot, 'savedata': _home(os.path.dirname(folder)), 'reason': reason, 'created': now}, f)
            f.flush()
            os.fsync(f.fileno())
    except (OSError, shutil.Error) as e:
        _remove_own(dest)
        raise SaveError('The backup could not be made, so nothing was saved. Is the disk full?',
                        detail=f'{type(e).__name__}: {e}') from None
    return name


def backup_folder(backups, backup_id):
    folder = os.path.join(backups, backup_id or '')
    if not backup_id or os.path.basename(backup_id) != backup_id or backup_id in ('.', '..') or _note(folder) is None:
        raise SlotError('There is no such backup.', 'missing')
    return folder


def _note(folder):
    try:
        with open(os.path.join(folder, NOTE), encoding='utf-8') as f:
            d = json.load(f)
        return d if NAME.fullmatch(d['slot']) and d['created'] > 0 else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def list_backups(backups, savedata=None):
    try:
        names = os.listdir(backups)
    except OSError:
        return []
    out = []
    for n in names:
        folder = os.path.join(backups, n)
        note = _note(folder)
        if note is None or (savedata is not None and note.get('savedata') != _home(savedata)):
            continue
        size, problem = 0, ''
        try:
            size = sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(folder) for f in fs if f != NOTE)
            read(folder)
        except SlotError as e:
            problem = str(e)
        except OSError:
            problem = 'The backup cannot be read just now.'
        out.append({'id': n, 'slot': note['slot'], 'label': codec.label(note['slot']), 'reason': note.get('reason', ''),
                    'created': note['created'], 'created_text': when(note['created']), 'folder': folder, 'size': size,
                    'readable': not problem, 'problem': problem})
    out.sort(key=lambda b: (-b['created'], b['id']))
    return out


# --- writing ---------------------------------------------------------------------------------------
def _write(path, data):
    with open(path, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _verify(folder, db, slot, meta):
    """Read the new slot back from the disk and compare it with what it must be."""
    s = codec.SaveFile(folder)
    if s.db != db:
        raise SaveError('the new file does not read back as it was written')
    bad = codec.bad_crcs(s.db) + codec.bad_values(s.db, s.meta)
    if bad:
        raise SaveError('check numbers are wrong in the new file: ' + ', '.join(bad[:5]))
    with open(os.path.join(folder, 'NAME'), 'rb') as f:
        if s.roster.name != slot or s.meta != meta or f.read() != slot.encode():
            raise SaveError('the new file does not carry the right names')
    return s


def _writable(path):
    with contextlib.suppress(OSError):
        if not os.stat(path).st_mode & stat.S_IWRITE:
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


def _remove_own(path):
    """Delete a folder this module made or moved away, read-only files too. Never follows a link. What is held open by
    another program stays for the next `_tidy`."""
    if os.path.lexists(path) and not is_link(path):
        def again(fn, p, _e):
            _writable(p)
            with contextlib.suppress(OSError):
                fn(p)
        with contextlib.suppress(OSError):
            shutil.rmtree(path, onexc=again)


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def swap_folder(source, savedata, name, skip=()):
    """Put the raw save folder `source` in for `savedata/name`: lock, refuse while playing, copy beside,
    read back, swap and tidy old folders on failure. `skip`: file names not copied (a backup's own note)."""
    if not name or os.path.basename(name) != name or name in ('.', '..') or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name):
        raise SaveError(f'{name!r} is not a save folder name.', 'slot')
    if not os.path.isdir(source) or is_link(source):
        raise SaveError('The folder to put back is not there any more.', 'missing')
    refuse_while_playing()
    if not os.path.isdir(savedata):
        raise SaveError('The save folder is not there any more.')
    with locked(savedata):
        _tidy(savedata)
        target = os.path.join(savedata, name)
        if os.path.lexists(target) and (is_link(target) or not os.path.isdir(target)):
            raise SaveError(f'{name} is a link to another folder, so it is not written to.')
        tag = uuid.uuid4().hex[:8]
        new, old = (os.path.join(savedata, f'{kind}{name}-{tag}') for kind in (NEW, OLD))
        note = os.path.join(savedata, INTENT + name)
        moved = False

        def files(top):
            out = {}
            for d, _s, ns in os.walk(top):
                for n in ns:
                    p = os.path.join(d, n)
                    rel = os.path.relpath(p, top)
                    if rel.replace(os.sep, '/') in skip or rel in skip:
                        continue
                    out[rel] = p
            return out
        try:
            shutil.copytree(source, new, ignore=shutil.ignore_patterns(*skip))
            fa, fb = files(source), files(new)
            if set(fa) != set(fb):
                raise SaveError('the new folder does not read back as it was copied')
            for key in fa:
                with open(fa[key], 'rb') as x, open(fb[key], 'rb') as y:
                    if x.read() != y.read():
                        raise SaveError('the new folder does not read back as it was copied')
            for top, _dirs, names in os.walk(new):
                for leaf in names:
                    _writable(os.path.join(top, leaf))
                    with open(os.path.join(top, leaf), 'rb+') as f:
                        os.fsync(f.fileno())
            refuse_while_playing()
            if os.path.lexists(target):
                _write(note, json.dumps({'old': os.path.basename(old)}).encode())
                os.rename(target, old)
                moved = True
            os.rename(new, target)
            moved = False
        except SaveError:
            raise
        except (OSError, shutil.Error) as e:
            raise SaveError(f'{name} was not put back. Is the disk full?', detail=f'{type(e).__name__}: {e}') from None
        finally:
            if moved and not os.path.lexists(target):
                with contextlib.suppress(OSError):
                    os.rename(old, target)
            if os.path.lexists(target):
                with contextlib.suppress(OSError):
                    os.remove(note)
            _remove_own(new)
        _remove_own(old)
        return target


def franchise_title(name):
    """The Franchise save's name as NHL 24 writes it: Franchise Mode <n+1> for BeAGM<n>."""
    m = FRANCHISE.fullmatch(name or '')
    return f'Franchise Mode {int(m[0][5:]) + 1}' if m else str(name or '')


def free_franchise(savedata):
    """The lowest free Franchise folder name (BeAGM0 to BeAGM14), or None when all are taken."""
    if not savedata or not os.path.isdir(savedata):
        return None
    for i in range(FRANCHISE_SLOTS):
        name = f'BeAGM{i}'
        if not os.path.lexists(os.path.join(savedata, name)):
            return name
    return None


def put_franchise_copy(source, savedata, name, verify=None, skip=()):
    """Put a new Franchise folder into a free `savedata/name` without replacing anything.

    Locks the save folder, refuses while NHL 24 runs, refuses an occupied name, copies beside it,
    compares every file, calls `verify(temp folder)` before the swap, rechecks that the game is not
    running and the name is still free, then renames the new folder in.  Any failure removes only
    its own temporary folder.
    """
    if not name or not FRANCHISE.fullmatch(name) or int(name[5:]) >= FRANCHISE_SLOTS or name != f'BeAGM{int(name[5:])}':
        raise SaveError(f'{name!r} is not a free Franchise slot name (BeAGM0 to BeAGM{FRANCHISE_SLOTS - 1}).', 'slot')
    source = os.path.join(source)
    if not os.path.isdir(source) or is_link(source):
        raise SaveError('The new Franchise folder is not there, so nothing was written.', 'missing')
    if not (os.path.isfile(os.path.join(source, 'DATA')) and os.path.isfile(os.path.join(source, 'INDEX'))):
        raise SaveError('The new Franchise folder is not complete, so nothing was written.', 'missing')
    refuse_while_playing()
    if not os.path.isdir(savedata):
        raise SaveError('The save folder is not there any more.')
    if free_franchise(savedata) is None:
        raise SaveError('No free Franchise slot is left. Delete one in NHL 24 first.', 'full')
    with locked(savedata):
        _tidy(savedata)
        target = os.path.join(savedata, name)
        if os.path.lexists(target):
            raise SaveError(f'{name} already exists, so nothing was written.', 'exists')
        tag = uuid.uuid4().hex[:8]
        new = os.path.join(savedata, f'{NEW}{name}-{tag}')
        made = False

        def files(top):
            out = {}
            for d, _s, ns in os.walk(top):
                for n in ns:
                    p = os.path.join(d, n)
                    rel = os.path.relpath(p, top)
                    if rel.replace(os.sep, '/') in skip or rel in skip:
                        continue
                    out[rel] = p
            return out
        try:
            shutil.copytree(source, new, ignore=shutil.ignore_patterns(*skip))
            fa, fb = files(source), files(new)
            if set(fa) != set(fb):
                raise SaveError('The new folder does not read back as it was copied, so nothing was written.')
            for key in fa:
                with open(fa[key], 'rb') as x, open(fb[key], 'rb') as y:
                    if x.read() != y.read():
                        raise SaveError('The new folder does not read back as it was copied, so nothing was written.')
            for top, _dirs, names in os.walk(new):
                for leaf in names:
                    _writable(os.path.join(top, leaf))
                    with open(os.path.join(top, leaf), 'rb+') as f:
                        os.fsync(f.fileno())
            if verify is not None:
                verify(new)
            refuse_while_playing()
            if os.path.lexists(target):
                raise SaveError(f'{name} already exists, so nothing was written.', 'exists')
            os.rename(new, target)
            made = True
        except (SaveError, OSError, shutil.Error):
            raise
        finally:
            if not made:
                _remove_own(new)
        return target


def _seal_on_disk(folder):
    try:
        parts = []
        for n in ('INDEX', 'DATA'):
            with open(os.path.join(folder, n), 'rb') as f:
                parts.append(f.read())
        return codec.seal_of(*parts)
    except OSError:
        return None


def write(save, db, savedata, slot, backups, name=None, reason='save', expect=None, overwrite=True):
    """`write_and_read`'s SaveResult."""
    return write_and_read(save, db, savedata, slot, backups, name, reason, expect, overwrite)[0]


def write_and_read(save, db, savedata, slot, backups, name=None, reason='save', expect=None, overwrite=True):
    """Write `db` (in `save`'s container) as `slot`: backup, temporary folder, read back, swap. Returns (SaveResult, the
    SaveFile of what is in the slot now). Any failure leaves the slot that was there as it was.

    `overwrite=False`: the slot must be the one with the seal `expect`, or not be there at all. Either way what is
    replaced is what was backed up: the slot is compared again at the last moment."""
    target = slot_path(savedata, slot)
    refuse_while_playing()
    if not os.path.isdir(savedata):
        raise SaveError('The save folder is not there any more.')
    with locked(savedata):
        _tidy(savedata)
        return _write_slot(save, db, savedata, slot, target, backups, name, reason, expect, overwrite)


def _changed(slot):
    return SaveError(f'{codec.label(slot)} was saved by the game or another program after it was opened here. '
                     'Saving now would lose that.', 'changed')


def _write_slot(save, db, savedata, slot, target, backups, name, reason, expect, overwrite):
    exists = os.path.lexists(target)
    if exists and (is_link(target) or not os.path.isdir(target)):
        raise SaveError(f'{slot} is a link to another folder, so it is not written to.')
    seal = _seal_on_disk(target) if exists else None
    if exists and not overwrite:
        if expect is None:
            raise SaveError(f'{codec.label(slot)} already holds a roster.', 'exists')
        if seal != expect:
            raise _changed(slot)
    backup = back_up(target, backups, reason) if exists else None
    tag = uuid.uuid4().hex[:8]
    new, old = (os.path.join(savedata, f'{kind}{slot}-{tag}') for kind in (NEW, OLD))
    note = os.path.join(savedata, INTENT + slot)
    moved = False
    try:
        files, out, touched, meta = save.files(db, slot, name)
        values = {'SAVEDATA_DIRECTORY': slot}
        if not same_path(save.folder, target):
            values['MAINTITLE'] = codec.label(slot)
        for part, data in {**save.rest, **files}.items():
            if part == os.path.join('sce_sys', 'param.sfo'):
                data = codec.patch_sfo(data, values)
            os.makedirs(os.path.dirname(os.path.join(new, part)), exist_ok=True)
            _write(os.path.join(new, part), data)
        done = _verify(new, out, slot, meta)
        refuse_while_playing()          # it may have been started meanwhile
        if os.path.lexists(target) != exists or (exists and _seal_on_disk(target) != seal):
            raise _changed(slot)        # what is there now is in no backup
        if exists:
            _write(note, json.dumps({'old': os.path.basename(old)}).encode())
            os.rename(target, old)
            moved = True
        os.rename(new, target)
        moved = False
        done.folder = target
    except SaveError as e:
        if e.code == 'write':
            raise _not_saved(slot, exists, backup, e) from e
        e.backup = backup
        raise
    except (OSError, SlotError, struct.error, ValueError) as e:
        raise _not_saved(slot, exists, backup, e) from e
    finally:
        if moved and not os.path.lexists(target):
            with contextlib.suppress(OSError):      # else the note is there, and `tidy` does it the next time
                os.rename(old, target)
        if os.path.lexists(target):
            with contextlib.suppress(OSError):
                os.remove(note)
        _remove_own(new)
    _remove_own(old)
    return {'slot': slot, 'label': codec.label(slot), 'folder': target, 'backup': backup, 'size': len(files['DATA']),
            'changed_tables': touched}, done


def _not_saved(slot, exists, backup, e):
    """The SaveError for a save that failed half way."""
    why = {28: 'The disk is full.', 13: 'Another program is using its files.'}.get(getattr(e, 'errno', None), '')
    state = 'is as it was' if exists else 'was not made'
    return SaveError(f'The roster was not saved; {codec.label(slot)} {state}. {why or "Try again."}', backup=backup,
                     detail=f'{type(e).__name__}: {e}')
