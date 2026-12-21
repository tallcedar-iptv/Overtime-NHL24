"""Updating the app itself from its own GitHub repository (`tallcedar-iptv/Overtime-NHL24`).

The About window has the button. It reads the repository's `main` branch: the version in
`source/overtime_roster/__init__.py` and `OvertimeNHL24.exe` at the top. When the version there is newer than the one
running, *Update* downloads that exe, checks its size and git blob hash against GitHub's API, and replaces only the
running exe: builds, the game folder, saves, rosters, settings and backups are never touched. A small PowerShell
helper waits for this process to end, puts the new file in its place and starts it again near the old one.

Nothing runs at the app's start: a look at GitHub follows the player's click. Requests go through net.py and say
nothing about the player (User-Agent only). A run from source (`python -m overtime_roster`) can check but cannot replace
itself; it is told to use git pull.
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error

from .. import EXE_NAME, REPO, VERSION
from . import ghrelease as gh, net, paths
from .registry import Part
from .shell import friendly_date

RAW = 'https://raw.githubusercontent.com/{repo}/main/'
API = 'https://api.github.com/repos/{repo}/contents/'
TIMEOUT = 30
EXE_MAX = 80 << 20           # bytes: the app exe is about 16 MB; anything far bigger is not it
CLOSE_DELAY = 1.0            # seconds between starting the helper and closing the app (the page shows the message)
_VERSION = re.compile(r"^\s*VERSION\s*=\s*['\"]([^'\"]+)['\"]", re.M)


# --- talking to GitHub (the one place that uses the network; tests replace _read) --------------------------------------
def _read(url, limit, progress=None):
    """(the bytes, the length GitHub said) of a URL. ReleaseError in plain words on any failure."""
    req = net.request(url, {'Cache-Control': 'no-cache'})
    try:
        with net.urlopen(req, TIMEOUT) as answer:
            total = int(answer.headers.get('Content-Length') or 0)
            parts, got = [], 0
            while block := answer.read(1 << 16):
                got += len(block)
                if got > limit:
                    raise gh.ReleaseError('The file on GitHub is far bigger than the app can be. Nothing was changed.')
                parts.append(block)
                if progress:
                    progress(got, total)
            return b''.join(parts), total
    except urllib.error.HTTPError as err:
        if err.code == 404:
            raise gh.ReleaseError("GitHub does not have that file in the repository's main branch any more.") from err
        raise gh.ReleaseError(f'GitHub answered with an error ({err.code}). Try again later.') from err
    except (OSError, http.client.HTTPException, TimeoutError) as err:
        if net.certificate_failed(err):
            raise gh.ReleaseError("GitHub's certificate could not be checked, so nothing was downloaded. Look at this "
                                  'PC\'s date and time, then try again.') from err
        raise gh.ReleaseError('GitHub did not answer. Check the internet connection, then try again.') from err


def blob_sha(data):
    """The git blob hash of some bytes: what GitHub's contents page gives as `sha` for a file."""
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def latest():
    """{'version', 'exe_sha', 'size'} of what the repository's main branch holds. ReleaseError when it, or the exe, is
    not there or cannot be read."""
    raw = _read(RAW.format(repo=REPO) + 'source/overtime_roster/__init__.py', 1 << 16)[0].decode('utf-8', 'replace')
    m = _VERSION.search(raw)
    if not m:
        raise gh.ReleaseError("The repository's version could not be read, so the app cannot tell whether it is newer.")
    version = gh.version_text(m.group(1)) or m.group(1).strip()
    body = _read(API.format(repo=REPO) + f'{EXE_NAME}?ref=main', 1 << 20)[0]
    try:
        meta = json.loads(body)
    except ValueError as err:
        raise gh.ReleaseError("GitHub's answer about the app file could not be read. Try again later.") from err
    sha, size = meta.get('sha'), meta.get('size')
    if not isinstance(sha, str) or not isinstance(size, int) or size <= 0:
        raise gh.ReleaseError(f'The repository has no {EXE_NAME} yet, so there is nothing to download.')
    return {'version': version, 'exe_sha': sha, 'size': size}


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
$done = $false
for ($i = 0; $i -lt 240; $i++) {
    try {
        Copy-Item -LiteralPath $new -Destination $target -Force -ErrorAction Stop
        $done = $true
        break
    } catch { Start-Sleep -Milliseconds 250 }
}
if ($done) {
    Remove-Item -LiteralPath $new -Force -ErrorAction SilentlyContinue
    Start-Process -FilePath $target -WorkingDirectory (Split-Path -Parent $target)
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
} else {
    Set-Content -LiteralPath $log -Value ('Could not replace ' + $target + '. Is its folder writable? The new file is ' + $new) -Encoding UTF8
}
"""


def write_helper(folder, target, new, log):
    """The PowerShell script that waits for the app to end, copies `new` over `target` and starts it."""
    path = os.path.join(folder, 'finish-update.ps1')
    text = (SCRIPT.replace('@TARGET@', _ps(target)).replace('@NEW@', _ps(new)).replace('@LOG@', _ps(log)))
    with open(path, 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(text)
    return path


def _launch_helper(path):
    """Start the helper detached, with no console window. OSError when it cannot be started."""
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', path],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, close_fds=True)


class UpdateCtl(Part):
    SLICES = {'appupdate': 'view'}
    CALLS = {'appupdate_check': 'check', 'appupdate_install': 'install'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.info = None        # {'version', 'exe_sha', 'size'} from the repository's main branch
        self.checked = 0        # when it was last checked (time.time())
        self.problem = ''       # what the last check said when it could not read GitHub

    # --- what the About window shows
    def _frozen(self):
        return bool(getattr(sys, 'frozen', False))

    def view(self):
        c = self.ctl
        newer = _newer(self.info)
        if self.problem:
            text = self.problem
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
                'text': text, 'busy': bool(c.busy),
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
            c.say(f'Version {info["version"]} is out.' if _newer(info) else f'You have the newest version ({VERSION}).',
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
        if not self._frozen():
            return self._refuse('This is a run from source, so the app cannot replace itself. Use git pull, or build the '
                                'exe with source\\packaging\\build.ps1.')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if getattr(c, 'close_app', None) is None:
            return self._refuse('The app cannot close itself to finish the update here. Close it and start the new version '
                                'yourself.')
        return c.shell.ask_unsaved('update the app', go=self._download)

    def _download(self):
        c, info = self.ctl, self.info
        target = os.path.abspath(sys.executable)
        top = paths.app_dir(paths.CACHE, 'app-update')

        def work():
            for old in os.listdir(top):                 # leftovers of an earlier try
                path = os.path.join(top, old)
                shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.remove(path)
            folder = tempfile.mkdtemp(prefix='get-', dir=top)
            new = target + '.ot24-new'
            try:
                url = RAW.format(repo=REPO) + EXE_NAME

                def progress(got, total):
                    c.say(f'Downloading version {info["version"]}...', 'info', got / total if total else -1,
                          f'{got >> 20} of {info["size"] >> 20} MB')
                data, _said = _read(url, EXE_MAX, progress)
                if len(data) != info['size'] or blob_sha(data) != info['exe_sha']:
                    raise gh.ReleaseError('The download is not the file GitHub describes (its size or checksum is wrong). '
                                          'Nothing was changed. Try again.')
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
            self._finish(script)

        def failed(message):
            c.say(message, 'bad')
        c.job(f'Downloading version {info["version"]}...', work, done, failed, expected=(gh.ReleaseError,))
        return None

    def _finish(self, script):
        c, info = self.ctl, self.info
        try:
            _launch_helper(script)
        except OSError as err:
            c.say(f'The update downloaded, but its last step could not start ({err.strerror or err}). Close the app, then '
                  f'copy {EXE_NAME}.ot24-new over {EXE_NAME} and start it again.', 'bad')
            return
        c.say(f'Version {info["version"]} is downloaded. The app closes and starts the new version...', 'good')

        def close_soon():
            time.sleep(CLOSE_DELAY)
            close = getattr(c, 'close_app', None)
            if close:
                close()
        threading.Thread(target=close_soon, daemon=True, name='update-close').start()
