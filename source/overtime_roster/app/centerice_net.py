"""User-triggered Center Ice picture fetch from TheFaceoff.net (personal use only).

This is the only module in the app that fetches a Center Ice picture. Nothing here runs at import, at app start, when a
tab is shown, or in tests: a fetch happens only when the player clicks Fetch. Requests go through net.py, one at a time,
with a 10-second gap between requests; only thefaceoff.net pages and static.wixstatic.com/wixstatic.com images are
allowed (redirects are checked hop by hop). Downloaded pictures are cached in the app folder under faceoff\\ with a
.source.txt credit next to each one.

Hosts and credit are kept here (not in suite_*.py) so the Suite static checks that ban online names stay meaningful for
every other Suite module.
"""
import html as html_mod
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import net, paths, suite_common
from .suite_common import Cancelled, SuiteError

CREDIT = 'Center ice art from TheFaceoff.net (thefaceoff.net), personal use only.'
FETCH_LABEL = 'Fetch from TheFaceoff.net'
LINK_PLACEHOLDER = "Paste the arena's TheFaceoff.net link"
PAGE_HOSTS = ('thefaceoff.net',)
IMAGE_HOSTS = ('static.wixstatic.com', 'wixstatic.com')
ALLOWED_HOSTS = PAGE_HOSTS + IMAGE_HOSTS
RATE_LIMIT_SECONDS = 10.0
TIMEOUT = 60
PAGE_MAX_BYTES = 8 * 1024 * 1024
IMAGE_MAX_BYTES = 64 * 1024 * 1024

MSG_EMPTY_LINK = "Paste the arena's TheFaceoff.net link into the Link box first."
MSG_BAD_HOST = 'Only TheFaceoff.net links (or their image links) are fetched.'
MSG_NO_PICTURE = 'No picture found on that page.'
MSG_OFFLINE = 'Could not reach that link. Check the internet connection, then try again.'
MSG_TOO_LARGE = 'That picture is too large to fetch.'
MSG_CACHE_DIR = 'The Faceoff cache folder could not be made: {path}.'

_LOCK = threading.RLock()
def _now():
    return time.monotonic()


def _sleep(seconds):
    time.sleep(seconds)


_last_request = None

_PAGE_IMAGE_RE = re.compile(
    r'(?:https?:)?//(?:[A-Za-z0-9-]+\.)*wixstatic\.com/[^"\'\s)<]+', re.I)
_ATTR_RE = re.compile(r'([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', re.S)
_META_RE = re.compile(r'<meta\b[^>]*>', re.I)


def is_allowed_host(host, *, image=False):
    """Strict dot-boundary host allowlist. image=True allows the Wix static hosts too."""
    text = str(host or '').strip().rstrip('.').lower()
    if not text or '@' in text or ':' in text:
        return False
    allowed = IMAGE_HOSTS if image else PAGE_HOSTS
    for base in allowed:
        if text == base or text.endswith('.' + base):
            return True
    return False


def _split(url):
    try:
        parts = urllib.parse.urlsplit(str(url or '').strip())
    except ValueError:
        return None
    return parts


def validate_url(url, *, image=False, any_allowed=False):
    """Return the URL when its scheme/host are allowed; raise SuiteError otherwise."""
    text = str(url or '').strip()
    if not text:
        raise SuiteError(MSG_EMPTY_LINK, 'fetch_link')
    parts = _split(text)
    if parts is None or parts.scheme.lower() not in ('http', 'https'):
        raise SuiteError(MSG_BAD_HOST, 'fetch_host')
    if parts.username is not None or parts.password is not None or not parts.hostname:
        raise SuiteError(MSG_BAD_HOST, 'fetch_host')
    try:
        port = parts.port
    except ValueError as err:
        raise SuiteError(MSG_BAD_HOST, 'fetch_host') from err
    if port not in (None, 80, 443):
        raise SuiteError(MSG_BAD_HOST, 'fetch_host')
    host = parts.hostname
    if any_allowed:
        ok = is_allowed_host(host, image=False) or is_allowed_host(host, image=True)
    else:
        ok = is_allowed_host(host, image=bool(image))
    if not ok:
        raise SuiteError(MSG_BAD_HOST, 'fetch_host')
    return text


def strip_resize_suffix(url):
    """Drop a Wix /v1/... resize suffix (the original picture is downloaded)."""
    text = str(url or '')
    parts = _split(text)
    if parts is not None and is_allowed_host(parts.hostname or '', image=True):
        idx = text.find('/v1/')
        if idx > 0:
            text = text[:idx]
    return text


def parse_page_image(html, base_url=''):
    """Pick og:image first, else the first static.wixstatic.com image URL on the page."""
    if isinstance(html, (bytes, bytearray)):
        text = bytes(html).decode('utf-8', errors='replace')
    else:
        text = str(html or '')
    text = text.replace('\\/', '/')
    for tag in _META_RE.findall(text):
        attrs = {}
        for m in _ATTR_RE.finditer(tag):
            key = m.group(1).lower()
            value = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
            attrs[key] = html_mod.unescape(value or '')
        prop = (attrs.get('property') or attrs.get('name') or attrs.get('itemprop') or '').strip().lower()
        if prop in ('og:image', 'og:image:url', 'og:image:secure_url') and attrs.get('content'):
            url = urllib.parse.urljoin(base_url or '', attrs['content'].strip())
            parts = _split(url)
            if parts is not None and is_allowed_host(parts.hostname or '', image=True):
                return url
    for match in _PAGE_IMAGE_RE.finditer(text):
        candidate = html_mod.unescape(match.group(0))
        if candidate.startswith('//') and base_url:
            candidate = urllib.parse.urljoin(base_url, candidate)
        elif candidate.startswith('//'):
            candidate = 'https:' + candidate
        parts = _split(candidate)
        if parts is not None and is_allowed_host(parts.hostname or '', image=True):
            return candidate
    raise SuiteError(MSG_NO_PICTURE, 'fetch_image')


class _AllowedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_url(target, any_allowed=True)
        return super().redirect_request(req, fp, code, msg, headers, target)


def _http_get(url, max_bytes, cancelled=None):
    """One HTTP GET with the 10-second spacing and a strict redirect/host check. Tests monkeypatch this or net.urlopen."""
    global _last_request
    validate_url(url, any_allowed=True)
    if cancelled and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
    with _LOCK:
        if _last_request is not None:
            wait = (_last_request + RATE_LIMIT_SECONDS) - _now()
            if wait > 0:
                _sleep(wait)
        if cancelled and cancelled():
            raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
        _last_request = _now()
        request = net.request(url, {'Accept': 'text/html,application/xhtml+xml,image/*,*/*;q=0.8'})
        handlers = [_AllowedRedirect()]
        if url.lower().startswith('https:'):
            handlers.append(urllib.request.HTTPSHandler(context=net.tls_context()))
        opener = urllib.request.build_opener(*handlers)
        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                final = response.geturl() or url
                validate_url(final, any_allowed=True)
                parts, got = [], 0
                while True:
                    if cancelled and cancelled():
                        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
                    block = response.read(min(1 << 16, max_bytes + 1 - got))
                    if not block:
                        break
                    got += len(block)
                    if got > max_bytes:
                        raise SuiteError(MSG_TOO_LARGE, 'fetch_size')
                    parts.append(block)
                data = b''.join(parts)
        except urllib.error.HTTPError as err:
            raise SuiteError(f'That link answered with an error ({err.code}). Try again later.', 'fetch_http') from err
        except SuiteError:
            raise
        except Exception as err:  # noqa: BLE001 (OSError, URLError, timeout, TLS)
            raise SuiteError(MSG_OFFLINE, 'fetch_offline') from err
        if len(data) > max_bytes:
            raise SuiteError(MSG_TOO_LARGE, 'fetch_size')
        return bytes(data)


def _cache_folder(custom=None):
    if custom:
        return str(custom)
    return paths.app_path('faceoff')


def cache_dir(custom=None):
    return _cache_folder(custom)


def _cache_name(url):
    parts = _split(url)
    path = parts.path if parts is not None else url
    name = os.path.basename(urllib.parse.unquote(path))
    name = re.sub(r'[^A-Za-z0-9._-]', '_', name)
    if not name or name in ('.', '..'):
        import hashlib
        name = hashlib.sha1(str(url).encode('utf-8')).hexdigest()[:16] + '.img'
    return name


def write_credit(path, source_link, image_url):
    text = f'{source_link}\n{image_url}\n{CREDIT}\n'
    suite_common.write_atomic(str(path) + '.source.txt', text.encode('utf-8'))


def fetch_link(link, *, cache_dir=None, cancelled=None):
    """Fetch one Center Ice picture (page or image link) into the cache; return its path and credit.

    One request at a time, 10 s apart. A cached picture is reused (only the .source.txt credit is rewritten).
    """
    link = str(link or '').strip()
    if not link:
        raise SuiteError(MSG_EMPTY_LINK, 'fetch_link')
    url = validate_url(link, any_allowed=True)

    def get(u, limit):
        if cancelled is None:
            return _http_get(u, limit)
        try:
            return _http_get(u, limit, cancelled=cancelled)
        except TypeError as err:
            if 'cancelled' not in str(err):
                raise
            return _http_get(u, limit)
    parts = _split(url)
    host = parts.hostname or ''
    with _LOCK:
        if cancelled and cancelled():
            raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
        if is_allowed_host(host, image=False):
            page = get(url, PAGE_MAX_BYTES)
            image_url = parse_page_image(page, url)
            validate_url(image_url, image=True)
        elif is_allowed_host(host, image=True):
            image_url = url
        else:
            raise SuiteError(MSG_BAD_HOST, 'fetch_host')
        image_url = strip_resize_suffix(image_url)
        validate_url(image_url, image=True)
        folder = _cache_folder(cache_dir)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as err:
            raise SuiteError(MSG_CACHE_DIR.format(path=folder), 'fetch_cache') from err
        path = os.path.join(folder, _cache_name(image_url))
        cached = os.path.isfile(path)
        data = None
        if not cached:
            data = get(image_url, IMAGE_MAX_BYTES)
            try:
                suite_common.write_atomic(path, data)
            except OSError as err:
                raise SuiteError(f'The fetched picture could not be saved in the cache: {err}.', 'fetch_cache') from err
            cached = False
        try:
            write_credit(path, link, image_url)
        except OSError:
            pass
        if data is None:
            try:
                with open(path, 'rb') as f:
                    data = f.read()
            except OSError as err:
                raise SuiteError(f'The cached picture could not be read: {err}.', 'fetch_cache') from err
        return {'path': path, 'url': image_url, 'source': link, 'cached': cached, 'credit': CREDIT,
                'data': bytes(data)}


def fetch_bytes(link, *, cache_dir=None):
    """The fetched picture's bytes (same rules as fetch_link)."""
    return fetch_link(link, cache_dir=cache_dir)['data']


def fetch(link, *, cache_dir=None):
    """Alias for fetch_link (one picture, cache + credit)."""
    return fetch_link(link, cache_dir=cache_dir)


def reset_rate_limit():
    """For tests only: forget the last request time."""
    global _last_request
    with _LOCK:
        _last_request = None
