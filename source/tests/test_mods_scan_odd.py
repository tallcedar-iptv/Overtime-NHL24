"""Packages built in unusual ways: what is left unticked stays original, or the scan says that it cannot."""
import hashlib
import json
import pathlib
import zlib

import pytest

import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_engine, mods_part, mods_pkg, mods_scan, suite_gen4b as g4, suite_legacy
from overtime_roster.app.mods_pkg import ModsError
from test_mods_scan import app, ask_answer, do_check, do_import, install, run, scan_of, table_bytes, view  # noqa: F401

JERSEY_MESH = 'content/character/skater/league/nhl/boston/adidas/home/mesh_a'
ARENA_MESH = 'content/arena/arenas/boston/boards/mesh_b'
LOOSE = '000000cc-1111-2222-3333-444444444444'


def custom(tmp, parts=None, guids=None, over=(), odd=(b'', b'')):
    """Like fm.make: `guids` renames chunks in the package, `over` writes over originals in place."""
    root = fake_mods.make_game(tmp / 'NHL24-PC-v1.0.2', update='01.60')
    old = fm.Build()
    old.odd = odd[0]
    toc = old.make(fm.content())
    stock = bytes(old.cas[0])
    new = fm.Build(stock, b'', old.known, True)
    new.odd = odd[1]
    saved = dict(fm.G)
    try:
        fm.G.update(guids or {})
        mod_toc = new.make(parts or fm.content(True))
    finally:
        fm.G.update(saved)
    cas, ranges = bytearray(new.cas[0]), []
    for name in over:
        loc = old.known[fm.fg.stored_blocks(fm.content()[name])]
        at = loc['offset'] + loc['size'] - 20
        cas[at:at + 20] = b'Z' * 20
        ranges.append([at, 20])
    if len(cas) > len(stock):
        ranges.append([len(stock), len(cas) - len(stock)])
    path = fake_mods.make_package(tmp / 'any.cimspkg', [
        {'path': fm.TOC, 'stock_bytes': toc, 'mod_bytes': mod_toc, 'ranges': [[0, len(mod_toc)]]},
        {'path': fm.CAS, 'stock_bytes': stock, 'mod_bytes': bytes(cas), 'ranges': sorted(ranges)}], name='Any', version='1')
    fake_mods.set_stock(root, path)
    return {'root': root, 'p': pathlib.Path(path), 'stock': fm.content(), 'mod': fm.content(True)}


def locked(scan):
    return {t['id'] for t in scan['types'] if t['locked']}


def in_bundles(root, guid):
    index = g4.build_index(str(root))
    toc = pathlib.Path(root, *fm.TOC.split('\\')).read_bytes()
    out = []
    for b in index['bundles'].values():
        walk = g4.walk_bundle_record(toc, b['record_at'])
        man = g4.Manifest.parse(g4.read_location(index, walk[0]))
        out += [g4.read_location(index, e) for _k, n, _i, e, _n in mods_scan._items(walk, man) if n == guid]
    return out


def only_text(**more):
    return {**fm.content(), fm.TEXT: fm.content(True)[fm.TEXT], **more}


@pytest.mark.parametrize('name,kind,like', [(fm.THING, 'other', fm.PORTRAIT), (fm.PORTRAIT, 'portraits', fm.THING)])
def test_a_thing_pointed_at_other_original_data_is_never_missed(tmp_path, name, kind, like):
    _package, scan = scan_of(custom(tmp_path, only_text(**{name: fm.content()[like]})), tmp_path)
    assert kind in locked(scan)             # both things now share one place in the table: they cannot be split


@pytest.mark.parametrize('name,kind', [(fm.THING, 'other'), (fm.PORTRAIT, 'portraits'), (fm.JERSEY, 'jerseys')])
def test_an_original_written_over_in_place_comes_back_from_the_backup(tmp_path, name, kind):
    game = custom(tmp_path, only_text(), over=[name])
    before = fake_mods.tree_hashes(game['root'])
    package, scan = scan_of(game, tmp_path)
    assert kind in {t['id'] for t in scan['types']} and not locked(scan)
    state = install(game, tmp_path, scan, package, {'text'})
    want = fm.fg.stored_blocks(game['stock'][name])
    assert table_bytes(game['root'], name) == game['stock'][name]
    assert all(data == want for data in in_bundles(game['root'], fm.G[name]))
    cas = pathlib.Path(game['root'], *fm.CAS.split('\\')).read_bytes()
    assert b'Z' * 20 in cas                 # the package's own bytes are still there; nothing points at them
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


def test_a_database_written_over_in_place_is_never_missed(tmp_path):
    game = custom(tmp_path, only_text(), over=[fm.DB])
    package, scan = scan_of(game, tmp_path)
    assert 'rosters' in {t['id'] for t in scan['types']}
    if 'rosters' not in locked(scan):
        install(game, tmp_path, scan, package, {'text'})
        assert suite_legacy.read_legacy(str(game['root']), {}, fm.DB) == game['stock'][fm.DB]


def test_a_wrong_sha1_in_a_manifest_hides_nothing(tmp_path):
    game = custom(tmp_path, odd=(b'x' * 20, b'x' * 20))
    package, scan = scan_of(game, tmp_path)
    install(game, tmp_path, scan, package, {'text'} | locked(scan))
    want = fm.fg.stored_blocks(game['stock'][fm.PORTRAIT])
    assert in_bundles(game['root'], fm.G[fm.PORTRAIT]) == [want] and 'portraits' not in locked(scan)


def test_a_database_in_a_new_chunk_can_be_left_out(tmp_path):
    game = custom(tmp_path, guids={fm.DB: '000000aa-1111-2222-3333-444444444444'})
    package, scan = scan_of(game, tmp_path)
    assert 'rosters' in {t['id'] for t in scan['types']} and not locked(scan)
    install(game, tmp_path, scan, package, {'text'})
    assert suite_legacy.read_legacy(str(game['root']), {}, fm.DB) == game['stock'][fm.DB]


def test_an_unknown_file_index_never_hides_the_rosters(tmp_path):
    package, scan = scan_of(custom(tmp_path, guids={'index': '000000ab-1111-2222-3333-444444444444'}), tmp_path)
    assert {'rosters', 'text', 'jerseys'} <= locked(scan)
    assert 'cannot be left out' in mods_part.problem(scan, {'portraits', 'text', 'jerseys'})


def test_removed_originals_lock_their_type(tmp_path):
    parts = fm.content(True)
    del parts[fm.THING]
    assert 'other' in locked(scan_of(custom(tmp_path, parts), tmp_path)[1])


def test_data_that_two_types_carry_is_locked(tmp_path, monkeypatch):
    class Two(fm.Build):
        def make(self, parts, meta=b'meta'):
            real, data = fm.fg.toc_bytes, fm.fg.stored_blocks((b'q' if parts[fm.THING][:1] == b'M' else b'p') * 200)

            def both(bundles, chunks):
                for n in (JERSEY_MESH, ARENA_MESH):
                    ebx = b'ebx' + n.encode()
                    man = fm.fg.manifest_bytes(
                        [{'name': n, 'original_size': 3, 'sha1': fm.fg.sha1(ebx)}], [],
                        [{'guid': LOOSE, 'logical_offset': 0, 'logical_size': 200, 'sha1': fm.fg.sha1(data)}], chunk_meta=b'mm')
                    bundles.append({'entries': [self.put(man), self.put(ebx), self.put(data)]})
                chunks.append({'guid': LOOSE, 'loc': self.put(data)})
                return real(bundles, chunks)
            fm.fg.toc_bytes = both
            try:
                return super().make(parts, meta)
            finally:
                fm.fg.toc_bytes = real
    monkeypatch.setattr(fm, 'Build', Two)
    kinds = {mods_scan.type_of(JERSEY_MESH), mods_scan.type_of(ARENA_MESH)}
    assert len(kinds) == 2 and kinds <= locked(scan_of(fm.make(tmp_path), tmp_path)[1])


def test_the_step_leaves_room_to_put_the_originals_back(tmp_path, monkeypatch):
    game = fm.make(tmp_path)
    package, scan = scan_of(game, tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    monkeypatch.setattr(mods_part, '_free_space', lambda *a: mods_part.SAFETY + 1000)
    with pytest.raises(ModsError, match='Not enough disk space'):
        install(game, tmp_path, scan, package, {'portraits'})
    assert fake_mods.tree_hashes(game['root']) == before


def test_every_type_ticked_still_restores_an_original_written_over_in_place(tmp_path):
    game = custom(tmp_path, only_text(), over=[fm.PORTRAIT])
    before = fake_mods.tree_hashes(game['root'])
    package, scan = scan_of(game, tmp_path)
    chosen = {t['id'] for t in scan['types']}
    install(game, tmp_path, scan, package, chosen)
    assert table_bytes(game['root'], fm.PORTRAIT) == game['stock'][fm.PORTRAIT]
    assert all(data == fm.fg.stored_blocks(game['stock'][fm.PORTRAIT])
               for data in in_bundles(game['root'], fm.G[fm.PORTRAIT]))
    state = mods_engine.find_states(str(game['root']), str(tmp_path / 'backups'))['states'][0]
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


def test_a_damaged_package_is_refused_by_the_scan(tmp_path):
    game = custom(tmp_path)
    package = mods_pkg.read_package(str(game['p']))
    raw = game['p'].read_bytes()
    entry = next(e for e in package['entries'] if e['path'] == fm.TOC)
    at, blob = entry['blob_offset'], raw[entry['blob_offset']:entry['blob_offset'] + entry['blob_length']]
    plain, tried = zlib.decompress(blob, -15), 0
    for i in range(20, len(blob)):
        bad = bytearray(blob)
        bad[i] ^= 1
        d = zlib.decompressobj(-15)
        try:
            out = d.decompress(bytes(bad)) + d.flush()
        except zlib.error:
            continue
        if d.eof and not d.unused_data and len(out) == len(plain) and out != plain:
            game['p'].write_bytes(raw[:at] + bytes(bad) + raw[at + len(blob):])
            with pytest.raises(ModsError, match='damaged'):
                mods_scan.scan(str(game['root']), package, str(tmp_path / 'w'))
            tried += 1
            if tried == 10:
                break
    assert tried


def test_a_small_file_that_unpacks_to_a_huge_one_stays_small(tmp_path):
    import tracemalloc
    c = zlib.compressobj(9, 8, -15)
    blob = b''.join(c.compress(bytes(1 << 20)) for _ in range(128)) + c.flush()
    path = tmp_path / 'x'
    path.write_bytes(blob)
    entry = {'path': 'game\\a.cas', 'ranges': [[0, 10]], 'range_bytes': 10, 'blob_offset': 0, 'blob_length': len(blob)}
    tracemalloc.start()
    with pytest.raises(ModsError, match='damaged'):
        list(mods_scan.inflate(str(path), entry))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 60 << 20
    game = fm.make(tmp_path)
    package = json.loads(json.dumps(mods_pkg.read_package(str(game['p']))))
    next(e for e in package['entries'] if e['path'] == fm.TOC)['mod_size'] = 1 << 40
    with pytest.raises(ModsError, match='damaged'):
        mods_scan.scan(str(game['root']), package, str(tmp_path / 'w'))


def test_revert_removes_a_half_written_table(tmp_path):
    game = fm.make(tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    package, scan = scan_of(game, tmp_path)
    state = install(game, tmp_path, scan, package, {'portraits'})
    pathlib.Path(str(pathlib.Path(game['root'], *fm.TOC.split('\\'))) + '.overtime-new').write_bytes(b'half')
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


def test_a_scan_that_does_not_fit_is_forgotten(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    cas = pathlib.Path(app['root'], *fm.CAS.split('\\'))
    good, bad = cas.read_bytes(), bytearray(cas.read_bytes())
    was = fm.Build()
    was.make(fm.content())
    loc = was.known[fm.fg.stored_blocks(fm.content()[fm.THING])]
    bad[loc['offset'] + loc['size'] - 5] ^= 1
    cas.write_bytes(bad)                                    # the scan reads a file that is not original
    run(ctl, api.mods_scan)
    cas.write_bytes(good)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    s = view(ctl)
    assert not s['scan']['ready'] and s['can']['scan'] and s['item']['status'] != 'installed'
    assert hashlib.sha256(cas.read_bytes()).digest() == hashlib.sha256(good).digest()
    run(ctl, api.mods_scan)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert view(ctl)['item']['status'] == 'installed', view(ctl)['message']


def test_a_new_copy_of_the_package_file_is_scanned_again(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    run(ctl, api.mods_scan)
    part = ctl.parts['mods']
    part._scans.clear()
    assert view(ctl)['scan']['ready']
    import os
    os.utime(app['p'], ns=(1, 1))
    part._scans.clear()
    assert not view(ctl)['scan']['ready']


def test_a_full_disk_during_a_scan_is_said_plainly(app, monkeypatch):
    def full(*a):
        raise OSError(28, 'No space left on device')
    do_import(app)
    monkeypatch.setattr(mods_scan.Kept, 'add', full)
    run(app['ctl'], app['api'].mods_scan)
    assert view(app['ctl'])['message'].startswith('The scan could not read or write a file: No space left')


def test_an_unreadable_backup_holds_the_utah_colours_back(app):
    from overtime_roster.app import paths
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    root = str(app['root'])
    state = mods_engine.find_states(root, paths.app_path(paths.BACKUPS, 'mods'))['states'][0]
    (pathlib.Path(state['dir']) / 'manifest.json').write_text('{')
    assert mods_engine.sets_teams(root)


def test_a_package_with_nothing_known_can_still_go_in_whole():
    empty = {'types': []}
    assert mods_part.problem(empty, set()) == '' and mods_part.is_whole(empty, set())
