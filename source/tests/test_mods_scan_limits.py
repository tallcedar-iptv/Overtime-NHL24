"""A hostile package must not make the scan keep far more than it holds: no real game or mod bytes."""
import pytest

import fake_gen4b as fg
import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_pkg, mods_scan
from overtime_roster.app.mods_pkg import ModsError


def _greedy(tmp, n=64, blob=1 << 20):
    """A package whose table names `n` bundles, each a 'manifest' running to the end of 1 MB of new zero bytes."""
    root = fake_mods.make_game(tmp / 'NHL24-PC-v1.0.2', update='01.60')
    old = fm.Build()
    toc = old.make(fm.content())
    cas = bytes(old.cas[0])
    mod_cas = cas + bytes(blob)
    bundles = [{'entries': [{'patch': 0, 'catalog': 1, 'cas': 0, 'offset': len(cas) + 64 * k,
                             'size': blob - 64 * k}]} for k in range(n)]
    mod_toc = fg.toc_bytes(bundles, [])
    files = [{'path': fm.TOC, 'stock_bytes': toc, 'mod_bytes': mod_toc, 'ranges': [[0, len(mod_toc)]]},
             {'path': fm.CAS, 'stock_bytes': cas, 'mod_bytes': mod_cas, 'ranges': [[len(cas), blob]]}]
    path = fake_mods.make_package(tmp / 'greedy.cimspkg', files, name='Greedy', version='1')
    fake_mods.set_stock(root, path)
    return root, path


def test_scan_refuses_to_keep_more_than_its_limit(tmp_path, monkeypatch):
    root, path = _greedy(tmp_path)
    package = mods_pkg.read_package(path)
    assert package['package']['size'] < 64 << 10              # a small download...
    monkeypatch.setattr(mods_scan, 'KEEP_MAX', 8 << 20, raising=False)
    kept = []
    real = mods_scan.Kept.add

    def add(self, cas, offset, data):
        kept.append(len(data))
        return real(self, cas, offset, data)
    monkeypatch.setattr(mods_scan.Kept, 'add', add)
    with pytest.raises(ModsError, match='far more data'):
        mods_scan.scan(str(root), package, str(tmp_path / 'k'))
    assert sum(kept) <= 8 << 20                                 # ...never kept as 30+ MB of copies
