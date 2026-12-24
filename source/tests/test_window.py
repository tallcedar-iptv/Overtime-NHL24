"""The window (overtime_roster/window): what is decided, without showing one."""
import pytest

from overtime_roster.window import main as app_main, webview2

SLASH = chr(92)


# --- WebView2 ---------------------------------------------------------------------------------------------------------
def test_why_no_window_is_said_in_words_by_pywebviews_own_rule(monkeypatch):
    """The same places and floors as pywebview's own check (its four WebView2 channels, per user or per
    machine, 86 or newer by its first number, .NET 4.6.2): if the two disagreed it would draw the page with Internet
    Explorer."""
    monkeypatch.delenv('OT24_NO_WEBVIEW2', raising=False)
    reg = {}

    def run(machine='AMD64'):
        return webview2.why_not(read=lambda root, key, value: reg.get((root, key, value)), machine=lambda: machine)
    net = ('HKEY_LOCAL_MACHINE', webview2.NET_KEY, 'Release')
    assert '.NET Framework 4.6.2' in run()
    reg[net] = 528372
    assert run().startswith('Microsoft Edge WebView2 Runtime is not installed') and webview2.DOWNLOAD in run()
    clients = SLASH.join(['SOFTWARE', 'WOW6432Node', 'Microsoft', 'EdgeUpdate', 'Clients', ''])
    runtime = ('HKEY_LOCAL_MACHINE', clients + '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv')
    reg[runtime] = '0.0.0.0'
    assert 'not installed' in run()
    reg[runtime] = '80.0.361.111'
    assert 'too old' in run() and '80.0.361.111' in run()
    reg[runtime] = '86.0.100.0'
    assert run() is None                        # pywebview's floor reads 86.0.622.0, but it compares the first number only
    reg[runtime] = '85.0.564.70'
    assert 'too old' in run()
    reg[runtime] = '131.0.2903.70'
    assert run() is None
    user_runtime = ('HKEY_CURRENT_USER', clients.replace(SLASH + 'WOW6432Node', '') +
                    '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv')
    reg[user_runtime] = ''
    assert 'cannot be read' in run()            # pywebview's int('') ends its look before the machine's good one
    del reg[user_runtime]
    assert 'not installed' in run('x86')        # a 32-bit Windows has no WOW6432Node
    del reg[runtime]
    beta = ('HKEY_CURRENT_USER', clients.replace(SLASH + 'WOW6432Node', '') + '{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',
            'pv')
    reg[beta] = '132.0.2957.11'
    assert run() is None                        # the Beta channel, for this user only
    reg[net] = 394801
    assert '.NET Framework 4.6.2' in run()
    monkeypatch.setenv('OT24_NO_WEBVIEW2', '1')
    assert run() == 'OT24_NO_WEBVIEW2=1 is set' and not webview2.available()


# --- closing ---------------------------------------------------------------------------------------------------------
class Shell:
    def __init__(self):
        self.asked = []

    def ask(self, title, lines, buttons, answers=None, tone=''):
        self.asked.append((title, answers))

    def ask_unsaved(self, what, go):
        self.asked.append((what, {'go': go}))


class Ctl:
    def __init__(self, busy=None, unsaved=0):
        self.busy, self.shell = busy, Shell()
        self.parts = {'save': type('Save', (), {'unsaved': staticmethod(lambda: unsaved)})}


@pytest.mark.parametrize('ctl, asked', [(Ctl(), None), (Ctl(unsaved=2), 'close the program'),
                                        (Ctl(busy='Saving...', unsaved=2), 'Still working')])
def test_the_window_closes_at_once_only_when_nothing_is_lost(ctl, asked):
    import threading
    gone = threading.Event()
    closing = app_main.closing_guard(ctl, gone.set)
    assert closing() is (asked is None)
    assert [t for t, _ in ctl.shell.asked] == ([asked] if asked else [])
    if asked:
        next(iter(ctl.shell.asked[0][1].values()))()        # the player says go on
        assert gone.wait(2) and closing() is True


def test_the_window_fits_the_screen():
    assert app_main.fit((0, 0, 1366, 728)) == (1229, 728, 68, 0) or app_main.fit((0, 0, 1366, 728))[0] == 1229
    w, h, x, y = app_main.fit((0, 0, 3840, 2100))
    assert (w, h) == app_main.LARGEST and x > 0 and y > 0


def test_every_file_the_page_needs_is_there():
    assert app_main.missing_files() == []


def test_selftest_window_fails_in_words_without_a_toolkit(monkeypatch, capsys):
    monkeypatch.setattr(app_main, 'have_pywebview', lambda: False)
    monkeypatch.setattr(app_main, 'HEADLESS', False)
    assert app_main.selftest_window() == 1
    out = capsys.readouterr().out
    assert 'the window toolkit is not there' in out and out.strip().endswith('FAIL')


# --- bundled Scorebug preview server routes ----------------------------------------------------------------------------
def test_preview_response_types_assets_logos_and_path_safety():
    import os
    from overtime_roster.window import server

    code, body, ctype, cache = server.preview_response('preview.html')
    assert code == 200 and ctype == 'text/html' and b'RufflePlayer' in body
    assert server.preview_response('espn.swf')[0] == 200
    code, body, ctype, cache = server.preview_response('espn.swf')
    assert ctype == 'application/x-shockwave-flash' and len(body) > 100000 and cache.startswith('public')
    code, body, ctype, cache = server.preview_response('prime.swf')
    assert code == 200 and len(body) > 100000 and ctype == 'application/x-shockwave-flash'
    code, body, ctype, cache = server.preview_response('ruffle/ruffle.js')
    assert code == 200 and ctype == 'text/javascript' and b'Ruffle' in body
    code, body, ctype, cache = server.preview_response('ruffle/ruffle.js')
    assert 'wasm' not in ctype and cache == 'public, max-age=3600'
    code, body, ctype, cache = server.preview_response('ruffle/72a20ef1c0b8ceb37720.wasm')
    assert code == 200 and ctype == 'application/wasm' and cache == 'public, max-age=31536000, immutable'
    assert server.preview_response('ruffle/72a20ef1c0b8ceb37720.wasm')[1] is body   # served from memory
    core = [n for n in os.listdir(os.path.join(server.PREVIEW_DIR, 'ruffle')) if n.startswith('core.ruffle.')][0]
    assert server.preview_response('ruffle/' + core)[3] == 'public, max-age=31536000, immutable'
    assert server.preview_response('preview.html')[3] == 'no-store'
    assert server.TYPES['.wasm'] == 'application/wasm'
    wasm = os.path.join(server.PREVIEW_DIR, 'ruffle', '72a20ef1c0b8ceb37720.wasm')
    assert os.path.isfile(wasm) and os.path.getsize(wasm) > 1000000
    for bad in ('../main.py', '..\\main.py', 'ruffle/../../web/index.html', '', 'logos/../preview.html',
                'logos/t22.png/extra', 'logos/t999.png', 'logos/tabc.png', 'missing.html'):
        code, body, ctype, cache = server.preview_response(bad)
        assert code == 404 and cache == 'no-store', bad
    code, body, ctype, cache = server.preview_response('logos/t22.png')
    assert code == 200 and ctype == 'image/png' and body[:8] == b'\x89PNG\r\n\x1a\n'
    assert cache == 'no-cache'
    code, body, ctype, cache = server.preview_response('logos/t33.png')
    assert code == 200 and ctype == 'image/png' and body[:8] == b'\x89PNG\r\n\x1a\n'


def test_preview_logo_etag_304():
    import http.client
    from overtime_roster.window import server

    class DummyApi:
        EXPOSED = frozenset()

    preview = server.PreviewServer()
    preview.serve_background()
    app = server.AppServer(DummyApi(), None)
    app.serve_background()
    try:
        for srv in (preview, app):
            port = srv.server_address[1]
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            try:
                head = {'Host': f'127.0.0.1:{port}'}
                conn.request('GET', '/scorebug-preview/logos/t22.png', headers=head)
                reply = conn.getresponse()
                body = reply.read()
                tag = reply.getheader('ETag')
                assert reply.status == 200 and tag and body[:8] == b'\x89PNG\r\n\x1a\n'
                assert reply.getheader('Cache-Control') == 'no-cache'
                conn.request('GET', '/scorebug-preview/logos/t22.png', headers=dict(head, **{'If-None-Match': tag}))
                reply = conn.getresponse()
                assert reply.status == 304 and reply.read() == b''
                conn.request('GET', '/scorebug-preview/logos/t22.png', headers=dict(head, **{'If-None-Match': '"x"'}))
                reply = conn.getresponse()
                assert reply.status == 200 and reply.read() == body
            finally:
                conn.close()
    finally:
        preview.shutdown()
        app.shutdown()


def test_preview_server_and_app_server_serve_the_preview_route():
    import http.client
    from overtime_roster.window import server

    class DummyApi:
        EXPOSED = frozenset()

    preview = server.PreviewServer()
    preview.serve_background()
    app = server.AppServer(DummyApi(), None)
    app.serve_background()
    try:
        for srv, prefix in ((preview, ''), (app, '')):
            port = srv.server_address[1]
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            try:
                conn.request('GET', '/scorebug-preview/preview.html?view=band', headers={'Host': f'127.0.0.1:{port}'})
                reply = conn.getresponse()
                body = reply.read()
                assert reply.status == 200 and reply.getheader('Content-Type') == 'text/html'
                assert b'RufflePlayer' in body
                conn.request('GET', '/scorebug-preview/logos/t22.png', headers={'Host': f'127.0.0.1:{port}'})
                reply = conn.getresponse()
                body = reply.read()
                assert reply.status == 200 and reply.getheader('Content-Type') == 'image/png'
                assert body[:8] == b'\x89PNG\r\n\x1a\n'
                conn.request('GET', '/scorebug-preview/../main.py', headers={'Host': f'127.0.0.1:{port}'})
                reply = conn.getresponse()
                reply.read()
                assert reply.status == 404
                conn.request('GET', '/scorebug-preview/preview.html', headers={'Host': 'example.com'})
                reply = conn.getresponse()
                reply.read()
                assert reply.status == 403
            finally:
                conn.close()
        port = preview.server_address[1]
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        try:
            conn.request('GET', '/api/events', headers={'Host': f'127.0.0.1:{port}'})
            reply = conn.getresponse()
            reply.read()
            assert reply.status == 404
        finally:
            conn.close()
    finally:
        preview.shutdown()
        preview.server_close()
        app.shutdown()
        app.server_close()


def test_closing_the_window_flushes_the_settings():
    import threading
    ctl = Ctl()
    flushed = []
    ctl.flush_prefs = lambda: flushed.append(1)
    gone = threading.Event()
    closing = app_main.closing_guard(ctl, gone.set)
    assert closing() is True and flushed == [1]


# --- the exit flush (browser mode closes with os._exit, which runs no atexit handlers) ---------------------------------
class _Ctl:
    def __init__(self):
        self.calls = 0
        self.close_app = None

    def shutdown(self):
        self.calls += 1


class _Api:
    def __init__(self, ctl):
        self._c = ctl


class _FakeServer:
    url = 'http://127.0.0.1:1/'

    def __init__(self, *a, **k):
        pass

    def serve_forever(self):
        raise KeyboardInterrupt

    def server_close(self):
        pass


def _browser(monkeypatch, ctl, quit):
    from overtime_roster.window import server as server_mod
    monkeypatch.setattr(server_mod, 'AppServer', _FakeServer)
    monkeypatch.setattr(app_main.startup, 'close_splash', lambda: None)
    monkeypatch.setattr(app_main, 'HEADLESS', False)

    class Host:
        meta = {}
    return app_main.run_browser(Host(), _Api(ctl), open_browser=False, quit=quit)


def test_browser_mode_flushes_settings_when_the_console_stops_it(monkeypatch):
    ctl = _Ctl()
    assert _browser(monkeypatch, ctl, app_main.Quit()) == 0       # Ctrl+C
    assert ctl.calls == 1


def test_browser_mode_close_path_flushes_before_os_exit(monkeypatch):
    ctl, order = _Ctl(), []
    quit = app_main.Quit()
    _browser(monkeypatch, ctl, quit)
    ctl.calls = 0
    monkeypatch.setattr(app_main.os, '_exit', lambda code: order.append(('exit', ctl.calls)))
    quit()                                                          # the app's own close, and the update path
    assert order == [('exit', 1)]                                   # shutdown ran first
    assert ctl.close_app is quit


def test_controller_shutdown_flushes_every_part_then_the_settings_even_if_one_fails():
    from overtime_roster.app.controller import Controller
    seen = []

    class Part:
        def __init__(self, fail):
            self.fail = fail

        def shutdown(self):
            seen.append('part')
            if self.fail:
                raise RuntimeError('boom')
    ctl = Controller.__new__(Controller)
    ctl.parts = {'a': Part(True), 'b': Part(False), 'c': object()}
    ctl.flush_prefs = lambda: seen.append('prefs')
    ctl.shutdown()
    assert seen == ['part', 'part', 'prefs']


# --- the preview byte cache ---------------------------------------------------------------------------------------
def test_preview_byte_cache_rereads_a_changed_file_and_stays_under_its_byte_limit(tmp_path, monkeypatch):
    from overtime_roster.window import server
    monkeypatch.setattr(server, '_BYTES', {})
    monkeypatch.setattr(server, '_BYTES_LIMIT', 100)
    one = tmp_path / 'a.swf'
    one.write_bytes(b'x' * 40)
    assert server._asset_bytes(str(one)) == b'x' * 40
    assert server._asset_bytes(str(one)) is server._asset_bytes(str(one))      # served from memory
    one.write_bytes(b'y' * 41)                                                  # another size: another key
    assert server._asset_bytes(str(one)) == b'y' * 41
    two = tmp_path / 'b.swf'
    two.write_bytes(b'z' * 60)
    server._asset_bytes(str(two))
    assert sum(len(b) for b in server._BYTES.values()) <= 100
    big = tmp_path / 'big.wasm'
    big.write_bytes(b'w' * 101)
    assert server._asset_bytes(str(big)) == b'w' * 101
    assert all(key[0] != str(big) for key in server._BYTES)                    # too large to keep
    for i in range(20):
        (tmp_path / f'{i}.png').write_bytes(b'p')
        server._asset_bytes(str(tmp_path / f'{i}.png'))
    assert len(server._BYTES) <= server._BYTES_MAX


def test_preview_cache_immutable_for_two_hashed_ruffle_files_and_not_for_three_others():
    from overtime_roster.window import server
    assert 'immutable' in server.preview_cache('ruffle/0123456789abcdef0123.wasm', '.wasm')
    assert 'immutable' in server.preview_cache('ruffle/core.ruffle.0123456789abcdef0123.js', '.js')
    for rel, ext in (('ruffle/ruffle.js', '.js'), ('espn.swf', '.swf'), ('preview.html', '.html')):
        assert 'immutable' not in server.preview_cache(rel, ext)
