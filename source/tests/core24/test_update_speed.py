"""The roster update does its costly work once: counted, not timed. No network."""
import io
import ssl
import urllib.request

from nhl24_core import overall, sources

REAL_GET = sources._get                  # the test folder puts its own in its place


def base(kind, level):
    return {a: level for a in overall.WEIGHTS[kind][1]}


def test_the_same_player_is_worked_out_once(monkeypatch):
    added = []
    real = overall.raw
    monkeypatch.setattr(overall, 'raw', lambda kind, attrs: added.append(1) or real(kind, attrs))
    first = overall.solve('F', base('F', 71), 80)
    assert len(added) < 100                                   # one sum per set of attributes tried, not per shift
    first[0].clear()                                          # what a caller does with its answer stays with it
    added.clear()
    again = overall.solve('F', base('F', 71), 80)
    assert not added
    assert again[0] and again[1] == 80 and overall.value('F', again[0]) == 80


def test_the_certificates_are_read_once_for_all_pages(monkeypatch):
    read = []
    real = ssl.create_default_context
    monkeypatch.setattr(ssl, 'create_default_context', lambda *a, **k: read.append(1) or real(*a, **k))

    class Opener:
        def open(self, _request, timeout=None):
            return io.BytesIO(b'{}')
    monkeypatch.setattr(urllib.request, 'build_opener', lambda *handlers: Opener())
    if hasattr(sources, '_context'):
        sources._context.cache_clear()
    for _page in range(5):
        assert REAL_GET(sources.NHL) == b'{}'
    assert len(read) == 1
