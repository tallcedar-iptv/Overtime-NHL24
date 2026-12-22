"""The builds' releases on GitHub: which is the newest, its files, a checked download and a careful unpacking. Nothing here
touches an install (patch_ctl.py does that) and nothing runs at the app's start: a look at GitHub follows the player's
click, or the once-a-day switch on the Patch tab. Requests go through net.py and say nothing about the player.

The newest release is found by its version number. GitHub's list cannot be trusted for that: HajDEO's has been out of
order, and on 19 Dec 2026 it left out v0.9.5 while releases/latest named it. So both are read and put together.

A file is used only when its size and its sha256 are the ones GitHub's API gives for it. A release without a sha256 is
refused. A zip with one unsafe name in it is refused whole.
"""
import datetime
import errno
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import urllib.error
import zipfile

from . import net

REPOS = {'hilals': 'hilals/nhl24pc', 'hajdeo': 'HajDEO/nhl24pc'}
TOOL = 'hilals/nhl24-roster-tool'
# hilals v1.0.2's nhl24.exe as shipped (the file our rebuilt exe replaces on APP_VER 01.00)
HILALS_102 = 'a527ce47ab7d365bc936faf46c52416952b1b5da7eb0923cc6e72628150f09a3'
# The rebuilt hilals v1.0.2 nhl24.exe with the APP_VER-aware Utah branding hook (01.00 and 01.60), pinned to one
# immutable release asset. Downloaded straight by URL: no GitHub API lookup and no listing gap.
UTAH_EXE = {'name': 'hilals-nhl24-1.0.2-utah.exe',
            'url': 'https://github.com/tallcedar-iptv/Overtime-NHL24/releases/download/v0.1.7/hilals-nhl24-1.0.2-utah.exe',
            'size': 59892224,
            'sha256': 'b9e6488ae22704b87de3ff9cbbe68f2d9f5455b0d9e1af4324f943e3da960bed'}
API = 'https://api.github.com/repos/'
TIMEOUT = 20
BLOCK = 1 << 18
ANSWER_MAX = 16 << 20           # bytes of one answer of the API
UNPACKED_MAX = 1 << 30          # bytes a release may unpack to
GAME = 'nhl24.exe'
SINGLE = (GAME, 'launcher.exe')         # hilals also publishes these two by themselves
PROGRAM = ('.exe', '.dll', '.png')      # beside nhl24.exe; with the README, all an update may replace
README = ('readme.txt', 'readme.md')
PATCHES = 'user/patches/'

_VERSION = re.compile(r'(\d+(?:\.\d+)+)([a-z]?)(?![a-z0-9])')
_EARLY = re.compile(r'(?:alpha|beta|preview|nightly|test|rc\d*)(?![a-z])')
_ZIP = re.compile(r'nhl24-pc-v?\d[\d.]*[a-z]?(-ready-to-run)?\.zip')
_UTAH = re.compile(r'(?:utah|mammoth).*\.zip')      # hilals' Utah Mammoth + roster pack, beside the build
_DEVICE = re.compile(r'(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?', re.I)


class ReleaseError(Exception):
    """Told to the player as it is."""


class RateLimited(ReleaseError):
    """GitHub answers no more for a while."""


class Cancelled(Exception):
    """The player pressed Cancel."""


# --- versions ------------------------------------------------------------------------------------------------------------
def version_text(text):
    """'v0.9.3c' -> '0.9.3c'; '' for none."""
    m = _VERSION.search(str(text or '').lower())
    return m.group(1) + m.group(2) if m else ''


def version_key(text):
    """For comparing: 0.9.3 < 0.9.3a < 0.9.3c < 0.9.4 < 0.9.10, and 1.0.2 = 1.0.2.0. None for no version."""
    m = _VERSION.search(str(text or '').lower())
    if not m:
        return None
    numbers = [int(n) for n in m.group(1).split('.')]
    while numbers[-1:] == [0]:
        numbers.pop()
    return numbers, m.group(2)


# --- what GitHub says ------------------------------------------------------------------------------------------------------
def _limited(err):
    headers = err.headers or {}
    wait = ''
    try:
        stamp = int(headers.get('X-RateLimit-Reset') or 0)
        if headers.get('Retry-After'):
            stamp = datetime.datetime.now().timestamp() + int(headers['Retry-After'])
        if stamp:
            wait = f' after {datetime.datetime.fromtimestamp(stamp + 59):%H:%M}'
    except (ValueError, OSError, OverflowError):
        pass
    return RateLimited(f'GitHub answers only so many questions an hour from one connection. Try again{wait or " in an hour"}.')


def _refused(err):
    """A failed request in plain words."""
    if isinstance(err, urllib.error.HTTPError):
        left = (err.headers or {}).get('X-RateLimit-Remaining')
        if err.code == 429 or (err.code == 403 and (left == '0' or (err.headers or {}).get('Retry-After'))):
            return _limited(err)
        if err.code == 404:
            return ReleaseError('GitHub does not have that page or file any more.')
        return ReleaseError(f'GitHub answered with an error ({err.code}). Try again later.')
    if net.certificate_failed(err):
        return ReleaseError("GitHub's certificate could not be checked, so nothing was downloaded. Look at this PC's date and "
                            'time, then try again.')
    return ReleaseError('GitHub did not answer. Check the internet connection, then try again.')


def _ask(path, missing_ok=False):
    """The API's answer, decoded; None when it has no such page and that is fine."""
    req = net.request(API + path, {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
    try:
        with net.urlopen(req, TIMEOUT) as answer:
            data = answer.read(ANSWER_MAX + 1)
    except urllib.error.HTTPError as err:
        if err.code == 404 and missing_ok:
            return None
        raise _refused(err) from err
    except (OSError, http.client.HTTPException) as err:
        raise _refused(err) from err
    try:
        if len(data) > ANSWER_MAX:
            raise ValueError('too long')
        return json.loads(data)
    except ValueError as err:
        raise ReleaseError("GitHub's answer could not be read. Try again later.") from err


def _release(raw, repo):
    """What the app keeps of one release, or None for one to leave out (a draft, a try-out, no version)."""
    if not isinstance(raw, dict) or raw.get('draft') or raw.get('prerelease'):
        return None
    tag = str(raw.get('tag_name') or '')
    if version_key(tag) is None or _EARLY.search(tag.lower()):
        return None
    home = f'https://github.com/{repo}/releases/download/'.lower()
    assets = []
    for a in raw.get('assets') or []:
        url, name = str(a.get('browser_download_url') or ''), str(a.get('name') or '')
        if a.get('state', 'uploaded') != 'uploaded' or not url.lower().startswith(home) or not isinstance(a.get('size'), int):
            continue
        m = re.fullmatch(r'sha256:([0-9a-f]{64})', str(a.get('digest') or '').lower())
        assets.append({'name': name, 'size': a['size'], 'sha256': m.group(1) if m else '', 'url': url})
    return {'tag': tag, 'version': version_text(tag), 'date': str(raw.get('published_at') or ''),
            'notes': plain_notes(raw.get('body')), 'assets': assets}


def releases(repo):
    """Every finished release of a repository, the highest version first."""
    listed = _ask(f'{repo}/releases?per_page=100')
    if not isinstance(listed, list):
        raise ReleaseError("GitHub's answer could not be read. Try again later.")
    latest = _ask(f'{repo}/releases/latest', missing_ok=True)
    found = {}
    for raw in [*listed, latest]:
        r = _release(raw, repo)
        if r:
            found[r['tag']] = r
    return sorted(found.values(), key=lambda r: (version_key(r['tag']), r['date']), reverse=True)


def files_for(release):
    """The files of a release an update needs: [the ready-to-run zip], or [nhl24.exe, launcher.exe] when there is no
    zip; [] when it has nothing for Windows."""
    zips = [(m.group(1) is None, a['name'], a) for a in release['assets'] if (m := _ZIP.fullmatch(a['name'].lower()))]
    if zips:
        return [min(zips, key=lambda z: z[:2])[2]]
    single = {a['name'].lower(): a for a in release['assets']}
    return [single[n] for n in SINGLE if n in single] if GAME in single else []


def utah_for(release):
    """The Utah Mammoth pack asset of a hilals release (a separate zip: textures + a roster slot), or None."""
    return next((a for a in release['assets']
                 if a['name'].lower().endswith('.zip') and _UTAH.search(a['name'].lower()) and not _ZIP.fullmatch(a['name'].lower())),
                None)


def plain_notes(text):
    """A release's text without Markdown's marks: it is shown as plain text, never as a page."""
    text = str(text or '').replace('\r\n', '\n')
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'!\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'^#{1,6}\s*', '', text, flags=re.M)
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text, flags=re.S).replace('`', '')
    text = re.sub(r'^(\s*)[*-]\s+', r'\1• ', text, flags=re.M)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


# --- files ---------------------------------------------------------------------------------------------------------------
SECURITY = (225, 226)       # ERROR_VIRUS_INFECTED, ERROR_VIRUS_DELETED
FULL = (39, 112)            # ERROR_HANDLE_DISK_FULL, ERROR_DISK_FULL
IN_USE = (5, 32, 33)        # ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION


def file_problem(err, what='the download'):
    """An OSError about a file in plain words (a ReleaseError)."""
    if err.errno == errno.EINVAL and getattr(err, 'winerror', None) is None and err.filename:
        err = _why_unreadable(str(err.filename)) or err
    code = getattr(err, 'winerror', None)
    name = os.path.basename(str(err.filename or ''))
    if code in SECURITY:
        return ReleaseError(f'Windows Security stopped {what}: it says {name or "the file"} holds a virus or unwanted software. '
                            'The app did not open it. Windows Security > Protection history says what it found.')
    if code in FULL or err.errno == errno.ENOSPC:
        return ReleaseError('The disk is full. Make some room, then try again.')
    if code in IN_USE or isinstance(err, PermissionError):
        return ReleaseError(f'{name or "A file"} is in use by another program, or Windows does not let it be changed. Close '
                            'the game, its launcher and any window on that folder, then try again.')
    if isinstance(err, FileNotFoundError):
        return ReleaseError(f'{name or "A file"} went missing while it was being used. A virus scanner may have taken it.')
    return ReleaseError(f'Windows could not read or write {name or "a file"} ({err.strerror or err}).')


def sha256_of(path):
    digest = hashlib.sha256()
    # Windows Security refuses the first read, not the opening, of some files; Python may then say only EINVAL
    with open(path, 'rb') as f:
        while block := f.read(BLOCK):
            digest.update(block)
    return digest.hexdigest()


def room_for(folder, size):
    """ReleaseError when the disk of `folder` has not got `size` bytes left, with a little over."""
    size += 64 << 20
    free = shutil.disk_usage(folder).free
    if free < size:
        raise ReleaseError(f'The disk is too full: {size >> 20} MB are needed and {free >> 20} MB are free. Make some room, '
                           'then try again.')


def download(asset, folder, progress=None, cancelled=None):
    """Fetch one file into `folder` and check it. Returns its path; nothing is left behind when it is not right."""
    if not asset['sha256']:
        raise ReleaseError(f"GitHub gives no checksum for {asset['name']}, so it cannot be checked. It was not downloaded.")
    room_for(folder, asset['size'] * 3)     # the zip and what comes out of it
    if not _safe(asset['name']) or '/' in asset['name']:
        raise ReleaseError('The file on GitHub has a name that cannot be used. It was not downloaded.')
    path = os.path.join(folder, asset['name'])
    try:
        digest, got = hashlib.sha256(), 0
        try:
            with net.urlopen(net.request(asset['url']), TIMEOUT) as answer, open(path, 'wb') as f:
                while True:
                    if cancelled and cancelled():
                        raise Cancelled
                    try:
                        block = answer.read(BLOCK)
                    except (OSError, http.client.HTTPException) as err:
                        raise ReleaseError('The download broke off. Check the internet connection, then try again.') from err
                    if not block:
                        break
                    got += len(block)
                    if got > asset['size']:
                        break
                    f.write(block)
                    digest.update(block)
                    if progress:
                        progress(got, asset['size'])
                f.flush()
                os.fsync(f.fileno())
        except http.client.HTTPException as err:
            raise _refused(err) from err
        if got != asset['size'] or digest.hexdigest() != asset['sha256']:
            raise ReleaseError(f"{asset['name']} did not arrive as GitHub describes it (its size or checksum is wrong). It was "
                               'deleted. Try again.')
        if os.path.getsize(path) != got or sha256_of(path) != asset['sha256']:
            raise ReleaseError(f"{asset['name']} was changed on this PC after the download. It was deleted.")
        return path
    except BaseException as err:
        told = err
        if isinstance(err, (urllib.error.URLError, TimeoutError, ConnectionError)):     # URLError is an OSError
            told = _refused(err)
        elif isinstance(err, OSError):
            told = file_problem(err)        # before it is deleted: Windows is asked why it cannot be read
        try:
            os.remove(path)
        except OSError:
            pass
        if told is err:
            raise
        raise told from err


def _why_unreadable(path):
    """Windows' own error for a file that cannot be opened (Python's open only says 'Invalid argument' for a file
    Windows Security blocks). None when it can be opened now."""
    if os.name != 'nt':
        return None
    import ctypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                ctypes.c_uint32, ctypes.c_void_p)
    k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = k32.CreateFileW(path, 0x80000000, 7, None, 3, 0, None)     # GENERIC_READ, share all, OPEN_EXISTING
    if handle in (None, ctypes.c_void_p(-1).value):
        code = ctypes.get_last_error()
        return OSError(0, ctypes.FormatError(code), path, code)
    k32.CloseHandle(handle)
    return None


def _safe(name):
    """Whether a name in a zip stays inside the folder it is unpacked to."""
    parts = name.rstrip('/').split('/')
    return bool(name) and not any(
        p in ('', '.', '..') or p != p.rstrip(' .') or _DEVICE.fullmatch(p) or any(c in '\\:*?"<>|' or ord(c) < 32 for c in p)
        for p in parts)


def unpack(path, folder):
    """Take the program files and the game patches out of a release's zip, into a new folder. Returns
    {name as in the install, with '/': path}. What else is in the zip (settings, controls) stays there."""
    os.mkdir(folder)        # an error when it exists: nothing that was there can be mixed in
    broken = ReleaseError('The downloaded zip is damaged. Nothing was changed.')
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            seen = set()
            for i in infos:
                kind = stat.S_IFMT(i.external_attr >> 16)
                if (not _safe(i.orig_filename) or not _safe(i.filename) or i.filename.lower() in seen or i.flag_bits & 1
                        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ReleaseError('The zip holds a file with an unsafe name, so it was not opened. Nothing was changed.')
                seen.add(i.filename.lower())
            if sum(i.file_size for i in infos) > UNPACKED_MAX:
                raise ReleaseError('The zip is far bigger than a build can be, so it was not opened. Nothing was changed.')
            top = [i.filename[:-len(GAME)] for i in infos if i.filename.lower().rsplit('/', 1)[-1] == GAME]
            if len(top) != 1 or top[0].count('/') > 1:
                raise ReleaseError('The zip does not hold one nhl24.exe, so it is not a ready-to-run build. Nothing was changed.')
            out = {}
            for i in infos:
                name = i.filename[len(top[0]):] if i.filename.startswith(top[0]) else ''
                low = name.lower()
                wanted = ('/' not in name and (low.endswith(PROGRAM) or low in README)) \
                    or (low.startswith(PATCHES) and low.endswith('.xml') and low.count('/') == 2)
                if i.is_dir() or not wanted:
                    continue
                to = os.path.join(folder, *name.split('/'))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with z.open(i) as src, open(to, 'xb') as dst:       # reading to the end checks the file's CRC
                    shutil.copyfileobj(src, dst, BLOCK)
                if os.path.getsize(to) != i.file_size:
                    raise broken
                out[name] = to
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, RuntimeError, ValueError) as err:
        raise broken from err
    except OSError as err:
        raise file_problem(err) from err
    except Exception as err:
        if type(err).__module__ in ('zlib', 'lzma', '_lzma'):
            raise broken from err
        raise
    check_program(next(p for n, p in out.items() if n.lower() == GAME))
    return out


def unpack_all(path, folder):
    """Every file of a release's zip, into a new folder, for a build taken for the first time. The folder that holds
    nhl24.exe is returned. Same checks as unpack: unsafe names, links and an oversized zip are refused whole."""
    os.mkdir(folder)        # an error when it exists: nothing that was there can be mixed in
    broken = ReleaseError('The downloaded zip is damaged. Nothing was changed.')
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            seen = set()
            for i in infos:
                kind = stat.S_IFMT(i.external_attr >> 16)
                if (not _safe(i.orig_filename) or not _safe(i.filename) or i.filename.lower() in seen or i.flag_bits & 1
                        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ReleaseError('The zip holds a file with an unsafe name, so it was not opened. Nothing was changed.')
                seen.add(i.filename.lower())
            if sum(i.file_size for i in infos) > UNPACKED_MAX:
                raise ReleaseError('The zip is far bigger than a build can be, so it was not opened. Nothing was changed.')
            exes = [i.filename for i in infos if i.filename.lower().rsplit('/', 1)[-1] == GAME]
            if len(exes) != 1 or exes[0].count('/') > 1:
                raise ReleaseError('The zip does not hold one nhl24.exe, so it is not a ready-to-run build. Nothing was changed.')
            for i in infos:
                if i.is_dir():
                    continue
                to = os.path.join(folder, *i.filename.split('/'))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with z.open(i) as src, open(to, 'xb') as dst:       # reading to the end checks the file's CRC
                    shutil.copyfileobj(src, dst, BLOCK)
                if os.path.getsize(to) != i.file_size:
                    raise broken
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, RuntimeError, ValueError) as err:
        raise broken from err
    except OSError as err:
        raise file_problem(err) from err
    except Exception as err:
        if type(err).__module__ in ('zlib', 'lzma', '_lzma'):
            raise broken from err
        raise
    root = os.path.join(folder, *exes[0].split('/')[:-1])
    check_program(os.path.join(root, GAME))
    return root


def unpack_utah(path, folder):
    """Extract hilals' Utah Mammoth pack from its release zip into a new folder. Returns {'slot': the roster slot's
    folder (named as its NAME says), 'textures': [the .dds files], 'name': the original slot name}. Same safety checks
    as unpack: unsafe names, links and an oversized zip are refused whole; a zip without a roster slot or textures is
    refused too."""
    os.mkdir(folder)
    broken = ReleaseError('The downloaded zip is damaged. Nothing was changed.')
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            seen = set()
            for i in infos:
                kind = stat.S_IFMT(i.external_attr >> 16)
                if (not _safe(i.orig_filename) or not _safe(i.filename) or i.filename.lower() in seen or i.flag_bits & 1
                        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ReleaseError('The zip holds a file with an unsafe name, so it was not opened. Nothing was changed.')
                seen.add(i.filename.lower())
            if sum(i.file_size for i in infos) > UNPACKED_MAX:
                raise ReleaseError('The zip is far bigger than the Utah Mammoth pack can be, so it was not opened. Nothing '
                                   'was changed.')
            for i in infos:
                if i.is_dir():
                    continue
                to = os.path.join(folder, *i.filename.split('/'))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with z.open(i) as src, open(to, 'xb') as dst:       # reading to the end checks the file's CRC
                    shutil.copyfileobj(src, dst, BLOCK)
                if os.path.getsize(to) != i.file_size:
                    raise broken
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, RuntimeError, ValueError) as err:
        raise broken from err
    except OSError as err:
        raise file_problem(err) from err
    except Exception as err:
        if type(err).__module__ in ('zlib', 'lzma', '_lzma'):
            raise broken from err
        raise
    slot = os.path.join(folder, 'slot')
    if not all(os.path.isfile(os.path.join(slot, n)) for n in ('DATA', 'INDEX', 'NAME')):
        raise ReleaseError("The zip is not hilals' Utah Mammoth pack (it has no roster slot in it). Nothing was changed.")
    textures = []
    tex_dir = os.path.join(folder, 'user', 'texture_override')
    if os.path.isdir(tex_dir):
        textures = [os.path.join(tex_dir, n) for n in sorted(os.listdir(tex_dir))
                    if n.lower().endswith('.dds') and os.path.isfile(os.path.join(tex_dir, n))]
    if not textures:
        raise ReleaseError("The zip is not hilals' Utah Mammoth pack (it has no textures in it). Nothing was changed.")
    try:
        name = open(os.path.join(slot, 'NAME'), encoding='utf-8', errors='replace').read().strip()
    except OSError as err:
        raise file_problem(err) from err
    if re.fullmatch(r'RosterCustom\d+', name):
        better = os.path.join(folder, name)
        if not os.path.exists(better):
            os.rename(slot, better)
            slot = better
    return {'slot': slot, 'textures': textures, 'name': name}


def check_program(path):
    try:
        with open(path, 'rb') as f:
            good = f.read(2) == b'MZ'
    except OSError as err:
        raise file_problem(err) from err
    if not good:
        raise ReleaseError(f'{os.path.basename(path)} in the download is not a program. Nothing was changed.')
