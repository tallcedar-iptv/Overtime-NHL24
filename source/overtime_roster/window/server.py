"""Browser mode: a local web server on 127.0.0.1 that serves `web/` and the app's API.

  GET  /                      the page (web/index.html), static files under web/
  POST /api/<method>          JSON {"args": [...]} -> the Api method's JSON reply
  GET  /api/events?token=...  server-sent events: the pushes the window would get

Every API call needs the session token (header X-Overtime-Token, or ?token= for the event stream) that is put in
the URL opened in the browser, and the Host header must be the loopback address: other web pages in the same
browser cannot drive the app.
"""
import hashlib
import json
import mimetypes
import os
import queue
import re
import secrets
import select
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(PACKAGE, 'web')
ASSETS = os.path.join(PACKAGE, 'assets')
PREVIEW_DIR = os.path.join(ASSETS, 'scorebug', 'preview')
TYPES = {'.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.html': 'text/html',
         '.woff2': 'font/woff2', '.png': 'image/png', '.svg': 'image/svg+xml', '.json': 'application/json',
         '.txt': 'text/plain', '.wasm': 'application/wasm', '.swf': 'application/x-shockwave-flash',
         '.md': 'text/plain'}
LOOPBACK_ORIGIN = re.compile(r'http://(127\.0\.0\.1|localhost)(:\d{1,5})?')
QUEUE = 64      # connections waiting to be taken: the page asks for its files at once (Python's 5 left it blank)
PREVIEW_PREFIX = '/scorebug-preview/'
LOGO_NAME = re.compile(r'^t(\d{1,4})\.png$')
THUMB_NAME = re.compile(r'([0-9a-f]{16}(?:-l)?)\.png')
MODEL_NAME = re.compile(r'([0-9a-f]{16})\.bin')
STUDIO_NAME = re.compile(r'([0-9a-f]{16})-(512|1024|2048)\.bin(?:/(content/[A-Za-z0-9_/-]{1,380}_color))?')


def _loopback_host(handler):
    host = (handler.headers.get('Host') or '').rsplit(':', 1)[0]
    return host in ('127.0.0.1', 'localhost')


def _safe_asset(base, rel):
    """Path inside base for a safe relative URL path, or '' when it is absent or attempts to leave base."""
    rel = str(rel or '').replace('\\', '/')
    if not rel or rel.startswith('/'):
        return ''
    parts = rel.split('/')
    if any((not part or part in ('.', '..') or ':' in part) for part in parts):
        return ''
    base_abs = os.path.normpath(os.path.abspath(base))
    full = os.path.normpath(os.path.abspath(os.path.join(base_abs, *parts)))
    if not full.startswith(base_abs + os.sep) or not os.path.isfile(full):
        return ''
    return full


def logo_bytes(name):
    """Cached game team logo PNG or the clean fallback badge; None when the name or id is not a team logo."""
    match = LOGO_NAME.match(str(name or ''))
    if not match:
        return None
    from ..app import suite_scorebug
    return suite_scorebug.logo_png(int(match.group(1)))


_BYTES = {}          # (path, mtime_ns, size) -> bytes of one preview asset; at most _BYTES_MAX entries
_BYTES_MAX = 8
_BYTES_LIMIT = 24 * 1024 * 1024     # ... and at most this many bytes together (the oldest go first)
_BYTES_LOCK = threading.Lock()
_STUDIO_LOCK = threading.Lock()


def _asset_bytes(path):
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    with _BYTES_LOCK:
        body = _BYTES.get(key)
    if body is not None:
        return body
    with open(path, 'rb') as f:
        body = f.read()
    if len(body) > _BYTES_LIMIT:
        return body
    with _BYTES_LOCK:
        while _BYTES and (len(_BYTES) >= _BYTES_MAX or sum(map(len, _BYTES.values())) + len(body) > _BYTES_LIMIT):
            _BYTES.pop(next(iter(_BYTES)), None)
        _BYTES[key] = body
    return body


_IMAGES = {}         # token -> png bytes of one Suite preview picture (same count and byte limits as _BYTES)
IMAGE_NAME = re.compile(r'^([0-9a-f]{16})\.png$')


def keep_image(png):
    """Hold one PNG for the page's <img> and return its path under the preview base ('images/<token>.png').
    The token is the PNG's own hash, so the same picture keeps the same URL and asking again only refreshes it."""
    png = bytes(png)
    token = hashlib.sha256(png).hexdigest()[:16]
    with _BYTES_LOCK:
        _IMAGES.pop(token, None)
        if len(png) <= _BYTES_LIMIT:
            while _IMAGES and (len(_IMAGES) >= _BYTES_MAX or sum(map(len, _IMAGES.values())) + len(png) > _BYTES_LIMIT):
                _IMAGES.pop(next(iter(_IMAGES)), None)
            _IMAGES[token] = png
    return f'images/{token}.png'


def preview_cache(rel, ext):
    """Cache-Control for one preview file: hashed Ruffle files never change; the movies and ruffle.js are versioned
    by the page (?v=); everything else (preview.html) is fetched fresh."""
    if ext == '.wasm' or rel.startswith('ruffle/core.ruffle.'):
        return 'public, max-age=31536000, immutable'
    if ext in ('.js', '.swf', '.png'):
        return 'public, max-age=3600'
    return 'no-store'


def preview_etag(body):
    return '"' + hashlib.sha1(body).hexdigest()[:16] + '"'


def thumb_response(leaf, gone=None):
    """tex-thumb/<key>.png: one small texture picture for the Textures grid; 404 with no body when there is none, 503
    when too many are waiting. `no-cache`: the key is the slot's name, so the browser asks again (and gets a 304) after
    the game files change."""
    match = THUMB_NAME.fullmatch(leaf)
    body = None
    if match:
        from ..app import suite_texthumb
        try:
            body = suite_texthumb.get(match.group(1), gone)
        except suite_texthumb.Busy:
            return 503, b'', 'text/plain', 'no-store'
    if body is None:
        return 404, b'', 'text/plain', 'no-store'
    return 200, body, 'image/png', 'no-cache'


def model_response(leaf, gone=None):
    """jersey-3d/<key>.bin: one jersey for the page's 3D view (suite_jersey3d.pack). 404 with a sentence for the player when
    there is none, 503 when others wait already. Never stored: it is read again in a moment."""
    from ..app import suite_jersey3d
    from ..app.suite_common import SuiteError
    match = MODEL_NAME.fullmatch(leaf)
    try:
        body = suite_jersey3d.get(match.group(1) if match else '', gone)
    except suite_jersey3d.Busy:
        return 503, b'', 'text/plain', 'no-store'
    except SuiteError as exc:
        return 404, str(exc).encode(), 'text/plain; charset=utf-8', 'no-store'
    return 200, body, 'application/octet-stream', 'no-store'


def studio_response(leaf):
    """jersey-studio/<key>-<side>.bin: what the Studio paints a listed jersey from (jersey_studio.source), and
    jersey-studio/pic/<design>/<file>: a picture of a design. 404 with a sentence for the player."""
    from ..app import jersey_studio, suite_jersey3d
    from ..app.suite_common import SuiteError
    match = STUDIO_NAME.fullmatch(leaf)
    try:
        if leaf.startswith('pic/'):
            name, _, file = unquote(leaf[len('pic/'):]).partition('/')
            return 200, jersey_studio.picture_bytes(name, file), 'image/png', 'no-store'
        found = suite_jersey3d.SERVICE.source_of(match.group(1)) if match else None
        if not found:
            raise SuiteError(suite_jersey3d.MSG_NONE, 'jersey')
        with _STUDIO_LOCK:
            body = jersey_studio.source(found[0], found[1], found[2], int(match.group(2)), **({'shapes': match.group(3)} if match.group(3) else {}))
    except SuiteError as exc:
        return 404, str(exc).encode(), 'text/plain; charset=utf-8', 'no-store'
    except (OSError, KeyError, TypeError, ValueError, IndexError):
        return 404, suite_jersey3d.MSG_READ.encode(), 'text/plain; charset=utf-8', 'no-store'
    return 200, body, 'application/octet-stream', 'no-store'


def draft_response(leaf, gone=None):
    """draft-3d/<draft>/model.bin and draft-3d/<draft>/<jersey|font|pant|sock>.rgba: what the 3D view of the Drafts window
    draws (draft_design.py). Only a draft's name and one of these files; 404 with a sentence for the player."""
    from ..app import draft_design, drafts_ctl, suite_jersey3d
    from ..app.suite_common import SuiteError
    name, _, file = unquote(leaf).partition('/')
    piece = file[:-len('.rgba')] if file.endswith('.rgba') else ''
    if not drafts_ctl.NAME.fullmatch(name) or not (file == 'model.bin' or piece in draft_design.PIECES):
        return 404, b'not found', 'text/plain', 'no-store'
    try:
        body = draft_design.model(name, gone) if file == 'model.bin' else draft_design.sheet(name, piece)
    except suite_jersey3d.Busy:
        return 503, b'', 'text/plain', 'no-store'
    except SuiteError as exc:
        return 404, str(exc).encode(), 'text/plain; charset=utf-8', 'no-store'
    except (OSError, MemoryError, KeyError, TypeError, ValueError, IndexError):
        return 404, suite_jersey3d.MSG_READ.encode(), 'text/plain; charset=utf-8', 'no-store'
    return 200, body, 'application/octet-stream', 'no-store'


def loopback_origin(handler):
    """The header that lets the app's own page read an answer with fetch: in the window the page comes from another port."""
    origin = handler.headers.get('Origin') or ''
    return (('Access-Control-Allow-Origin', origin), ('Vary', 'Origin')) if LOOPBACK_ORIGIN.fullmatch(origin) else ()


def client_gone(handler):
    """True when the browser has closed the request's connection (nobody is waiting for the answer)."""
    try:
        sock = handler.connection
        return bool(select.select([sock], [], [], 0)[0]) and not sock.recv(1, socket.MSG_PEEK)
    except (OSError, ValueError):
        return True


def preview_response(rel, gone=None):
    """(code, body, content_type, cache_control) for one /scorebug-preview/<rel> request."""
    rel = str(rel or '')
    if rel.startswith('tex-thumb/'):
        return thumb_response(rel[len('tex-thumb/'):], gone)
    if rel.startswith('edits/'):
        from ..app import suite_keep
        found = suite_keep.picture(rel[len('edits/'):])
        return (200, *found, 'private, max-age=86400') if found else (404, b'', 'text/plain', 'no-store')
    if rel.startswith('jersey-3d/'):
        return model_response(rel[len('jersey-3d/'):], gone)
    if rel.startswith('jersey-studio/'):
        return studio_response(rel[len('jersey-studio/'):])
    if rel.startswith('draft-3d/'):
        return draft_response(rel[len('draft-3d/'):], gone)
    if rel.startswith('logos/'):
        leaf = rel[len('logos/'):]
        if '/' in leaf or '\\' in leaf:
            return 404, b'not found', 'text/plain', 'no-store'
        body = logo_bytes(leaf)
        if body is None:
            return 404, b'not found', 'text/plain', 'no-store'
        return 200, body, 'image/png', 'no-cache'
    if rel.startswith('images/'):
        match = IMAGE_NAME.match(rel[len('images/'):])
        with _BYTES_LOCK:
            body = _IMAGES.get(match.group(1)) if match else None
        if body is None:
            return 404, b'not found', 'text/plain', 'no-store'
        return 200, body, 'image/png', 'no-cache'
    path = _safe_asset(PREVIEW_DIR, rel)
    if not path:
        return 404, b'not found', 'text/plain', 'no-store'
    try:
        body = _asset_bytes(path)
    except OSError:
        return 404, b'not found', 'text/plain', 'no-store'
    ext = os.path.splitext(path)[1].lower()
    ctype = TYPES.get(ext) or mimetypes.guess_type(path)[0] or 'application/octet-stream'
    return 200, body, ctype, preview_cache(rel, ext)


def preview_reply(rel, if_none_match='', gone=None):
    """(code, body, content_type, cache_control, extra_headers) for the preview route: preview_response plus an ETag
    on logos and pictures and a 304 when the browser already has them. Both servers (window and browser mode) use
    this."""
    code, body, ctype, cache = preview_response(rel, gone)
    if code == 200 and str(rel or '').startswith(('logos/', 'images/', 'tex-thumb/')):
        tag = preview_etag(body)
        if (if_none_match or '').strip() == tag:
            return 304, b'', ctype, cache, (('ETag', tag),)
        return code, body, ctype, cache, (('ETag', tag),)
    return code, body, ctype, cache, ()


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = QUEUE

    def __init__(self, api, host, port=0):
        self.api, self.host = api, host
        self.token = secrets.token_urlsafe(18)
        super().__init__(('127.0.0.1', port), Handler)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server_address[1]}/?token={self.token}'

    def serve_background(self):
        t = threading.Thread(target=self.serve_forever, daemon=True, name='http')
        t.start()
        return t


class Handler(BaseHTTPRequestHandler):
    server_version = 'OvertimeNHL24'

    def log_message(self, fmt, *args):  # quiet
        pass

    def _loopback(self):
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0]
        return host in ('127.0.0.1', 'localhost')

    def _send(self, code, body=b'', ctype='application/json', extra=(), cache='no-store'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache)
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        if not self._loopback():
            return self._send(403, b'{"error":"host"}')
        url = urlparse(self.path)
        if url.path.startswith(PREVIEW_PREFIX):
            code, body, ctype, cache, extra = preview_reply(url.path[len(PREVIEW_PREFIX):],
                                                            self.headers.get('If-None-Match') or '',
                                                            lambda: client_gone(self))
            try:
                return self._send(code, body, ctype, extra=extra, cache=cache)
            except ConnectionError:         # the picture was no longer wanted
                return None
        if url.path == '/api/events':
            token = parse_qs(url.query).get('token', [''])[0]
            if not secrets.compare_digest(token, self.server.token):
                return self._send(403, b'{"error":"token"}')
            return self._events()
        rel = url.path.lstrip('/') or 'index.html'
        path = os.path.normpath(os.path.join(WEB, rel))
        if not path.startswith(WEB + os.sep) or not os.path.isfile(path):
            return self._send(404, b'not found', 'text/plain')
        with open(path, 'rb') as f:
            body = f.read()
        ext = os.path.splitext(path)[1].lower()
        self._send(200, body, TYPES.get(ext) or mimetypes.guess_type(path)[0] or 'application/octet-stream')

    def do_POST(self):
        if not self._loopback():
            return self._send(403, b'{"error":"host"}')
        if not secrets.compare_digest(self.headers.get('X-Overtime-Token', ''), self.server.token):
            return self._send(403, b'{"error":"token"}')
        url = urlparse(self.path)
        if not url.path.startswith('/api/'):
            return self._send(404, b'{"error":"not found"}')
        name = url.path[len('/api/'):]
        try:
            n = int(self.headers.get('Content-Length') or 0)
            payload = json.loads(self.rfile.read(n) or b'{}') if n else {}
            args = payload.get('args', []) if isinstance(payload, dict) else []
        except ValueError:
            return self._send(400, b'{"error":"bad json"}')
        method = getattr(self.server.api, name, None) if name in self.server.api.EXPOSED else None
        if method is None:
            return self._send(404, json.dumps({'error': f'no method {name}'}).encode())
        reply = method(*args)
        self._send(200, json.dumps(reply).encode())

    def _events(self):
        q = queue.Queue()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.server.host.add_transport(q.put)
        try:
            self.wfile.write(b': hello\n\n')
            self.wfile.flush()
            while True:
                try:
                    text = q.get(timeout=15)
                    self.wfile.write(b'data: ' + text.encode() + b'\n\n')
                except queue.Empty:
                    self.wfile.write(b': ping\n\n')
                self.wfile.flush()
        except (ConnectionError, OSError):
            pass
        finally:
            self.server.host.remove_transport(q.put)


class PreviewHandler(BaseHTTPRequestHandler):
    """Serves bundled preview assets and team logo badges for the window's iframe (window mode)."""

    server_version = 'OvertimeNHL24'

    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, code, body=b'', ctype='text/plain', cache='no-store', extra=()):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache)
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        if not _loopback_host(self):
            return self._send(403, b'forbidden')
        url = urlparse(self.path)
        if not url.path.startswith(PREVIEW_PREFIX):
            return self._send(404, b'not found')
        code, body, ctype, cache, extra = preview_reply(url.path[len(PREVIEW_PREFIX):],
                                                        self.headers.get('If-None-Match') or '',
                                                        lambda: client_gone(self))
        try:
            self._send(code, body, ctype, cache, (*extra, *loopback_origin(self)))
        except ConnectionError:             # the picture was no longer wanted
            pass

    def do_POST(self):
        self._send(405, b'not allowed')


class PreviewServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = QUEUE

    def __init__(self, host='127.0.0.1', port=0):
        super().__init__((host, port), PreviewHandler)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server_address[1]}{PREVIEW_PREFIX}'

    def serve_background(self):
        t = threading.Thread(target=self.serve_forever, daemon=True, name='preview-http')
        t.start()
        return t


def start_preview_server():
    server = PreviewServer()
    server.serve_background()
    return server
