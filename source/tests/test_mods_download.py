"""Add from a link, against a server on this PC: breaks, damaged pieces, no range support, restart, names, space."""
import hashlib
import http.server
import pathlib
import shutil
import threading
import time

import pytest

from overtime_roster.app import mods_download

PIECE = 64 * 1024
DATA = bytes((i * 7 + i // 251) % 256 for i in range(PIECE * 5 + 1234))


class Server:
    def __init__(self):
        self.data = DATA
        self.ranges = True
        self.cut = []           # per request: send only this many bytes, then close
        self.damage = {}        # piece number -> times it arrives wrong
        self.asked = []         # Range header of every request
        self.hold = None        # an Event: the body waits for it after 100,000 bytes
        self.status = 0
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                asked = self.headers.get('Range')
                outer.asked.append(asked)
                if outer.status:
                    self.send_error(outer.status)
                    return
                data = bytearray(outer.data)
                for n, left in list(outer.damage.items()):
                    if left:
                        data[n * PIECE + 3] ^= 1
                a, b = 0, len(data)
                if asked and outer.ranges:
                    first, last = asked[6:].split('-')
                    a, b = int(first), int(last) + 1 if last else len(data)
                    self.send_response(206)
                    self.send_header('Content-Range', f'bytes {a}-{b - 1}/{len(data)}')
                else:
                    self.send_response(200)
                for n in list(outer.damage):
                    if outer.damage[n] and a <= n * PIECE + 3 < b:
                        outer.damage[n] -= 1
                body = bytes(data[a:b])
                self.send_header('Content-Length', str(len(body)))
                self.send_header('ETag', '"one"')
                self.end_headers()
                if outer.cut:
                    body = body[:outer.cut.pop(0)]
                try:
                    if outer.hold:
                        self.wfile.write(body[:100000])
                        self.wfile.flush()
                        outer.hold.wait(10)
                        body = body[100000:100100]           # a little more, so the reader wakes and sees the button
                    self.wfile.write(body)
                except OSError:
                    pass

        self.http = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.http.server_port}/My%20mod.cimspkg'


@pytest.fixture
def server():
    s = Server()
    yield s
    if s.hold:
        s.hold.set()
    s.http.shutdown()
    s.http.server_close()


def known(server):
    pieces = [hashlib.sha256(DATA[i:i + PIECE]).hexdigest() for i in range(0, len(DATA), PIECE)]
    return [{'name': 'M', 'version': '1', 'file': 'My mod.cimspkg', 'size': len(DATA), 'piece': PIECE,
             'pieces': pieces, 'url': server.url}]


def make(tmp_path, packages=()):
    d = mods_download.Download(str(tmp_path / 'dl'), known=list(packages))
    d.wait_s = 0
    return d


def get(d, url, sha=''):
    assert d.start(url, sha) == ''
    d.wait()
    return d.view()


def done_ok(view):
    assert view['status'] == 'done', view
    with open(view['path'], 'rb') as f:
        assert f.read() == DATA


def reach(d, n):
    end = time.monotonic() + 10
    while d.view()['done'] < n:
        assert time.monotonic() < end, d.view()
        time.sleep(.02)


def test_nothing_is_requested_until_start_and_unknown_is_not_verified(tmp_path, server):
    d = make(tmp_path)
    assert d.view()['status'] == 'idle' and server.asked == [] and not (tmp_path / 'dl').exists()
    view = get(d, server.url)
    done_ok(view)
    assert view['verified'] == 'not verified' and view['name'] == 'My mod.cimspkg' and not view['known']
    assert make(tmp_path).view()['status'] == 'done' and len(server.asked) == 1


def test_the_sha_of_the_player(tmp_path, server):
    assert get(make(tmp_path), server.url, hashlib.sha256(DATA).hexdigest())['verified'] == 'sha256'
    view = get(make(tmp_path / 'other'), server.url, '0' * 64)
    assert view['status'] == 'error' and 'does not match' in view['message']
    assert list((tmp_path / 'other' / 'dl').iterdir()) == []


@pytest.mark.parametrize('is_known', [False, True])
def test_breaks_are_gone_on_from(tmp_path, server, is_known):
    server.cut = [PIECE + 100, 0, PIECE * 2]
    done_ok(get(make(tmp_path, known(server) if is_known else ()), server.url))
    assert server.asked[1] and len(server.asked) == 4


def test_only_the_damaged_piece_is_fetched_again(tmp_path, server):
    server.damage = {2: 1}
    view = get(make(tmp_path, known(server)), server.url)
    done_ok(view)
    assert view['verified'] == 'pieces'
    assert server.asked == [f'bytes=0-{len(DATA) - 1}', f'bytes={2 * PIECE}-{3 * PIECE - 1}']


def test_a_piece_that_stays_damaged(tmp_path, server):
    server.damage = {1: 99}
    view = get(make(tmp_path, known(server)), server.url)
    assert view['status'] == 'error' and 'damaged' in view['message'] and len(server.asked) == 3


def test_a_bad_piece_on_disk_is_the_only_one_fetched(tmp_path, server):
    d = make(tmp_path, known(server))
    done_ok(get(d, server.url))
    path = d.view()['path']
    with open(path, 'r+b') as f:
        f.seek(3 * PIECE + 9)
        f.write(b'?!')
    server.asked.clear()
    again = make(tmp_path, known(server))
    done_ok(get(again, server.url))
    assert again.view()['path'] == path and server.asked == [f'bytes={3 * PIECE}-{4 * PIECE - 1}']
    server.asked.clear()
    done_ok(get(make(tmp_path, known(server)), server.url))
    assert server.asked == []


@pytest.mark.parametrize('is_known', [False, True])
def test_a_server_without_ranges(tmp_path, server, is_known):
    server.ranges = False
    server.cut = [PIECE * 2 + 5]
    view = get(make(tmp_path, known(server) if is_known else ()), server.url)
    done_ok(view)
    assert view['resumable'] is False


@pytest.mark.parametrize('is_known', [False, True])
def test_pause_restart_and_resume(tmp_path, server, is_known):
    packages = known(server) if is_known else ()
    server.hold = threading.Event()
    d = make(tmp_path, packages)
    assert d.start(server.url) == ''
    reach(d, 1)
    assert d.start(server.url) == 'A download is already running.'
    d.pause()
    server.hold.set()
    d.wait()
    assert d.view()['status'] == 'paused'
    server.hold = None
    server.asked.clear()
    later = make(tmp_path, packages)                        # the app was closed and opened
    assert later.view()['status'] == 'paused' and server.asked == []
    assert 'paused' in later.start('http://127.0.0.1:1/other.cimspkg')
    assert later.resume() == ''
    later.wait()
    done_ok(later.view())
    assert server.asked[0].startswith('bytes=') and not server.asked[0].startswith('bytes=0-')


def test_cancel_leaves_nothing(tmp_path, server):
    server.hold = threading.Event()
    d = make(tmp_path)
    d.start(server.url)
    reach(d, 1)
    d.cancel()
    server.hold.set()
    d.wait()
    assert d.view()['status'] == 'idle' and list((tmp_path / 'dl').iterdir()) == []


def test_not_enough_space(tmp_path, server, monkeypatch):
    monkeypatch.setattr(mods_download.shutil, 'disk_usage', lambda _p: shutil._ntuple_diskusage(10, 10, 1000))
    for packages in ((), known(server)):
        view = get(make(tmp_path / str(len(packages)), packages), server.url)
        assert view['status'] == 'error' and 'Not enough space' in view['message']


def test_a_wrong_size_and_a_refusal(tmp_path, server):
    packages = known(server)
    server.data = DATA + b'x'
    assert 'not the package' in get(make(tmp_path, packages), server.url)['message']
    server.status = 404
    assert '404' in get(make(tmp_path / 'b'), server.url)['message']


@pytest.mark.parametrize('url', ['ftp://127.0.0.1/y.cimspkg', 'file:///c:/x', 'http://', 'http://127.0.0.1/a b', 'x.cimspkg',
                                 'http://user:pw@127.0.0.1/x', 'http://127.0.0.1:abc/x'])
def test_links_that_are_refused(tmp_path, url):
    assert make(tmp_path).start(url).startswith('Paste a full link')


@pytest.mark.parametrize('tail, name', [
    ('..%2F..%2Fevil.exe', 'evil.exe.cimspkg'), ('%5C%5Cserver%5Cshare', 'share.cimspkg'), ('', 'download.cimspkg'),
    ('CON.cimspkg', 'download.cimspkg'), ('a%3Ab*c%3F.cimspkg', 'a_b_c_.cimspkg'), ('...', 'download.cimspkg'),
    ('x' * 300, 'x' * 100 + '.cimspkg'),
])
def test_file_names_are_harmless(tail, name):
    assert mods_download.safe_name('http://127.0.0.1/' + tail) == name


def test_the_bundled_list():
    (package,) = mods_download.known_packages()
    assert package['piece'] == 32 * 1024 * 1024 and len(package['pieces']) == 42
    assert package['url'].endswith('/' + package['file'])


@pytest.mark.parametrize('is_known', [False, True])
def test_a_changed_finished_download_is_not_called_checked(tmp_path, server, is_known):
    packages = known(server) if is_known else ()
    first = get(make(tmp_path, packages), server.url)
    done_ok(first)
    path = pathlib.Path(first['path'])
    raw = bytearray(path.read_bytes())
    raw[200] ^= 0x55
    path.write_bytes(bytes(raw))
    later = make(tmp_path, packages)
    v = later.view()
    assert v['status'] != 'done' and v['verified'] == '', v
    server.asked.clear()
    assert later.start(server.url) == ''
    later.wait()
    done_ok(later.view())
    assert later.view()['verified'] == ('pieces' if is_known else 'not verified')


def test_a_corrupt_record_or_orphan_part_is_cleaned(tmp_path, server):
    for name in ('corrupt', 'orphan'):
        base = tmp_path / name
        folder = base / 'dl'
        folder.mkdir(parents=True)
        (folder / 'My mod.cimspkg.part').write_bytes(b'X' * 1000)
        if name == 'corrupt':
            (folder / 'download.json').write_bytes(b'{"url": "http://127.0.0.1/My%20mod.cimspkg", "na')
        d = make(base, known(server))
        assert d.view()['status'] == 'idle', (name, d.view())
        assert list(folder.iterdir()) == [], (name, sorted(x.name for x in folder.iterdir()))
        assert d.start(server.url) == ''
        d.wait()
        v = d.view()
        assert v['status'] == 'done' and v['name'] == 'My mod.cimspkg', (name, v)
        assert sorted(x.name for x in folder.iterdir()) == ['My mod.cimspkg', 'download.json'], name
