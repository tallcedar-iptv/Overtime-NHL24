"""The Patch tab and its Game builds card: hilals' and HajDEO's newer releases from GitHub (ghrelease.py), put into an install and
taken out again. The tab's main card, Roster update, is rosterupdate_ctl.py's. docs/CONTRACT.md.

An update replaces the program files beside nhl24.exe and nothing else: never game\\, saves, settings, controls, textures or
the shader cache. The game patches (user\\patches) only after the player said so. How a change is made, so that the install is
whole whatever fails:

    1. the new files are copied beside the old ones (<name>.ot24-new) and compared
    2. the files they replace are copied to backups\\builds\\<build>\\<time>\\ and compared; entry.json there says 'swapping'
    3. each old file is renamed to <name>.ot24-old and the new one takes its name; then all are compared again
    4. entry.json says 'done' and the .ot24-old files go

The folder user\\ itself is never moved, renamed or removed, and it must be there before and after: a build without one beside
nhl24.exe uses %APPDATA%\\shadPS4, another game's data.

Anything that fails before 4 puts the old files back by renaming (no disk space needed). If the app itself stops in
between, 'swapping' is found at the next start and the same is done then. The last KEEP backups stay for Roll back.
"""
import ctypes
import datetime
import json
import os
import shutil
import stat
import tempfile
import threading
import time

from . import builds as builds_mod, durable, ghrelease as gh, paths, procs
from .registry import Part
from .shell import friendly_date

KEEP = 2
NEW, OLD = '.ot24-new', '.ot24-old'
DAY = 24 * 3600
REBUILD = 'The first start may take longer once: the build may rebuild its shader cache.'
AS_IT_WAS = 'The build is as it was.'


class SwapError(gh.ReleaseError):
    pass


# --- an install's files ------------------------------------------------------------------------------------------------------
def _at(root, name):
    return os.path.join(root, *name.split('/'))


def _plain_file(path):
    """False for what must not be replaced: a folder, or a link to somewhere else."""
    info = os.lstat(path)
    return stat.S_ISREG(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400      # a reparse point


def _user_folder(root):
    """What tells the install's user folder from another one put in its place; SwapError when there is none."""
    path = os.path.join(root, 'user')
    if not os.path.isdir(path):
        raise SwapError('There is no user folder beside nhl24.exe. Without it the build would use the saves and settings of '
                        'another shadPS4, so the app leaves it alone.')
    info = os.stat(path)
    return info.st_dev, info.st_ino


def _allowed(name):
    """The only names a change may hold: a program file beside nhl24.exe, or a game patch."""
    low = name.lower()
    if '/' in name:
        return low.startswith(gh.PATCHES) and low.endswith('.xml') and low.count('/') == 2
    return low.endswith(gh.PROGRAM) or low in gh.README


def _hash(path):
    return gh.sha256_of(path) if os.path.isfile(path) else None


def _copy(src, dst, digest):
    """Copy, push to the disk, read back and compare."""
    shutil.copy2(src, dst)
    durable.flush(dst)
    if gh.sha256_of(dst) != digest:
        raise SwapError(f'{os.path.basename(dst)} could not be copied without damage.')


def _write_entry(folder, entry):
    path = os.path.join(folder, 'entry.json')
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(entry, f, indent=1)
    durable.replace(path + '.tmp', path)


def entries(ident, root=None):
    """[(folder, entry)] of a build's backups, newest first; `root`: only those of this install."""
    top = os.path.join(paths.app_home(), paths.BACKUPS, 'builds', ident)
    out = []
    try:
        names = sorted(os.listdir(top), reverse=True)
    except OSError:
        return []
    for name in names:
        folder = os.path.join(top, name)
        try:
            with open(os.path.join(folder, 'entry.json'), encoding='utf-8') as f:
                entry = json.load(f)
            if not (entry['state'] in ('swapping', 'done') and isinstance(entry['files'], dict) and entry['root']):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if root is None or os.path.normcase(os.path.abspath(entry['root'])) == os.path.normcase(os.path.abspath(root)):
            out.append((folder, entry))
    return out


def _drop(folder):
    """Delete one of our own backup or download folders."""
    shutil.rmtree(folder, ignore_errors=True)


def put_back(folder, entry):
    """Make every file of a half-made change what it was before, then forget the change."""
    root, failed = entry['root'], None
    for name, was in entry['files'].items():
        path = _at(root, name)
        try:
            if os.path.isfile(path + OLD):
                os.replace(path + OLD, path)
            elif was['old'] is None:
                if os.path.isfile(path) and _hash(path) == was['new']:
                    os.remove(path)
            elif _hash(path) != was['old']:
                _copy(_at(os.path.join(folder, 'files'), name), path + NEW, was['old'])
                os.replace(path + NEW, path)
        except (OSError, gh.ReleaseError) as err:
            failed = err
        try:
            os.remove(path + NEW)
        except OSError:
            pass
    if failed:
        why = gh.file_problem(failed) if isinstance(failed, OSError) else failed
        raise SwapError(f'The files of the build could not all be put back. {why} Then press Put the files back.') from failed
    _drop(folder)


def _planned(root, files, gone):
    """{name: {old, new}}: the files that would be different, with the sha256 of each before and after (None: no file)."""
    plan = {}
    for name in [*files, *gone]:
        if not _allowed(name):
            raise SwapError(f'{name} is not a program file, so nothing was changed.')
        path = _at(root, name)
        there = os.path.lexists(path)
        if there and not _plain_file(path):
            raise SwapError(f'{name} in the build is a link or a folder, not a file, so nothing was changed.')
        new = gh.sha256_of(files[name]) if name in files else None
        old = _hash(path)
        if new != old:
            plan[name] = {'old': old, 'new': new}
    inside = os.path.normcase(os.path.realpath(root)) + os.sep
    for folder in {os.path.dirname(_at(root, n)) for n in plan if '/' in n}:        # user\patches
        if not os.path.normcase(os.path.realpath(folder)).startswith(inside):
            raise SwapError('The patches folder is a link to another place, so nothing was changed.')
    return plan


def swap(ident, root, files, gone=(), before='', after='', progress=None, check=None):
    """Put `files` {name: path of the new file} into an install and take the files `gone` out of it. Returns the backup's
    (folder, entry), or None when everything was so already. On any failure the install is as it was and a ReleaseError
    says why. `check()` raises when the install may not be touched now (the game runs)."""
    say = progress or (lambda done, text: None)
    try:
        user = _user_folder(root)
        plan = _planned(root, files, gone)
        if not plan:
            return None
        home = paths.app_dir(paths.BACKUPS, 'builds', ident)
        gh.room_for(root, sum(os.path.getsize(files[n]) for n, w in plan.items() if w['new']))
        gh.room_for(home, sum(os.path.getsize(_at(root, n)) for n, w in plan.items() if w['old']))
        for name in plan:               # left by an earlier, finished change: it must not be taken for this one's
            if os.path.lexists(_at(root, name) + OLD):
                os.remove(_at(root, name) + OLD)
        folder = os.path.join(home, f'{datetime.datetime.now():%Y%m%d-%H%M%S-%f}')
        os.mkdir(folder)
    except OSError as err:
        raise gh.file_problem(err) from err

    entry = {'state': 'swapping', 'root': os.path.abspath(root), 'from': before, 'to': after, 'when': time.time(),
             'files': plan}
    try:
        _write_entry(folder, entry)
        for k, (name, w) in enumerate(plan.items()):
            say(k / len(plan) / 2, 'Backing up the files it replaces...')
            path, kept = _at(root, name), _at(os.path.join(folder, 'files'), name)
            if w['old']:
                os.makedirs(os.path.dirname(kept), exist_ok=True)
                _copy(path, kept, w['old'])
            if w['new']:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                _copy(files[name], path + NEW, w['new'])
        if check:
            check()
        say(.5, 'Putting the files in...')
        for name, w in plan.items():
            path = _at(root, name)
            if w['old']:
                os.replace(path, path + OLD)
            if w['new']:
                os.replace(path + NEW, path)
        for k, (name, w) in enumerate(plan.items()):
            say(.5 + k / len(plan) / 2, 'Checking the files...')
            if _hash(_at(root, name)) != w['new']:
                raise SwapError(f'{name} is not what was put there. A virus scanner may have taken it.')
        if _user_folder(root) != user:
            raise SwapError('The user folder of the build was changed by something else meanwhile.')
        _write_entry(folder, {**entry, 'state': 'done'})
    except BaseException as err:
        told = gh.file_problem(err) if isinstance(err, OSError) else err
        put_back(folder, entry)
        if isinstance(told, gh.ReleaseError):
            raise SwapError(f'{told} {AS_IT_WAS}') from err
        raise
    for name in plan:                   # one still in use goes at the next change
        try:
            os.remove(_at(root, name) + OLD)
        except OSError:
            pass
    return folder, {**entry, 'state': 'done'}


# --- programs ----------------------------------------------------------------------------------------------------------------
def program_path(pid):
    """The path of a running program, or '' when Windows does not say."""
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    k32.QueryFullProcessImageNameW.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
                                               ctypes.POINTER(ctypes.c_uint32))
    handle = k32.OpenProcess(0x1000, 0, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ''
    try:
        text, size = ctypes.create_unicode_buffer(32768), ctypes.c_uint32(32768)
        return text.value if k32.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)) else ''
    finally:
        k32.CloseHandle(handle)


def in_the_way(root, label):
    """Why this install may not be changed now, or ''."""
    try:
        running = procs.processes()
    except OSError:
        return 'Windows does not say which programs run, so the build was not touched. Try again.'
    if any(name.lower() == procs.GAME_EXE for _pid, name in running):
        return 'NHL 24 is running. Close it first, then try again.'
    launcher = os.path.join(root, builds_mod.LAUNCHER_EXE)
    for pid, name in running:
        if name.lower() != builds_mod.LAUNCHER_EXE:
            continue
        path = program_path(pid)
        if not path:
            return 'A program named launcher.exe is running and Windows does not say whose it is. Close it first.'
        try:
            same = os.path.samefile(path, launcher)
        except OSError:
            same = os.path.normcase(path) == os.path.normcase(launcher)
        if same:
            return f"{label}'s launcher is open. Close it first, then try again."
    return ''


def product_version(path):
    """The version a program's file carries in words ('0.9.3c': its numbers alone leave the letter out), or ''. Read from
    the file; the program is never started."""
    if os.name != 'nt':
        return ''
    try:
        lib = ctypes.WinDLL('version')
        size = lib.GetFileVersionInfoSizeW(ctypes.c_wchar_p(path), None)
        data = ctypes.create_string_buffer(size or 1)
        if not size or not lib.GetFileVersionInfoW(ctypes.c_wchar_p(path), 0, size, data):
            return ''
        at, length = ctypes.c_void_p(), ctypes.c_uint()

        def query(key):
            return lib.VerQueryValueW(data, ctypes.c_wchar_p(key), ctypes.byref(at), ctypes.byref(length)) and length.value
        if not query('\\VarFileInfo\\Translation') or length.value < 4:
            return ''
        lang, page = ctypes.cast(at, ctypes.POINTER(ctypes.c_uint16))[:2]
        if not query(f'\\StringFileInfo\\{lang:04x}{page:04x}\\ProductVersion'):
            return ''
        text = gh.version_text(ctypes.wstring_at(at, length.value).split('\0')[0])
        return text[:-2] if text.count('.') == 3 and text.endswith('.0') else text      # as builds.py drops a fourth 0
    except (OSError, AttributeError, ValueError):
        return ''


def _text(path):
    """A patch file's bytes with one kind of line end, or None when there is none."""
    try:
        with open(path, 'rb') as f:
            return f.read().replace(b'\r\n', b'\n')
    except FileNotFoundError:
        return None


# --- the tab -------------------------------------------------------------------------------------------------------------------
GOT = .8        # how much of an update's bar the download is; putting the files in is the rest
HAJDEO_BASE = '0.9.5'   # the HajDEO the Tallcedar-native build is made from (its nhl24.exe carries its own version)


class PatchCtl(Part):
    SLICES = {'patch': 'view', 'patch_notes': 'notes_view', 'patch_versions': 'versions_view'}
    CALLS = {'patch_check': 'check', 'patch_auto': 'set_auto', 'patch_update': 'update', 'patch_cancel': 'cancel',
             'patch_rollback': 'rollback', 'patch_repair': 'repair', 'patch_notes': 'notes',
             'patch_versions': 'versions'}
    TAB = 'patch'

    def __init__(self, ctl):
        super().__init__(ctl)
        self._seen = self._read_seen()      # what GitHub said last: {repo: {when, releases}}
        self._stop = threading.Event()
        self._versions = {}                 # exe path -> ((size, time), version)
        self.run = None                     # {id, can_cancel} while a build is being changed
        self.reading = None                 # the build whose notes are open
        self.listing = None                 # the build whose versions on GitHub are open

    def started(self):
        for ident in gh.REPOS:              # a change the app did not finish last time (no network, nothing new)
            for folder, entry in entries(ident):
                if entry['state'] == 'swapping' and not in_the_way(entry['root'], ident):
                    try:
                        put_back(folder, entry)
                        self.ctl.host.log(f"The files of {entry['root']} were put back: an update had not finished.")
                        self.ctl.builds.refresh()
                    except gh.ReleaseError as err:
                        self.ctl.host.log(str(err))

    def shown(self):
        self.ctl.parts['rosterupdate'].tab_shown()
        prefs = self._prefs()
        if prefs.get('auto') and not self.ctl.busy and time.time() - (prefs.get('tried') or 0) > DAY:
            self.check()

    def build_changed(self):
        self._versions = {}

    # --- what is remembered
    def _prefs(self):
        return self.ctl.prefs.get('patch') or {}

    def _remember(self, **kv):
        self.ctl.remember(patch={**self._prefs(), **kv})

    @staticmethod
    def _seen_path():
        return os.path.join(paths.app_dir(paths.CACHE), 'releases.json')

    def _read_seen(self):
        try:
            with open(self._seen_path(), encoding='utf-8') as f:
                seen = json.load(f)
            for repo in seen.values():
                friendly_date(repo['when'])
                for r in repo['releases']:
                    if gh.version_key(r['tag']) is None or not all(isinstance(r[k], str) for k in ('version', 'date', 'notes')):
                        return {}
                    gh.files_for(r)
            return seen
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}

    def _keep_seen(self):
        path = self._seen_path()
        try:
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(self._seen, f)
            os.replace(path + '.tmp', path)
        except OSError:
            pass

    # --- looking at GitHub
    def set_auto(self, on):
        self._remember(auto=bool(on))
        self.ctl.changed('patch')

    def check(self):
        """Ask GitHub for the newest releases (a job)."""
        c = self.ctl

        def work():
            for repo in (*gh.REPOS.values(), gh.TOOL):      # the first failure ends it: the next would say the same
                try:
                    self._seen = {**self._seen, repo: {'releases': gh.releases(repo), 'when': time.time()}}
                finally:
                    self._keep_seen()

        def done(_none):
            c.changed('patch')
            new = [b.label for b in c.builds.all() if b.id in gh.REPOS and self._newer(b)]
            c.say(f"A newer version is out: {' and '.join(new)}." if new else 'GitHub has nothing newer than your builds.',
                  'good')

        def failed(message):
            c.changed('patch')
            c.say(message, 'bad')
        c.job('Asking GitHub for newer versions...', work, done, failed, expected=(gh.ReleaseError,))
        self._remember(tried=time.time())

    def _known(self, ident):
        return (self._seen.get(gh.REPOS.get(ident)) or {}).get('releases') or []

    def installed(self, build):
        """The version of nhl24.exe in an install, with its letter ('0.9.3c')."""
        try:
            info = os.stat(build.exe)
        except OSError:
            return build.version
        now = (info.st_size, info.st_mtime_ns)
        if self._versions.get(build.exe, (None,))[0] != now:
            put = (self._prefs().get('put') or {}).get(build.id) or {}
            # a file this app put there is the release it came from, whatever the program says of itself
            said = put['version'] if put.get('file') == list(now) else product_version(build.exe)
            self._versions[build.exe] = (now, said)
        return self._versions[build.exe][1] or build.version

    def _usable(self, ident):
        """The newest release with files for this PC, or None."""
        return next((r for r in self._known(ident) if gh.files_for(r)), None)

    def _newer(self, build):
        """The newest release for this PC when it is newer than the install; else None."""
        have, best = gh.version_key(self.installed(build)), self._usable(build.id)
        return best if best and (have is None or gh.version_key(best['tag']) > have) else None

    # --- the card
    def view(self):
        c = self.ctl
        seen = [self._seen[r]['when'] for r in gh.REPOS.values() if r in self._seen]
        return {'builds': [self._row(b) for b in c.builds.all()], 'busy': bool(c.busy), 'run': self.run,
                'auto': bool(self._prefs().get('auto')), 'checked': friendly_date(min(seen)) if seen else '',
                'tool': self._tool(), 'next': c.parts['rosterupdate'].next_step()}

    def _row(self, b):
        have = self.installed(b)
        row = {'id': b.id, 'name': b.label, 'installed': have, 'folder': b.root, 'newest': '', 'date': '', 'state': '',
               'tone': '', 'can_update': False, 'rollback': None, 'broken': False, 'local': b.id not in gh.REPOS, 'notes': False}
        if row['local']:
            row['state'] = (f"Built on this PC: Tallcedar-native build (HajDEO {HAJDEO_BASE} + hilals 1.0.2 + our "
                            'memory fix); GitHub has no updates for it.')
            other = self._usable('hajdeo')
            if other and gh.version_key(other['tag']) > gh.version_key(HAJDEO_BASE):
                row['state'] += f" HajDEO {other['version']} is out: this one has to be built again to get it."
            return row
        mine = entries(b.id, b.root)
        if any(e['state'] == 'swapping' for _f, e in mine) and not self.run:
            return {**row, 'broken': True, 'tone': 'bad', 'state': 'A change of this build did not finish.'}
        kept = [e for _f, e in mine if e['state'] == 'done']
        if kept:
            row['rollback'] = {'version': kept[0]['from'], 'when': friendly_date(kept[0]['when'])}
        known, usable = self._known(b.id), self._usable(b.id)
        if not known:
            return {**row, 'state': 'Press Check to see what is the newest.'}
        top = usable or known[0]
        row.update(newest=top['version'], date=friendly_date(top['date'][:10]), notes=True)
        have_key, top_key = gh.version_key(have), gh.version_key(top['tag'])
        if usable is None:
            return {**row, 'tone': 'caution', 'state': 'Its releases have no Windows download the app can use.'}
        if have_key is not None and have_key > top_key:
            row.update(state='Yours is newer than the newest release.', tone='good')
        elif have_key == top_key:
            row.update(state='Up to date.', tone='good')
        elif not all(a['sha256'] for a in gh.files_for(usable)):
            row.update(state=f"{top['version']} is out, but GitHub gives no checksum for it. The app does not install what it "
                             'cannot check.', tone='caution')
        else:
            row.update(state=f"{top['version']} is out.", tone='caution', can_update=True)
        if usable is not known[0]:
            row['state'] += f" {known[0]['version']} has no Windows download yet."
        return row

    def _tool(self):
        """The roster tool this app's save reader comes from: only whether a newer one exists."""
        known = (self._seen.get(gh.TOOL) or {}).get('releases') or []
        if not known:
            return None
        top, newer = known[0], None
        try:
            from nhl24_core import vendor
            with open(os.path.join(os.path.dirname(vendor.__file__), 'SOURCE.json'), encoding='utf-8') as f:
                mine = datetime.datetime.fromisoformat(json.load(f)['commit_date'])
            newer = datetime.datetime.fromisoformat(top['date'].replace('Z', '+00:00')) > mine
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return {'version': top['version'], 'date': friendly_date(top['date'][:10]), 'newer': newer}

    def notes(self, ident=''):
        self.reading = ident if ident in gh.REPOS else None
        self.ctl.changed('patch_notes')

    def versions(self, ident=''):
        """Open the list of the versions on GitHub for a build (or close it with '')."""
        self.listing = ident if ident in gh.REPOS and self.ctl.builds.get(ident) else None
        self.ctl.changed('patch_versions')

    def versions_view(self):
        b = self.ctl.builds.get(self.listing) if self.listing else None
        if b is None:
            return {'open': False}
        have = gh.version_key(self.installed(b))
        rows = [{'tag': r['tag'], 'version': r['version'], 'date': friendly_date(r['date'][:10]),
                 'mine': gh.version_key(r['tag']) == have, 'notes': bool(r['notes'])}
                for r in self._known(b.id) if gh.files_for(r)]
        return {'open': True, 'id': b.id, 'title': f'{b.label}: versions on GitHub', 'installed': self.installed(b),
                'rows': rows, 'busy': bool(self.ctl.busy), 'run': self.run}

    def notes_view(self):
        b = self.ctl.builds.get(self.reading) if self.reading else None
        if b is None:
            return {'open': False}
        have, known = gh.version_key(self.installed(b)), self._known(b.id)
        new = [r for r in known if have is not None and gh.version_key(r['tag']) > have] or known[:1]
        return {'open': True, 'id': b.id, 'title': f'{b.label}: what is new',
                'rows': [{'version': r['version'], 'date': friendly_date(r['date'][:10]),
                          'text': r['notes'] or 'This release has no notes.'} for r in new[:12]]}

    # --- changing a build
    def _ready(self, ident):
        """(the Build, None) when it may be changed now, else (None, the answer for the page), said on the Help bar."""
        b = self.ctl.builds.get(ident)
        if b is None:
            why = 'That build is not on this PC.'
        elif ident not in gh.REPOS:
            why = 'That build was made on this PC; GitHub has no updates for it.'
        else:
            why = in_the_way(b.root, b.label)
            try:
                _user_folder(b.root)
            except SwapError as err:
                why = str(err)
        return (None, self._refuse(why)) if why else (b, None)

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    def _job(self, ident, text, work, done, can_cancel=False, progress=-1):
        """A job that changes a build. The card shows which; Cancel ends it without a word of error."""
        c = self.ctl

        def body():
            try:
                return work()
            except gh.Cancelled:
                return gh.Cancelled

        def after(result):
            self.run = None
            c.changed('patch')
            if result is gh.Cancelled:
                c.say(f'Cancelled. {AS_IT_WAS}')
            else:
                done(result)

        def failed(message):
            self.run = None
            c.changed('patch')
            c.say(message, 'bad')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        self._stop.clear()
        self.run = {'id': ident, 'can_cancel': can_cancel}
        try:
            c.job(text, body, after, failed, expected=(gh.ReleaseError,), progress=progress)
        except BaseException:
            self.run = None
            raise
        return None

    def cancel(self):
        self._stop.set()

    def _pick(self, build, version):
        """The known release of the build with this version or tag, or None."""
        want = str(version or '').strip().lower()
        return next((r for r in self._known(build.id) if want in (r['version'].lower(), r['tag'].lower())), None)

    def update(self, ident, version=None):
        """Download the newest release (or the one named by `version`), check it, then put its program files in. Going
        back to an older release from GitHub is this same call with its version. Game patches that differ are asked about."""
        c = self.ctl
        b, no = self._ready(ident)
        if no:
            return no
        if version:
            release = self._pick(b, version)
            if release is None:
                return self._refuse('GitHub does not list that version. Press Check to see the versions again.')
            if gh.version_key(release['tag']) == gh.version_key(self.installed(b)):
                return self._refuse(f"{b.label} {release['version']} is the version you have.")
        else:
            release = self._newer(b)
        files = gh.files_for(release) if release else []
        if not files or not all(a['sha256'] for a in files):
            return self._refuse('There is nothing newer to install. Press Check first.' if not version else
                                'GitHub gives no download with a checksum for that version.')
        name = f"{b.label} {release['version']}"
        top = paths.app_dir(paths.CACHE, 'builds')

        def work():
            folder = None
            try:
                for old in os.listdir(top):         # downloads an earlier run left
                    _drop(os.path.join(top, old))
                folder = tempfile.mkdtemp(prefix='get-', dir=top)
                new, before, whole = {}, 0, sum(a['size'] for a in files)
                for k, asset in enumerate(files):
                    where = os.path.join(folder, f'download-{k}')
                    os.mkdir(where)

                    def progress(got, _size, before=before):
                        c.say(f'Downloading {name}...', 'info', GOT * (before + got) / whole,
                              f'{(before + got) >> 20} of {whole >> 20} MB')
                    path = gh.download(asset, where, progress, self._stop.is_set)
                    before += asset['size']
                    c.say(f'Checking {name}...', 'info', GOT * before / whole)
                    if asset['name'].lower().endswith('.zip'):
                        new = gh.unpack(path, os.path.join(folder, 'files'))
                    else:
                        gh.check_program(path)
                        new[asset['name'].lower()] = path
                if self._stop.is_set():
                    raise gh.Cancelled
                program = {n: p for n, p in new.items() if not n.lower().startswith(gh.PATCHES)}
                patches = {n: p for n, p in new.items() if n not in program and _text(p) != _text(_at(b.root, n))}
                return folder, program, patches
            except BaseException as err:
                told = gh.file_problem(err) if isinstance(err, OSError) else err
                if folder:
                    _drop(folder)
                if told is err:
                    raise
                raise told from err

        def done(got):
            folder, program, patches = got
            if not patches:
                self._install(b, release, folder, program)
                return
            c.say(f'{name} is ready. Its game patches are different from yours.', 'caution')
            names = ', '.join(n.rsplit('/', 1)[-1] for n in patches)
            c.shell.ask('Replace the game patches too?', [
                f'{name} brings other game patches than the ones in your build: {names}.',
                'Replace them, unless you changed them yourself. Yours go into the backup, and Roll back brings them back.'],
                [('Replace them', 'all', 'primary'), ('Keep mine', 'program', 'plain'), ('Cancel', 'cancel', 'plain')],
                {'all': lambda: self._install(b, release, folder, {**program, **patches}),
                 'program': lambda: self._install(b, release, folder, program),
                 'cancel': lambda: self._no_install(folder)}, tone='caution')
        return self._job(ident, f'Downloading {name}...', work, done, can_cancel=True)

    def _no_install(self, folder):
        _drop(folder)
        self.ctl.say(f'Cancelled. {AS_IT_WAS}')

    def _clear(self, b):
        """Raises when the game or the launcher was started meanwhile."""
        why = in_the_way(b.root, b.label)
        if why:
            raise SwapError(why)

    def _install(self, b, release, folder, files):
        c = self.ctl
        have, name = self.installed(b), f"{b.label} {release['version']}"

        def work():
            try:
                self._clear(b)
                made = swap(b.id, b.root, files, before=have, after=release['version'], check=lambda: self._clear(b),
                            progress=lambda done, text: c.say(text, 'info', GOT + (1 - GOT) * done))
                for old, _entry in [x for x in entries(b.id, b.root) if x[1]['state'] == 'done'][KEEP:]:
                    _drop(old)
                return made
            finally:
                _drop(folder)

        def done(made):
            self._changed(b, release['version'], made)
            c.say(f'{name} is in. {REBUILD}', 'good')
        return self._job(b.id, f'Putting {name} in...', work, done, progress=GOT)

    def _changed(self, b, version, made):
        """The program files are others now: remember which release they are and tell every part."""
        c = self.ctl
        try:
            info = os.stat(b.exe)
            self._remember(put={**(self._prefs().get('put') or {}),
                                b.id: {'version': version, 'file': [info.st_size, info.st_mtime_ns]}})
        except OSError:
            pass
        if made:
            c.host.log(f'{b.label} is now {version}. Files changed:', *(f'  {n}' for n in made[1]['files']))
        c.builds.refresh()
        c.builds_changed()

    def rollback(self, ident):
        """Ask, then put back the files the last update replaced."""
        b, no = self._ready(ident)
        if no:
            return no
        mine = [(f, e) for f, e in entries(ident, b.root) if e['state'] == 'done']
        if not mine:
            return self._refuse('There is no earlier version to go back to.')
        folder, entry = mine[0]
        n = len(entry['files'])
        self.ctl.shell.ask(f"Go back to {b.label} {entry['from'] or 'before the update'}?", [
            f"The {'file' if n == 1 else f'{n} files'} the update of {friendly_date(entry['when'])} changed "
            f"{'is' if n == 1 else 'are'} put back as before.",
            'Your game, saves, settings and controls are not touched.', REBUILD],
            [('Roll back', 'go', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'go': lambda: self._go_back(b, folder, entry)})
        return None

    def _go_back(self, b, folder, entry):
        c = self.ctl
        version = entry['from'] or 'the version before'

        def work():
            self._clear(b)
            files = {n: _at(os.path.join(folder, 'files'), n) for n, w in entry['files'].items() if w['old']}
            try:
                bad = [n for n, p in files.items() if _hash(p) != entry['files'][n]['old']]
            except OSError as err:
                raise gh.file_problem(err, 'the backup') from err
            if bad:
                raise SwapError(f'The backup of {bad[0]} is missing or damaged, so nothing was changed.')
            made = swap(b.id, b.root, files, gone=[n for n, w in entry['files'].items() if not w['old']],
                        before=entry['to'], after=entry['from'], check=lambda: self._clear(b),
                        progress=lambda done, text: c.say(text, 'info', done))
            if made:
                _drop(made[0])          # going forward again is Update's job
            _drop(folder)
            return made

        def done(made):
            self._changed(b, entry['from'], made)
            c.say(f'{b.label} is back to {version}. {REBUILD}', 'good')
        return self._job(b.id, f'Putting {b.label} {version} back...', work, done)

    def repair(self, ident):
        """Finish putting back the files of a change that stopped half way."""
        b, no = self._ready(ident)
        if no:
            return no

        def work():
            for folder, entry in entries(ident, b.root):
                if entry['state'] == 'swapping':
                    put_back(folder, entry)

        def done(_none):
            self.ctl.builds.refresh()
            self.ctl.builds_changed()
            self.ctl.say('The files are back as they were.', 'good')
        return self._job(ident, 'Putting the files back...', work, done)
