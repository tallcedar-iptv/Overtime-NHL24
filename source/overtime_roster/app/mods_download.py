"""Add a mod package from a link: download with progress, pause, resume (also after a restart) and cancel.

A package Overtime knows (assets/mods/known.json) is checked piece by piece against that list; only bad or missing
pieces are fetched. Any other link is "not verified" unless the player gives its SHA-256. Nothing is requested until
`start` or `resume` is called, and nothing is ever installed from here. The server is not trusted: the file name comes
from the link and is cleaned, and a known package never grows past its listed size.

The piece list and the idea of checking it are ICEHOUSE's (icehouse/feed.py, used with permission; see NOTICE.md).
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse

from . import durable, net

KNOWN_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'mods', 'known.json')
READ = 256 * 1024
MARGIN = 256 * 1024 * 1024              # kept free beside what the download still needs
LARGEST = 64 * 1024 ** 3
TIMEOUT = 30
TRIES = 6                               # broken connections in a row without getting anywhere
PIECE_TRIES = 3                         # times one piece of a known package may arrive damaged
WAIT = 5.0
EXT = '.cimspkg'
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
RUNNING = ('checking', 'downloading')


class Problem(Exception):
    """A plain sentence for the player."""


class _Stopped(Exception):
    pass


def known_packages(path=KNOWN_FILE):
    """[{name, version, file, size, piece, pieces, url, need, files, notes}] of the bundled list; [] when unreadable."""
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        size, piece, pieces = d['size'], d['piece'], [p.lower() for p in d['pieces']]
        if type(size) is not int or type(piece) is not int or size <= 0 or piece <= 0 \
                or len(pieces) != -(-size // piece) or not all(re.fullmatch(r'[0-9a-f]{64}', p) for p in pieces):
            return []
        return [dict(d, pieces=pieces)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def check_url(url):
    """The link, or Problem."""
    url = str(url or '').strip()
    try:
        parts = urllib.parse.urlsplit(url)
        ok = parts.scheme.lower() in ('http', 'https') and parts.hostname and not parts.username \
            and not parts.password and len(url) <= 2000 and not any(ord(c) <= 32 or ord(c) == 127 for c in url)
        parts.port                                          # noqa: B018 (a bad port raises here)
    except ValueError:
        ok = False
    if not ok:
        raise Problem('Paste a full link that starts with http:// or https://.')
    return url


def safe_name(url):
    """A harmless file name ending in .cimspkg from the last part of the link."""
    last = urllib.parse.unquote(urllib.parse.urlsplit(url).path).replace('\\', '/').split('/')[-1]
    if last.lower().endswith(EXT):
        last = last[:-len(EXT)]
    stem = re.sub(r'[^\w .()-]', '_', last).strip(' .')[:100].strip(' .')
    if not stem or stem.split('.')[0].upper() in RESERVED:
        stem = 'download'
    return stem + EXT


def _gb(n):
    return f'{n / 1024 ** 3:.1f} GB'


class Download:
    """One download at a time, in its own thread. `changed()` is called when what `view()` gives has changed."""

    def __init__(self, folder, changed=None, known=None):
        self.folder = os.path.abspath(folder)
        self.known = known_packages() if known is None else known
        self.changed = changed or (lambda: None)
        self.wait_s = WAIT
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._how = ''                          # 'pause' | 'cancel' while stopping
        self._thread = None
        self._told = 0.0
        self.job = None
        self._reset()
        self._load()

    # --- state ----------------------------------------------------------------------------------------------------------
    def _reset(self):
        self.state = {'status': 'idle', 'url': '', 'name': '', 'done': 0, 'total': 0, 'verified': '', 'message': '',
                      'path': '', 'known': False, 'resumable': True}

    def view(self):
        with self._lock:
            return dict(self.state)

    def _set(self, throttle=False, **values):
        with self._lock:
            self.state.update(values)
            now = time.monotonic()
            if throttle and now - self._told < 0.5:
                return
            self._told = now
        self.changed()

    @property
    def _job_file(self):
        return os.path.join(self.folder, 'download.json')

    def _paths(self):
        final = os.path.join(self.folder, self.job['name'])
        return final, final + '.part'

    def _save(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self._job_file + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.job, f)
        durable.replace(tmp, self._job_file)

    def _clean_orphans(self):
        """A record that cannot be read, or a part with no record, can never be resumed: remove them."""
        try:
            names = os.listdir(self.folder)
        except OSError:
            return
        for name in names:
            if name == 'download.json' or name.endswith(EXT + '.part'):
                try:
                    os.remove(os.path.join(self.folder, name))
                except OSError:
                    pass

    def _load(self):
        """What an earlier run of the app left: paused, or done. Looks at the disk only."""
        try:
            with open(self._job_file, encoding='utf-8') as f:
                job = json.load(f)
            url = check_url(job['url'])
            name = job['name']
            if name != safe_name(urllib.parse.quote(name)) or type(job['size']) is not int \
                    or not isinstance(job['sha256'], str) or not isinstance(job['tag'], str):
                raise ValueError('bad record')
        except (OSError, ValueError, KeyError, TypeError, Problem, RecursionError):
            self._clean_orphans()
            return
        self.job = job
        final, part = self._paths()
        known = self._known_for(url)
        total = known['size'] if known else job['size']
        if job.get('finished') and os.path.isfile(final):
            try:
                st = os.stat(final)
            except OSError:
                st = None
            if st is not None and job.get('final_size') == st.st_size and job.get('final_mtime') == st.st_mtime_ns:
                self.state.update(status='done', url=url, name=name, total=total, done=st.st_size,
                                  path=final, known=bool(known), verified=job['finished'])
                return
            job['finished'] = ''
            self._save()
            self.state.update(status='paused', url=url, name=name, total=total, known=bool(known), done=0,
                              message='The downloaded file changed on disk. Resume to check it again.')
        elif os.path.isfile(part):
            self.state.update(status='paused', url=url, name=name, total=total, known=bool(known),
                              done=min(os.path.getsize(part), total or os.path.getsize(part)))
        else:
            self.job = None

    def _known_for(self, url):
        name = urllib.parse.unquote(urllib.parse.urlsplit(url).path).split('/')[-1]
        return next((k for k in self.known if url == k.get('url') or name == k.get('file')), None)

    # --- the player's buttons -------------------------------------------------------------------------------------------
    def start(self, url, sha256=''):
        """'' or why it did not start."""
        with self._lock:
            try:
                url = check_url(url)
                sha256 = str(sha256 or '').strip().lower()
                if sha256 and not re.fullmatch(r'[0-9a-f]{64}', sha256):
                    raise Problem('A SHA-256 is 64 characters, 0-9 and a-f.')
                if self.state['status'] in RUNNING:
                    raise Problem('A download is already running.')
                if self.job and not self.job.get('finished'):
                    if self.job['url'] != url:
                        raise Problem('Resume or cancel the paused download first.')
                    self.job['sha256'] = sha256 or self.job['sha256']
                    return self.resume()
                known = self._known_for(url)
                name = safe_name(url)
                stem, n = name[:-len(EXT)], 1
                while True:
                    final = os.path.join(self.folder, name)
                    if not os.path.exists(final) and not os.path.exists(final + '.part'):
                        break
                    if known and os.path.isfile(final) and os.path.getsize(final) == known['size']:
                        break                       # probably this very package: it is checked, not fetched again
                    n += 1
                    name = f'{stem} ({n}){EXT}'
                self.job = {'url': url, 'name': name, 'sha256': sha256, 'size': known['size'] if known else 0,
                            'tag': '', 'finished': ''}
                self._save()
            except Problem as err:
                return str(err)
            except OSError as err:
                return f'The download folder could not be written: {err.strerror or err}.'
            self._reset()
            self.state.update(url=url, name=name, total=self.job['size'], known=bool(known))
            self._go()
        return ''

    def resume(self):
        thread = self._thread
        if thread and self._how:
            thread.join(5)
        with self._lock:
            if self.state['status'] in RUNNING or (thread and thread.is_alive()):
                return 'A download is already running.'
            if not self.job or self.job.get('finished'):
                return 'There is no download to resume.'
            self._go()
        return ''

    def pause(self):
        with self._lock:
            if self.state['status'] in RUNNING:
                self._how = 'pause'
                self._stop.set()

    def cancel(self):
        with self._lock:
            if self.state['status'] in RUNNING:
                self._how = 'cancel'
                self._stop.set()
                return
            self._forget()
        self.changed()

    def wait(self, timeout=30):
        if self._thread:
            self._thread.join(timeout)

    def _forget(self):
        """Removes the unfinished file and the record. A finished package stays."""
        if self.job:
            try:
                for path in ([self._paths()[1]] if not self.job.get('finished') else []) + [self._job_file]:
                    if os.path.exists(path):
                        os.remove(path)
            except OSError:
                pass
        self.job = None
        self._reset()

    def _go(self):
        self._how = ''
        self._stop = threading.Event()
        self.state.update(status='checking', message='')
        self._thread = threading.Thread(target=self._run, daemon=True, name='mods-download')
        self._thread.start()

    # --- the thread -----------------------------------------------------------------------------------------------------
    def _run(self):
        try:
            self.changed()
            known = self._known_for(self.job['url'])
            verified = self._known_package(known) if known else self._other()
            final, part = self._paths()
            if os.path.exists(part):
                durable.replace(part, final)
            self.job['finished'] = verified
            st = os.stat(final)
            self.job['final_size'] = st.st_size
            self.job['final_mtime'] = st.st_mtime_ns
            self._save()
            self._set(status='done', verified=verified, path=final, done=os.path.getsize(final),
                      total=os.path.getsize(final), message='')
        except _Stopped:
            if self._how == 'cancel':
                with self._lock:
                    self._forget()
                self.changed()
            else:
                self._set(status='paused')
        except Problem as err:
            self._set(status='error', message=str(err))
        except OSError as err:
            self._set(status='error', message=f'The download could not be saved: {err.strerror or err}.')
        except Exception as err:  # noqa: BLE001 (the page must not stay at "downloading")
            self._set(status='error', message=f'The download failed: {err}.')

    def _check_stop(self):
        if self._stop.is_set():
            raise _Stopped

    def _space(self, need):
        free = shutil.disk_usage(self.folder).free
        if free < need + MARGIN:
            raise Problem(f'Not enough space on the drive: the download needs {_gb(need + MARGIN)}, '
                          f'{_gb(free)} are free.')

    def _open(self, start=0, end=None, tag=''):
        url = self.job['url']
        headers = {}
        if start or end is not None:
            headers['Range'] = f'bytes={start}-{"" if end is None else end - 1}'
            if tag:
                headers['If-Range'] = tag
        r = net.urlopen(net.request(url, headers), TIMEOUT)
        final = urllib.parse.urlsplit(r.geturl()).scheme.lower()
        if final not in ('http', 'https') or (url.lower().startswith('https:') and final != 'https'):
            r.close()
            raise Problem('The link leads to an address that is not safe, so nothing was downloaded.')
        return r

    @staticmethod
    def _range_of(r):
        """(first byte, whole size) of a 206 answer."""
        m = re.fullmatch(r'bytes (\d+)-\d+/(\d+)', str(r.headers.get('Content-Range') or '').strip())
        if not m:
            raise Problem('The server sent an answer that makes no sense.')
        return int(m[1]), int(m[2])

    @staticmethod
    def _length(r):
        text = str(r.headers.get('Content-Length') or '')
        return int(text) if text.isdigit() else 0

    def _broken(self, err, failures):
        """After a connection failed: waits, or raises Problem when trying again is no use."""
        if net.certificate_failed(err):
            raise Problem('The server\'s security certificate could not be checked, so nothing was downloaded.')
        if isinstance(err, urllib.error.HTTPError) and err.code < 500 and err.code != 429:
            raise Problem(f'The server does not give this file (answer {err.code}).')
        if failures >= TRIES:
            raise Problem('The connection keeps breaking. Press Resume to go on from here.')
        if self._stop.wait(self.wait_s):
            raise _Stopped

    def _other(self):
        """A link Overtime knows nothing about, one stretch from where the file ends."""
        final, part = self._paths()
        failures = 0
        while True:
            self._check_stop()
            at = os.path.getsize(part) if os.path.exists(part) else 0
            total = self.job['size']
            if total and at == total:
                break
            if total and at > total:
                at = 0
            before = at
            try:
                with self._open(at, tag=self.job['tag'] if at else '') as r:
                    if at and r.status == 206:
                        first, whole = self._range_of(r)
                        if first != at or (total and whole != total):
                            os.remove(part)             # another file now: from the start
                            self.job.update(size=0, tag='')
                            continue
                        total = whole
                    elif r.status == 200:
                        if at:
                            self._set(resumable=False)
                        at, total = 0, self._length(r)
                    else:
                        raise Problem(f'The server gave an answer that was not expected ({r.status}).')
                    if total > LARGEST:
                        raise Problem('That file is far larger than any mod package.')
                    self._space(total - at if total else 0)
                    self.job.update(size=total, tag=str(r.headers.get('ETag') or r.headers.get('Last-Modified') or ''))
                    if self.job['tag'].startswith('W/'):
                        self.job['tag'] = ''
                    self._save()
                    self._set(status='downloading', done=at, total=total)
                    with open(part, 'r+b' if at else 'wb') as f:
                        f.truncate(at)
                        f.seek(at)
                        while not total or at < total:
                            self._check_stop()
                            data = r.read1(min(READ, total - at) if total else READ)
                            if not data:
                                break
                            f.write(data)
                            at += len(data)
                            if at > LARGEST:
                                raise Problem('That file is far larger than any mod package.')
                            if not total and at % (64 * 1024 * 1024) < len(data):
                                self._space(0)
                            self._set(throttle=True, done=at)
                if total and at < total:
                    raise ConnectionError('the connection closed early')
                break
            except urllib.error.HTTPError as err:
                if err.code == 416 and at:
                    os.remove(part)
                    self.job.update(size=0, tag='')
                    continue
                failures += 1
                self._broken(err, failures)
            except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as err:
                failures = 1 if at > before else failures + 1
                self._broken(err, failures)
        if not self.job['sha256']:
            return 'not verified'
        self._set(status='checking', done=os.path.getsize(part))
        h = hashlib.sha256()
        with open(part, 'rb') as f:
            while data := f.read(4 * 1024 * 1024):
                self._check_stop()
                h.update(data)
        if h.hexdigest() != self.job['sha256']:
            os.remove(part)
            os.remove(self._job_file)
            self.job = None
            raise Problem('The file does not match the SHA-256 you gave, so it was deleted.')
        return 'sha256'

    def _known_package(self, known):
        """Fetches the pieces that are missing or wrong, each checked before it is written."""
        final, part = self._paths()
        size, piece, hashes = known['size'], known['piece'], known['pieces']
        self.job['size'] = size
        span = lambda i: (i * piece, min(size, (i + 1) * piece))  # noqa: E731
        here = part if os.path.exists(part) or not os.path.exists(final) else final
        good = set()
        if os.path.exists(here):
            with open(here, 'rb') as f:
                length = os.path.getsize(here)
                for i, want in enumerate(hashes):
                    a, b = span(i)
                    if b > length:
                        break
                    self._check_stop()
                    f.seek(a)
                    if hashlib.sha256(f.read(b - a)).hexdigest() == want:
                        good.add(i)
                    self._set(throttle=True, done=sum(span(j)[1] - span(j)[0] for j in good))
        have = lambda: sum(span(i)[1] - span(i)[0] for i in good)  # noqa: E731
        if here == final:
            if len(good) == len(hashes):
                return 'pieces'
            os.replace(final, part)
        if len(good) < len(hashes):
            self._space(size - (os.path.getsize(part) if os.path.exists(part) else 0))
        damaged = [0] * len(hashes)
        failures = 0
        with open(part, 'r+b' if os.path.exists(part) else 'w+b') as f:
            while len(good) < len(hashes):
                self._check_stop()
                first = next(i for i in range(len(hashes)) if i not in good)
                last = first
                while last + 1 < len(hashes) and last + 1 not in good:
                    last += 1
                got = len(good)
                try:
                    with self._open(span(first)[0], span(last)[1]) as r:
                        if r.status == 206:
                            start, whole = self._range_of(r)
                            if start != span(first)[0] or whole != size:
                                raise Problem('The file on the server is not the package Overtime knows.')
                            todo = range(first, last + 1)
                        elif r.status == 200:           # no parts: all of it again, only bad pieces are written
                            if self._length(r) not in (0, size):
                                raise Problem('The file on the server is not the package Overtime knows.')
                            self._set(resumable=False)
                            todo = range(len(hashes))
                        else:
                            raise Problem(f'The server gave an answer that was not expected ({r.status}).')
                        self._set(status='downloading', done=have())
                        for i in todo:
                            a, b = span(i)
                            data = bytearray()
                            while len(data) < b - a:
                                self._check_stop()
                                more = r.read1(min(READ, b - a - len(data)))
                                if not more:
                                    raise ConnectionError('the connection closed early')
                                data += more
                                if i not in good:
                                    self._set(throttle=True, done=have() + len(data))
                            if i in good:
                                continue
                            if hashlib.sha256(data).hexdigest() != hashes[i]:
                                damaged[i] += 1
                                if damaged[i] >= PIECE_TRIES:
                                    raise Problem('The package arrives damaged from this server. Try again later.')
                                continue
                            f.seek(a)
                            f.write(data)
                            f.flush()
                            good.add(i)
                            if len(good) == len(hashes):
                                break
                    failures = 0
                except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as err:
                    failures = 1 if len(good) > got else failures + 1
                    self._broken(err, failures)
            f.truncate(size)
            f.flush()
            os.fsync(f.fileno())
        return 'pieces'
