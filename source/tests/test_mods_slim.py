"""Format 2 packages: copies from the game and from the package, refusals, rollback and Revert."""
import hashlib
import pathlib

import pytest

import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_brings, mods_engine, mods_part, mods_pkg, mods_scan, mods_slim, paths
from overtime_roster.app.mods_pkg import ModsError

A, B, C = 'game\\Data\\a.cas', 'game\\Data\\b.cas', 'game\\Data\\c.cas'
S, D, N = 'game-UPDATE\\Patch\\s.cas', 'game\\Data\\gone.bin', 'game\\Data\\new.bin'
P = 'user\\patches\\nhl24.xml'
XML = (b'<?xml version="1.0" encoding="utf-8"?><Patch>'
       b'<Metadata Name="Pressure meter visuals off" isEnabled="true" AppVer="01.60" Author="CIMS"><PatchList/></Metadata>'
       b'<Metadata Name="Tuning: gGlideFriction = 0.006" isEnabled="true" AppVer="01.60" Author="nhl24tuner"/>'
       b'</Patch>')


def block(seed, n=400):
    return bytes((seed * 7 + i * 13 + i // 97) % 251 for i in range(n))


def world():
    a, b, s, d = block(1), block(2), block(3), block(4)
    # a: its first 100 bytes are replaced, then the old ones are written further on (read from what was kept)
    new_a = block(9, 100) + a[:100] + s[50:150] + a[300:]
    # b: the original bytes of a (already written over), a range of the new a, one of its own, and a deleted file's
    new_b = a[0:100] + new_a[20:80] + b[160:200] + b[200:]
    new_b = new_b[:200] + new_b[20:60] + b[240:]
    new_c = s[:40] + new_a[0:30] + d[10:90] + block(8, 50)
    files = [
        {'path': A, 'stock_bytes': a, 'mod_bytes': new_a, 'ranges': [[0, 300]],
         'steps': [('fresh', 100), ('stock', A, 0, 100), ('stock', S, 50, 100)]},
        {'path': D, 'action': 'delete', 'stock_bytes': d},
        {'path': B, 'stock_bytes': b, 'mod_bytes': new_b, 'ranges': [[0, 160], [200, 40]],
         'steps': [('stock', A, 0, 100), ('done', A, 20, 60), ('done', B, 20, 40)]},
        {'path': N, 'action': 'add', 'mod_bytes': new_c,
         'steps': [('stock', S, 0, 40), ('done', A, 0, 30), ('stock', D, 10, 80), ('fresh', 50)]},
        {'path': P, 'action': 'put', 'mod_bytes': XML},
    ]
    return files, [(A, a), (S, s), (D, d)]


def build(tmp_path, files=None, sources=None, **kw):
    files, sources = world() if files is None else (files, sources)
    root = tmp_path / 'root'
    fake_mods.make_game(root, update='01.60')
    p = fake_mods.make_slim(tmp_path / 'm.cimspkg', files, sources, streams_of=64, **kw)
    fake_mods.set_stock(root, p)
    return root, p, paths.app_path(paths.BACKUPS, 'mods')


def install(root, p, backups, **kw):
    pkg = mods_pkg.read_package(str(p))
    return mods_engine.apply(str(root), pkg, mods_pkg.snapshot_model(pkg), backups, game_problem=lambda: '', **kw)


def revert(root, backups):
    state = mods_engine.find_states(str(root), backups)['states'][0]
    mods_engine.revert(str(root), state, state['dir'], game_problem=lambda: '')


def read(root, rel):
    return pathlib.Path(root, *rel.split('\\')).read_bytes()


def test_install_gives_the_files_and_revert_the_originals(tmp_path):
    files, _sources = world()
    root, p, backups = build(tmp_path)
    before = fake_mods.tree_hashes(root)
    assert mods_pkg.read_package(str(p))['format'] == 2
    install(root, p, backups)
    for f in files:
        if f.get('action') == 'delete':
            assert not pathlib.Path(root, *f['path'].split('\\')).exists()
        else:
            assert read(root, f['path']) == f['mod_bytes'], f['path']
    assert [n.name for n in pathlib.Path(backups).iterdir() if n.is_file()] == []      # nothing unpacked is left
    revert(root, backups)
    assert fake_mods.tree_hashes(root) == before
    assert not (root / 'user').exists()


def test_a_patch_file_that_was_there_comes_back(tmp_path):
    root, p, backups = build(tmp_path)
    (root / 'user' / 'patches').mkdir(parents=True)
    (root / P.replace('\\', '/')).write_bytes(b'my own patches')
    install(root, p, backups)
    assert read(root, P) == XML
    revert(root, backups)
    assert read(root, P) == b'my own patches'


def test_a_left_out_file_can_still_be_copied_from(tmp_path):
    files, _sources = world()
    root, p, backups = build(tmp_path)
    install(root, p, backups, skip={A.lower()})
    assert read(root, B) == files[2]['mod_bytes'] and read(root, N) == files[3]['mod_bytes']


def test_snapshot_round_trip(tmp_path):
    _root, p, _backups = build(tmp_path)
    snap = mods_pkg.snapshot_model(mods_pkg.read_package(str(p)))
    again = mods_pkg.load_snapshot(mods_pkg.save_snapshot(snap, str(tmp_path / 'snaps')))
    assert again['entries'] == snap['entries'] and again['format'] == 2 and again['totals']['fresh_bytes']


def test_only_the_used_places_of_a_source_have_to_be_right(tmp_path):
    root, p, backups = build(tmp_path)
    where = root / S.replace('\\', '/')
    data = bytearray(where.read_bytes())
    data[399] ^= 1                                  # not copied from
    where.write_bytes(data)
    install(root, p, backups)
    revert(root, backups)
    data[60] ^= 1                                   # copied from
    where.write_bytes(data)
    before = fake_mods.tree_hashes(root)
    with pytest.raises(ModsError, match='do not match'):
        install(root, p, backups)
    assert fake_mods.tree_hashes(root) == before
    where.unlink()
    assert mods_engine.check_sources(str(root), mods_pkg.read_package(str(p))) == [{'path': S, 'state': 'missing'}]


@pytest.mark.parametrize('after', ['Installing b.cas', 'Installing new.bin', 'Installing nhl24.xml'])
def test_cancel_part_way_puts_everything_back(tmp_path, after):
    root, p, backups = build(tmp_path)
    before = fake_mods.tree_hashes(root)
    flag = []
    with pytest.raises(mods_engine.Cancelled, match='stock files were put back'):
        install(root, p, backups, report=lambda text, *a: flag.append(1) if text == after else None,
                cancelled=lambda: bool(flag))
    assert fake_mods.tree_hashes(root) == before


def test_a_wrong_result_puts_everything_back(tmp_path):
    files, sources = world()
    files[3]['mod_bytes'] = files[3]['mod_bytes'][:-1] + b'?'
    files[3]['steps'] = files[3]['steps'][:-1] + [('stock', S, 0, 50)]
    root, p, backups = build(tmp_path, files, sources)
    before = fake_mods.tree_hashes(root)
    with pytest.raises(ModsError, match='did not verify'):
        install(root, p, backups)
    assert fake_mods.tree_hashes(root) == before


def steps(i, new):
    def change(files, _sources):
        files[i]['steps'] = new
    return change


@pytest.mark.parametrize('change', [
    steps(0, [('done', B, 0, 100), ('fresh', 200)]),                       # copies from a later place
    steps(0, [('fresh', 10), ('done', A, 5, 290)]),                        # overlaps itself
    steps(2, [('done', A, 290, 100), ('fresh', 100)]),                     # outside that file's ranges
    steps(0, [('stock', S, 350, 100), ('fresh', 200)]),                    # past the end of the source
    steps(0, [('fresh', 301)]),                                            # longer than the ranges
    steps(0, [('fresh', 299)]),                                            # shorter
], ids=['later', 'itself', 'outside', 'past', 'long', 'short'])
def test_bad_copy_lists_change_nothing(tmp_path, change):
    files, sources = world()
    change(files, sources)
    root, p, backups = build(tmp_path, files, sources)
    before = fake_mods.tree_hashes(root)
    with pytest.raises(ModsError, match='damaged|bad manifest'):
        install(root, p, backups)
    assert fake_mods.tree_hashes(root) == before


def lie(part, key, by):
    def change(m):
        target = m['Streams'][0] if part == 'stream' else m['OpList']
        target[key] += by
    return change


@pytest.mark.parametrize('mutate', [
    lie('stream', 'Size', -1), lie('stream', 'Size', 1), lie('stream', 'Length', 1), lie('list', 'Size', 15),
    lambda m: m['Sources'][0].update(Path='game\\..\\x'), lambda m: m['Sources'][0].update(Path='C:\\x'),
    lambda m: m['Files'][4].update(Path='user\\patches\\other.xml'), lambda m: m['Files'][4].update(Path='user\\x.dll'),
    lambda m: m['Files'][0].update(Ranges=[[0, 1 << 41]]), lambda m: m['Files'][0].update(Ops=-1),
    lambda m: m.update(Streams=[]), lambda m: m.pop('Sources'), lambda m: m.update(Extra=1),
], ids=list('abcdefghijklm'))
def test_hostile_manifests_change_nothing(tmp_path, mutate):
    root, p, backups = build(tmp_path, mutate=mutate)
    before = fake_mods.tree_hashes(root)
    with pytest.raises(ModsError):
        install(root, p, backups)
    assert fake_mods.tree_hashes(root) == before


def test_format_1_still_may_not_write_outside_the_game(tmp_path):
    p = fake_mods.make_package(tmp_path / 'one.cimspkg', [{'path': P, 'action': 'put', 'mod_bytes': XML}])
    with pytest.raises(ModsError, match='unsafe path'):
        mods_pkg.read_package(str(p))


def test_tuner_values_of_a_patch_file():
    got = mods_brings.tuner(XML)
    assert [r['name'] for r in got['patches']] == ['Pressure meter visuals off', 'Tuning: gGlideFriction = 0.006']
    assert got['values'] == [{'name': 'gGlideFriction', 'value': '0.006', 'app_ver': '01.60'}] and not got['problem']
    assert mods_brings.tuner(b'<!DOCTYPE x><Patch/>')['problem'] and mods_brings.tuner(b'<Patch')['problem']


def test_a_scan_reads_what_lies_across_stock_bytes_left_out_of_the_ranges(tmp_path):
    """A slim package leaves out of its ranges what the game has there already; a thing may lie across such a place."""
    a = block(1)
    new = a[:100] + block(5, 20) + a[120:300] + block(6, 20) + a[320:] + block(7, 30)
    root, p, _backups = build(tmp_path, [{'path': A, 'stock_bytes': a, 'mod_bytes': new,
                                          'ranges': [[100, 20], [300, 20], [400, 30]]}], [])
    package = mods_pkg.read_package(str(p))
    kept = mods_scan.Kept(str(tmp_path / 'work'))
    layers = mods_scan.Layers(str(root), package, kept)
    layers.slim = mods_slim.Reader(package, str(tmp_path / 'work'))
    try:
        cas = A.lower()
        # begins before a range, reaches across a gap, ends after the last range
        wants = {cas: {50: 60, 110: 200, 310: 40, 390: 30}}
        mods_scan._stream(layers, str(p), wants, {cas: {(90, 250), (305, 100)}}, (), lambda share: None, None)
        for at, n in wants[cas].items():
            assert kept.get(cas, at, n) == new[at:at + n], at
        for at, n in ((90, 250), (305, 100)):
            assert layers.digests[cas, at, n] == hashlib.sha1(new[at:at + n]).hexdigest()
    finally:
        layers.close()


def test_a_scan_of_the_same_package_in_format_2_is_the_same(tmp_path):
    game = fm.make(tmp_path)
    root, before = str(game['root']), fake_mods.tree_hashes(game['root'])
    two = fake_mods.to_format2(game['p'], tmp_path / 'two.cimspkg', root)
    results, packages = [], []
    for p in (game['p'], two):
        package = mods_pkg.read_package(str(p))
        scan = fm.plain_json(mods_scan.scan(root, package, str(tmp_path / 'work')))
        assert scan['package'] == package['package']['manifest_sha256']
        results.append(dict(scan, seconds=0, package=''))
        packages.append(package)
    assert results[0] == results[1]
    assert list((tmp_path / 'work').iterdir()) == []
    package, backups = packages[1], str(tmp_path / 'backups')
    results[1]['package'] = package['package']['manifest_sha256']
    mods_engine.apply(root, package, mods_pkg.snapshot_model(package), backups, game_problem=lambda: '',
                      skip=mods_part.skipped_files(results[1], {'portraits'}),
                      finish=lambda state, save, data: mods_part.leave_out(root, state, save, data, results[1],
                                                                           {'portraits'}))
    state = mods_engine.find_states(root, backups)['states'][0]
    mods_engine.revert(root, state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(root) == before
