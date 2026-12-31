"""Get the TallCedar terminal. Overtime ships without it: the player presses Download, and one zip of the TallCedar-Terminal-Skills
repository is fetched and unpacked into <app folder>/terminal/pack.

Two kinds of files are in it. `terminal/` is code that will run, so each of its files must have the sha256 in pack.py, which
this Overtime was built with; one wrong, missing or extra file refuses the whole pack. The guides (.md in skills/ and
knowledge/) are text the AI reads; nothing else is taken out of the zip.
A pack file beside the exe (TallCedar-Terminal.zip) is used instead of the internet, under the same checks.
"""
import hashlib
import io
import os
import re
import shutil
import sys
import zipfile
import zlib

from ...app import paths, update_ctl
from . import pack

FOLDER = 'terminal'
BESIDE = 'TallCedar-Terminal.zip'
MOST_ZIP = 30 << 20
MOST_FILE = 5 << 20
MOST_FILES = 2000
GUIDE_ROOTS = ('skills', 'knowledge')
PART = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_. -]*')

MSG_NOT_OURS = 'The terminal that was downloaded is not the one this Overtime was made for. Nothing was changed.'
MSG_BROKEN = 'The downloaded file is damaged. Nothing was changed. Try again.'
MSG_BUSY = 'The terminal\'s folder could not be changed. Close the terminal, then try again.'


class FetchError(ValueError):
    """A plain sentence for the player."""


def folder(app_dir=None):
    return os.path.join(app_dir or paths.home_path(), FOLDER, 'pack')


def wrong(root):
    """True when the code in an unpacked pack is not exactly what pack.py lists."""
    found = {}
    top = os.path.join(root, 'terminal')
    for base, _dirs, files in os.walk(top):
        for name in files:
            path = os.path.join(base, name)
            with open(path, 'rb') as f:
                found[os.path.relpath(path, root).replace(os.sep, '/')] = hashlib.sha256(f.read()).hexdigest()
    return found != pack.FILES


def installed(app_dir=None):
    try:
        return os.path.isdir(folder(app_dir)) and not wrong(folder(app_dir))
    except OSError:
        return False


def _beside():
    if not getattr(sys, 'frozen', False):
        return ''
    path = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), BESIDE)
    return path if os.path.isfile(path) else ''


def read_zip(progress=None):
    beside = _beside()
    if beside:
        if os.path.getsize(beside) > MOST_ZIP:
            raise FetchError(MSG_NOT_OURS)
        with open(beside, 'rb') as f:
            return f.read()
    return update_ctl._read(pack.URL, MOST_ZIP, progress)[0]


def files_of(data):
    """{path: bytes} of what may be unpacked. FetchError when anything about the zip is not as it should be."""
    out, low = {}, set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MOST_FILES or sum(i.file_size for i in infos) > 4 * MOST_ZIP:
                raise FetchError(MSG_NOT_OURS)
            for info in infos:
                parts = info.filename.split('/')[1:]        # GitHub puts everything in one folder
                if not parts or parts[0] not in ('terminal', *GUIDE_ROOTS):
                    continue
                if parts[0] in GUIDE_ROOTS and not parts[-1].endswith('.md'):
                    continue
                name = '/'.join(parts)
                if not all(PART.fullmatch(p) and not p.endswith(('.', ' ')) for p in parts) or name.lower() in low \
                        or info.file_size > MOST_FILE:
                    raise FetchError(MSG_NOT_OURS)
                low.add(name.lower())
                out[name] = z.read(info)
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError):
        raise FetchError(MSG_BROKEN) from None
    code = {n: hashlib.sha256(b).hexdigest() for n, b in out.items() if n.startswith('terminal/')}
    if code != pack.FILES:
        raise FetchError(MSG_NOT_OURS)
    return out


def install(progress=None, app_dir=None):
    """Fetch, check, unpack beside the old pack, then swap. The old pack stays when anything fails."""
    files = files_of(read_zip(progress))
    at = folder(app_dir)
    new, old = at + '.new', at + '.old'
    try:
        for leftover in (new, old):
            if os.path.lexists(leftover):
                shutil.rmtree(leftover)
        for name, data in files.items():
            path = os.path.join(new, *name.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(data)
        if os.path.isdir(at):
            os.rename(at, old)
        try:
            os.rename(new, at)
        except OSError:
            if os.path.isdir(old):
                os.rename(old, at)
            raise
    except OSError:
        raise FetchError(MSG_BUSY) from None
    shutil.rmtree(old, ignore_errors=True)
    return at
