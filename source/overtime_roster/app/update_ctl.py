"""Updating the app itself from a published Release of its GitHub repository (`tallcedar-iptv/Overtime-NHL24`).

Only **published releases** count. A push to `main` does not reach users: the newest Release (not a draft, not a
pre-release) that has `OvertimeNHL24.exe` attached is the offer. Releasing one is: bump the version, build the exe,
commit and push, tag `vX.Y.Z`, then make a GitHub Release for that tag with `OvertimeNHL24.exe` attached.

The button sits in the header on every page, on Home and in the About window. When the release's
version is newer than the running app, *Update* downloads that
asset, checks its size and sha256 against the release's description (GitHub's API digest), and replaces only the
running exe: builds, the game folder, saves, rosters, settings and backups are never touched. A small PowerShell
helper waits for this process to end, puts the new file in its place and starts it again near the old one.

Nothing runs at the app's start: a look at GitHub follows the player's click. Requests go through net.py and say
nothing about the player (User-Agent only). A run from source (`python -m overtime_roster`) can check but cannot
replace itself; it is told to use git pull.
"""
import hashlib
import http.client
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error

from .. import EXE_NAME, REPO, VERSION
from . import ghrelease as gh, net, paths, procs
from .patch_ctl import program_path
from .registry import Part
from .shell import friendly_date

TIMEOUT = 30
EXE_MAX = 80 << 20           # bytes: the app exe is about 16 MB; anything far bigger is not it
CLOSE_DELAY = 1.0            # seconds between starting the helper and closing the app (the page shows the message)


class UpdateCancelled(Exception):
    """The player pressed Cancel while the new app was downloading."""


# --- talking to GitHub (the network is in _published and _read; tests replace both) -------------------------------------
def _read(url, limit, progress=None, cancelled=None):
    """(the bytes, the length GitHub said) of a URL. ReleaseError in plain words on any failure."""
    req = net.request(url, {'Cache-Control': 'no-cache'})
    try:
        with net.urlopen(req, TIMEOUT) as answer:
            total = int(answer.headers.get('Content-Length') or 0)
            parts, got = [], 0
            while block := answer.read(1 << 16):
                if cancelled and cancelled():
                    raise UpdateCancelled('Cancelled. Nothing was changed.')
                got += len(block)
                if got > limit:
                    raise gh.ReleaseError('The file on GitHub is far bigger than the app can be. Nothing was changed.')
                parts.append(block)
                if progress:
                    progress(got, total)
            if cancelled and cancelled():
                raise UpdateCancelled('Cancelled. Nothing was changed.')
            return b''.join(parts), total
    except urllib.error.HTTPError as err:
        if err.code == 404:
            raise gh.ReleaseError('GitHub does not have that file any more (it may have been taken down).') from err
        raise gh.ReleaseError(f'GitHub answered with an error ({err.code}). Try again later.') from err
    except (OSError, http.client.HTTPException, TimeoutError) as err:
        if net.certificate_failed(err):
            raise gh.ReleaseError("GitHub's certificate could not be checked, so nothing was downloaded. Look at this "
                                  'PC\'s date and time, then try again.') from err
        raise gh.ReleaseError('GitHub did not answer. Check the internet connection, then try again.') from err


def _published():
    """Every finished release of the app's repository (ghrelease.releases; drafts and pre-releases left out)."""
    return gh.releases(REPO)


def latest():
    """The newest published release that has OvertimeNHL24.exe attached:
    {'version', 'tag', 'size', 'sha256', 'url', 'date'}. ReleaseError when there is none."""
    releases = _published()
    for rel in releases:
        asset = next((a for a in rel['assets'] if a['name'].lower() == EXE_NAME.lower()), None)
        if asset:
            return {'version': rel['version'], 'tag': rel['tag'], 'size': asset['size'], 'sha256': asset['sha256'],
                    'url': asset['url'], 'date': rel['date']}
    if releases:
        raise gh.ReleaseError(f'The newest release has no {EXE_NAME} attached, so there is nothing to download yet.')
    raise gh.ReleaseError('The repository has no published release yet. Nothing was changed.')


def _newer(info, current=VERSION):
    key = gh.version_key(info.get('version')) if info else None
    return key is not None and key > gh.version_key(current)


# --- the helper that puts the new exe in and starts it ----------------------------------------------------------------
def _ps(path):
    return "'" + str(path).replace("'", "''") + "'"


SCRIPT = r"""$ErrorActionPreference = 'SilentlyContinue'
$target = @TARGET@
$new = @NEW@
$log = @LOG@
$marker = @MARKER@
$staged = $target + '.ot24-replace'
$done = $false
for ($i = 0; $i -lt 480; $i++) {
    try {
        Copy-Item -LiteralPath $new -Destination $staged -Force -ErrorAction Stop
        Move-Item -LiteralPath $staged -Destination $target -Force -ErrorAction Stop
        $done = $true
        break
    } catch {
        Remove-Item -LiteralPath $staged -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 250
    }
}
if ($done) {
    Remove-Item -LiteralPath $new -Force -ErrorAction SilentlyContinue
    # The app is a PyInstaller onefile program. Its process environment points at the old unpacked _MEI folder
    # (_PYI_APPLICATION_HOME_DIR / _PYI_ARCHIVE_FILE); inheriting those into the new app makes it load python312.dll
    # from the deleted old folder. Clear them and ask PyInstaller to reset (RESET_ENVIRONMENT=1, set, not removed)
    # before starting the new exe. Also drop stale _MEI entries from PATH.
    foreach ($name in @('_PYI_APPLICATION_HOME_DIR', '_PYI_ARCHIVE_FILE', '_PYI_PARENT_PROCESS_LEVEL', '_PYI_SPLASH_IPC', '_MEIPASS', '_MEIPASS2')) {
        Remove-Item -LiteralPath ('Env:' + $name) -ErrorAction SilentlyContinue
    }
    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
    if ($env:PATH) {
        $env:PATH = (($env:PATH -split ';') | Where-Object { $_ -and $_ -notmatch '\\_MEI[0-9A-Fa-f]+(\\|$)' }) -join ';'
    }
    # The marker comes first: the new exe may be running before this script gets to its next line. When the new exe
    # cannot be started, the marker is taken back and update.log says why (the next start of the app tells it).
    Set-Content -LiteralPath $marker -Value $target -Encoding UTF8
    function Report-NoStart($why) {
        Remove-Item -LiteralPath $marker -Force -ErrorAction SilentlyContinue
        Set-Content -LiteralPath $log -Value ('The new version is in place but did not start: ' + $why) -Encoding UTF8
    }
    try { Start-Process -FilePath $target -WorkingDirectory (Split-Path -Parent $target) -ErrorAction Stop } catch { Report-NoStart $_.Exception.Message }
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
} else {
    Set-Content -LiteralPath $log -Value ('Could not replace ' + $target + '. Is its folder writable? The new file is ' + $new) -Encoding UTF8
}
"""


def marker_path():
    """The small file the helper leaves after it starts the new exe; the next start reports it once."""
    return paths.app_dir(paths.CACHE, 'app-update', 'restarted.txt')


def write_helper(folder, target, new, log, marker=None):
    """The PowerShell script that waits for the app to end, copies `new` over `target`, starts it and leaves a marker."""
    marker = marker or marker_path()
    path = os.path.join(folder, 'finish-update.ps1')
    text = (SCRIPT.replace('@TARGET@', _ps(target)).replace('@NEW@', _ps(new)).replace('@LOG@', _ps(log))
            .replace('@MARKER@', _ps(marker)))
    with open(path, 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(text)
    return path


def _launch_helper(path):
    """Start the helper with no console window. OSError when it cannot be started.

    Do not use DETACHED_PROCESS here: Windows PowerShell 5 exits immediately without running `-File` when
    DETACHED_PROCESS (or DETACHED_PROCESS|CREATE_NO_WINDOW) is set. CREATE_NO_WINDOW alone works and still lets
    the child outlive this process."""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    env = procs.clean_environment()
    for name in list(env):
        if name.startswith(('_PYI_', '_MEI')):
            del env[name]
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', path],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, close_fds=True, env=env)


def other_copies():
    """The process ids of other running copies of this exe. They keep the file locked, so it could not be replaced. Its own
    two processes (a onefile exe has a parent that unpacks it) do not count. [] when Windows does not say."""
    mine = {os.getpid(), os.getppid()}
    me = os.path.normcase(os.path.abspath(sys.executable))
    try:
        running = procs.processes()
    except OSError:
        return []
    return [pid for pid, name in running if pid not in mine and name.lower() == os.path.basename(me)
            and os.path.normcase(program_path(pid)) == me]


class UpdateCtl(Part):
    SLICES = {'appupdate': 'view'}
    CALLS = {'appupdate_check': 'check', 'appupdate_install': 'install', 'appupdate_cancel': 'cancel'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.info = None        # {'version', 'exe_sha', 'size'} from the repository's main branch
        self.checked = 0        # when it was last checked (time.time())
        self.problem = ''       # what the last check said when it could not read GitHub
        self.running = ''
        self.restarted = False  # the app was just restarted by the updater (told once, at this start)
        self._stop = threading.Event()

    def started(self):
        """If the helper left its marker, say once that the update finished, then delete it. If it left a problem in
        update.log, say that once instead and delete the log. No network."""
        self._tell_failed_update()
        try:
            path = marker_path()
            if not os.path.isfile(path):
                return
            os.remove(path)
        except OSError:
            return
        self.restarted = True
        self.ctl.say(f'Updated. You have version {VERSION}.', 'good')

    def _tell_failed_update(self):
        """update.log (written by the helper when it could not finish) is told once in plain words, then deleted. A
        leftover .ot24-new next to the exe, old enough that no helper can still use it, is removed with a note."""
        c = self.ctl
        notes = []
        try:
            log = os.path.join(paths.app_dir(paths.CACHE, 'app-update'), 'update.log')
            if os.path.isfile(log):
                try:
                    with open(log, encoding='utf-8-sig', errors='replace') as f:
                        why = ' '.join(f.read().split())
                finally:
                    os.remove(log)
                if why:
                    notes.append(f'The last update did not finish: {why[:300]} Start the app again, or press Update again.')
            left = os.path.abspath(sys.executable) + '.ot24-new'
            if self._frozen() and os.path.isfile(left) and time.time() - os.path.getmtime(left) > 600:
                os.remove(left)
                notes.append(f'A file left by an earlier update ({EXE_NAME}.ot24-new) was removed.')
        except OSError:
            pass
        if notes:
            c.say(' '.join(notes), 'bad')

    # --- what the About window shows
    def _frozen(self):
        return bool(getattr(sys, 'frozen', False))

    def view(self):
        c = self.ctl
        newer = _newer(self.info)
        if self.problem:
            text = self.problem
        elif self.restarted and self.info is None:
            text = f'The app was updated and restarted. You have version {VERSION}.'
        elif self.info is None:
            text = 'Check whether a newer version of the app is in its GitHub repository.'
        elif newer:
            text = f'Version {self.info["version"]} is out. You have {VERSION}.'
            if not self._frozen():
                text += ' This is a run from source, so update it with git pull (or build the exe with packaging\\build.ps1).'
        else:
            text = f'You have the newest version ({VERSION}).'
        return {'version': VERSION, 'latest': self.info['version'] if self.info else '', 'newer': newer,
                'frozen': self._frozen(), 'repo': f'https://github.com/{REPO}',
                'checked': friendly_date(self.checked) if self.checked else '',
                'text': text, 'busy': bool(c.busy), 'running': self.running,
                'can_cancel': bool(self.running == 'download' and self._frozen()),
                'can_check': not c.busy, 'can_install': bool(newer and self._frozen() and not c.busy)}

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    # --- looking at the repository
    def check(self):
        """Ask GitHub for the version and app file on the repository's main branch (a job)."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        self.problem = ''

        def work():
            return latest()

        def done(info):
            self.info, self.checked = info, time.time()
            c.changed('appupdate')
            c.say(f'Version {info["version"]} is out. Install it on Home.' if _newer(info) else f'You have the newest version ({VERSION}).',
                  'good' if not _newer(info) else 'caution')

        def failed(message):
            self.info, self.checked, self.problem = None, time.time(), message
            c.changed('appupdate')
            c.say(message, 'bad')
        c.job('Asking GitHub about a newer version of the app...', work, done, failed, expected=(gh.ReleaseError,))
        c.changed('appupdate')
        return None

    # --- getting the newer version
    def install(self):
        """Download the repository's app exe, check it, then replace this exe and restart (after asking about unsaved
        edits). Only the app itself changes."""
        c = self.ctl
        if self.info is None:
            return self._refuse('Press Check for updates first.')
        if not _newer(self.info):
            return self._refuse('You already have the newest version.')
        if not self.info.get('sha256'):
            return self._refuse('GitHub gives no checksum for the new version, so the app will not install what it '
                                'cannot check.')
        if not self._frozen():
            return self._refuse('This is a run from source, so the app cannot replace itself. Use git pull, or build the '
                                'exe with source\\packaging\\build.ps1.')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if other_copies():
            return self._refuse(f'Another Overtime from this folder is still running, so {EXE_NAME} cannot be replaced. Close '
                                f'its window. If you see none, end the other {EXE_NAME} in Task Manager (Details). Then '
                                'press Update again.')
        if getattr(c, 'close_app', None) is None:
            return self._refuse('The app cannot close itself to finish the update here. Close it and start the new version '
                                'yourself.')
        return c.shell.ask_unsaved('update the app', go=self._download)

    def _download(self):
        c, info = self.ctl, self.info
        target = os.path.abspath(sys.executable)
        top = paths.app_dir(paths.CACHE, 'app-update')
        self._stop.clear()
        self.running = 'download'
        c.changed('appupdate')

        def work():
            for old in os.listdir(top):                 # leftovers of an earlier try
                path = os.path.join(top, old)
                shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.remove(path)
            folder = tempfile.mkdtemp(prefix='get-', dir=top)
            new = target + '.ot24-new'
            try:
                def progress(got, total):
                    c.say(f'Downloading version {info["version"]}...', 'info', got / total if total else -1,
                          f'{got >> 20} of {info["size"] >> 20} MB')
                try:
                    data, _said = _read(info['url'], EXE_MAX, progress, cancelled=self._stop.is_set)
                except TypeError as err:
                    if 'cancelled' not in str(err):
                        raise
                    data, _said = _read(info['url'], EXE_MAX, progress)
                if self._stop.is_set():
                    raise UpdateCancelled('Cancelled. Nothing was changed.')
                if len(data) != info['size'] or hashlib.sha256(data).hexdigest() != info['sha256']:
                    raise gh.ReleaseError('The download is not the file the release describes (its size or checksum is '
                                          'wrong). Nothing was changed. Try again.')
                if data[:2] != b'MZ':
                    raise gh.ReleaseError('The download is not a program. Nothing was changed.')
                try:
                    with open(new, 'wb') as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                except OSError as err:
                    raise gh.file_problem(err, 'the new version') from err
                log = os.path.join(top, 'update.log')
                return write_helper(folder, target, new, log)
            except BaseException:
                try:
                    os.remove(new)
                except OSError:
                    pass
                raise

        def done(script):
            self.running = ''
            c.changed('appupdate')
            self._finish(script)

        def failed(message):
            was_cancelled = bool(self._stop.is_set())
            self.running = ''
            c.changed('appupdate')
            c.say('Cancelled. Nothing was changed.' if was_cancelled else message, 'info' if was_cancelled else 'bad')
        try:
            c.job(f'Downloading version {info["version"]}...', work, done, failed,
                  expected=(gh.ReleaseError, UpdateCancelled))
        except BaseException:
            self.running = ''
            c.changed('appupdate')
            raise
        return None

    def cancel(self):
        if self.running == 'download':
            self._stop.set()
            self.ctl.say('Cancelling the download...', 'info')
        return {'ok': True}

    def _finish(self, script):
        c, info = self.ctl, self.info
        try:
            _launch_helper(script)
        except OSError as err:
            c.say(f'The update downloaded, but its last step could not start ({err.strerror or err}). Close the app, then '
                  f'copy {EXE_NAME}.ot24-new over {EXE_NAME} and start it again.', 'bad')
            return
        c.say(f'Version {info["version"]} is downloaded. The app closes and starts the new version. '
                  'If it does not open, start OvertimeNHL24.exe again.', 'good')

        def close_soon():
            time.sleep(CLOSE_DELAY)
            close = getattr(c, 'close_app', None)
            if close:
                close()
        threading.Thread(target=close_soon, daemon=True, name='update-close').start()
