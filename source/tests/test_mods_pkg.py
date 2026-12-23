"""The strict CIMSPKG1 reader, snapshot writer/loader and identity check."""
import copy
import json
import os
import pathlib

import pytest

import fake_mods
from overtime_roster.app import mods_pkg
from overtime_roster.app.mods_pkg import ModsError


def one_file(tmp_path, name='a.cimspkg', **spec):
    base = {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch', 'stock_bytes': b'ABCD' * 8,
            'mod_bytes': b'ABCD' * 2 + b'WXYZ' + b'ABCD' * 4 + b'TAIL'}
    base.update(spec)
    return pathlib.Path(fake_mods.make_package(tmp_path / name, [base]))


def test_roundtrip_entries_totals_and_offsets(tmp_path):
    stock1 = b'A' * 100 + b'B' * 100
    mod1 = b'A' * 96 + b'XXXX' + b'B' * 100 + b'TAIL'
    stock2 = b'C' * 50
    mod2 = b'C' * 20 + b'YYYY' + b'C' * 26
    stock3 = b'D' * 40
    p = fake_mods.make_package(tmp_path / 'm.cimspkg', [
        {'path': 'game\\Data\\Gen4b\\one.bin', 'action': 'patch', 'stock_bytes': stock1, 'mod_bytes': mod1},
        {'path': 'game\\Data\\Gen4b\\two.bin', 'action': 'patch', 'stock_bytes': stock2, 'mod_bytes': mod2,
         'ranges': [[0, 50]]},
        {'path': 'game-UPDATE\\Patch\\Gen4b\\new.bin', 'action': 'add', 'mod_bytes': b'fresh file'},
        {'path': 'game\\Data\\Gen4b\\gone.bin', 'action': 'delete', 'stock_bytes': stock3},
    ])
    pkg = mods_pkg.read_package(str(p))
    assert pkg['format'] == 1 and pkg['name'] == 'Center Ice mod' and pkg['version'] == '2026.12.15'
    assert pkg['requires'].startswith('NHL24PC')
    assert len(pkg['entries']) == 4
    e = pkg['entries']
    assert [x['path'] for x in e] == [
        'game\\Data\\Gen4b\\one.bin', 'game\\Data\\Gen4b\\two.bin',
        'game-UPDATE\\Patch\\Gen4b\\new.bin', 'game\\Data\\Gen4b\\gone.bin']
    assert [x['action'] for x in e] == ['patch', 'patch', 'add', 'delete']
    assert e[0]['stock_size'] == 200 and e[0]['mod_size'] == 204
    assert e[0]['stock_sha256'] == fake_mods.sha(stock1) and e[0]['mod_sha256'] == fake_mods.sha(mod1)
    assert e[0]['ranges'] == [[96, 4], [200, 4]]
    assert e[0]['range_bytes'] == 8 and e[0]['backup_bytes'] == 4
    assert e[0]['blob_offset'] == 8
    assert e[1]['blob_offset'] == 8 + e[0]['blob_length']
    assert e[2]['stock_size'] == 0 and e[2]['stock_sha256'] is None
    assert e[2]['ranges'] == [[0, 10]] and e[2]['backup_bytes'] == 0
    assert e[3]['mod_size'] == 0 and e[3]['mod_sha256'] is None and e[3]['blob_length'] == 0
    assert e[3]['ranges'] == [] and e[3]['backup_bytes'] == 40
    assert pkg['totals']['files'] == 4 and pkg['totals']['patch'] == 2 and pkg['totals']['add'] == 1
    assert pkg['totals']['delete'] == 1 and pkg['totals']['put'] == 0
    assert pkg['totals']['range_bytes'] == sum(x['range_bytes'] for x in e)
    assert pkg['totals']['blob_bytes'] == sum(x['blob_length'] for x in e)
    assert pkg['package']['path'] == os.path.abspath(str(p))
    assert pkg['package']['size'] == os.path.getsize(p)
    assert len(pkg['package']['manifest_sha256']) == 64


def test_snapshot_roundtrip_writes_only_manifest_json(tmp_path, monkeypatch):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    p = one_file(tmp_path)
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    assert snap['schema'] == 1 and snap['package']['path'] == pkg['package']['path']
    assert 'entries' in snap and len(snap['entries']) == 1
    folder = tmp_path / 'imports'
    saved = mods_pkg.save_snapshot(snap, str(folder))
    assert pathlib.Path(saved).name == pkg['package']['manifest_sha256'] + '.json'
    assert not [x for x in folder.iterdir() if x.name.endswith('.tmp')]
    text = pathlib.Path(saved).read_text(encoding='utf-8')
    assert 'ABCD' not in text and 'WXYZ' not in text       # no payload bytes in the snapshot
    assert mods_pkg.load_snapshot(saved) == snap
    bad = pathlib.Path(saved).read_text(encoding='utf-8').replace('"schema": 1', '"schema": 2')
    pathlib.Path(saved).write_text(bad, encoding='utf-8')
    with pytest.raises(ModsError, match=r'^The saved mod package information could not be read\. Pick the package again\.$'):
        mods_pkg.load_snapshot(saved)


def test_snapshot_loader_rejects_corrupt_action_fields(tmp_path):
    p = one_file(tmp_path)
    snap = mods_pkg.snapshot_model(mods_pkg.read_package(str(p)))
    folder = tmp_path / 'imports'
    saved = mods_pkg.save_snapshot(snap, str(folder))
    for mutate in (
        lambda s: s['entries'][0].update(mod_sha256=None),
        lambda s: s['entries'][0].update(stock_size=0),
        lambda s: s['entries'][0].update(blob_offset=4),
        lambda s: s['entries'][0].update(feature=7),
    ):
        bad = copy.deepcopy(snap)
        mutate(bad)
        pathlib.Path(saved).write_text(json.dumps(bad), encoding='utf-8')
        with pytest.raises(ModsError, match=r'^The saved mod package information could not be read\. Pick the package again\.$'):
            mods_pkg.load_snapshot(saved)
    pathlib.Path(saved).write_text(json.dumps(snap), encoding='utf-8')
    assert mods_pkg.load_snapshot(saved) == snap


def test_saved_bytes_formulas():
    assert mods_pkg.saved_bytes({'action': 'add', 'stock_size': 0, 'mod_size': 10, 'ranges': [[0, 10]]}) == 0
    assert mods_pkg.saved_bytes({'action': 'delete', 'stock_size': 90, 'mod_size': 0, 'ranges': []}) == 90
    assert mods_pkg.saved_bytes({'action': 'put', 'stock_size': 0, 'mod_size': 10, 'ranges': [[0, 10]]}, None) == 0
    assert mods_pkg.saved_bytes({'action': 'put', 'stock_size': 0, 'mod_size': 10, 'ranges': [[0, 10]]}, 123) == 123
    # append-only patch saves nothing; full replacement saves the whole stock; shrink tail is saved
    assert mods_pkg.saved_bytes({'action': 'patch', 'stock_size': 100, 'mod_size': 120, 'ranges': [[100, 20]]}) == 0
    assert mods_pkg.saved_bytes({'action': 'patch', 'stock_size': 100, 'mod_size': 100,
                                 'ranges': [[0, 100]]}) == 100
    assert mods_pkg.saved_bytes({'action': 'patch', 'stock_size': 100, 'mod_size': 80,
                                 'ranges': [[0, 10]]}) == 10 + 20
    assert mods_pkg.saved_bytes({'action': 'patch', 'stock_size': 100, 'mod_size': 40,
                                 'ranges': [[10, 5], [80, 5]]}) == 10 + 60
    # a range starting past stock_size contributes 0, never negative
    assert mods_pkg.saved_bytes({'action': 'patch', 'stock_size': 10, 'mod_size': 20,
                                 'ranges': [[10, 10], [50, 5]]}) == 0


def test_missing_and_bad_container_messages(tmp_path):
    assert not os.path.exists(tmp_path / 'nope.cimspkg')
    with pytest.raises(ModsError, match=r'^This is not a Centre Ice mod package\.$'):
        mods_pkg.read_package(str(tmp_path / 'nope.cimspkg'))
    small = tmp_path / 'small.cimspkg'
    small.write_bytes(b'CIMSPKG1' + b'x' * 4)
    with pytest.raises(ModsError, match=r'^This is not a Centre Ice mod package\.$'):
        mods_pkg.read_package(str(small))
    p = one_file(tmp_path)
    raw = bytearray(p.read_bytes())
    raw[0:8] = b'NOTPKG!!'
    bad = tmp_path / 'head.cimspkg'
    bad.write_bytes(raw)
    with pytest.raises(ModsError, match=r'^This is not a Centre Ice mod package\.$'):
        mods_pkg.read_package(str(bad))
    raw = bytearray(p.read_bytes())
    raw[-8:] = b'BROKEN!!'
    bad = tmp_path / 'tail.cimspkg'
    bad.write_bytes(raw)
    with pytest.raises(ModsError, match=r'^This mod package is incomplete \(truncated download\?\)\.$'):
        mods_pkg.read_package(str(bad))
    pkg = mods_pkg.read_package(str(p))
    # n out of bounds (too small, too large, beyond file)
    raw = bytearray(p.read_bytes())
    raw[-16:-8] = (1).to_bytes(8, 'little', signed=True)
    bad = tmp_path / 'n1.cimspkg'
    bad.write_bytes(raw)
    with pytest.raises(ModsError, match=r'incomplete \(truncated download\?\)'):
        mods_pkg.read_package(str(bad))
    raw = bytearray(p.read_bytes())
    raw[-16:-8] = (mods_pkg.MAX_MANIFEST + 1).to_bytes(8, 'little', signed=True)
    bad = tmp_path / 'n2.cimspkg'
    bad.write_bytes(raw)
    with pytest.raises(ModsError, match=r'incomplete \(truncated download\?\)'):
        mods_pkg.read_package(str(bad))
    assert pkg['name'] == 'Center Ice mod'


def _mutated(tmp_path, mutate, files=None, **kw):
    spec = files or [{'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch', 'stock_bytes': b'A' * 40,
                      'mod_bytes': b'A' * 20 + b'B' * 20}]
    p = fake_mods.make_package(tmp_path / 'm.cimspkg', spec, mutate=mutate, **kw)
    return p


def test_manifest_schema_rejections(tmp_path):
    def expect_msg(mutate, pattern, files=None, **kw):
        p = _mutated(tmp_path, mutate, files, **kw)
        with pytest.raises(ModsError, match=pattern):
            mods_pkg.read_package(str(p))

    expect_msg(lambda m: m.update(Extra=1), r'bad manifest \(unknown key Extra\)')
    expect_msg(lambda m: m.pop('Name'), r'bad manifest \(missing Name\)')
    expect_msg(lambda m: m.update(Name='  '), r'bad manifest \(no name or version\)')
    expect_msg(lambda m: m.update(Version=''), r'bad manifest \(no name or version\)')
    expect_msg(lambda m: m.update(Format=2), r'newer format than this app can read')
    expect_msg(lambda m: m.update(Format=0), r'bad manifest \(format\)')
    expect_msg(lambda m: m.update(Format=True), r'bad manifest \(Format is not an integer\)')
    expect_msg(lambda m: m.update(Files=[]), r'bad manifest \(no files\)')
    expect_msg(lambda m: m.update(Files=[{}] * 10001), r'bad manifest \(too many files\)')
    expect_msg(lambda m: m.update(Name=7), r'bad manifest')
    expect_msg(lambda m: m.update(Created=5), r'bad manifest')
    # non-JSON / non-UTF-8 manifests: build a valid container then corrupt the manifest bytes
    p = one_file(tmp_path, 'raw.cimspkg')
    raw = bytearray(p.read_bytes())
    n = int.from_bytes(raw[-16:-8], 'little', signed=True)
    start = len(raw) - 16 - n
    raw[start:start + 3] = b'\xff\xfe\x80'
    bad = tmp_path / 'utf8.cimspkg'
    bad.write_bytes(raw)
    with pytest.raises(ModsError, match=r'bad manifest \(not UTF-8\)'):
        mods_pkg.read_package(str(bad))
    raw = bytearray(p.read_bytes())
    raw[start:start + n] = b'{' + b' ' * (n - 2) + b'!'
    bad2 = tmp_path / 'json.cimspkg'
    bad2.write_bytes(raw)
    with pytest.raises(ModsError, match=r'bad manifest \(not JSON\)'):
        mods_pkg.read_package(str(bad2))


def test_entry_schema_and_type_hardening(tmp_path):
    def expect(mutate, pattern):
        p = _mutated(tmp_path, mutate)
        with pytest.raises(ModsError, match=pattern):
            mods_pkg.read_package(str(p))

    expect(lambda m: m['Files'][0].update(Extra=1), r'bad manifest \(wrong entry keys\)')
    expect(lambda m: m['Files'][0].pop('Ranges'), r'bad manifest \(wrong entry keys\)')
    expect(lambda m: m['Files'][0].update(StockSize=1.5), r'bad manifest \(StockSize is not an integer\)')
    expect(lambda m: m['Files'][0].update(ModSize=True), r'bad manifest \(ModSize is not an integer\)')
    expect(lambda m: m['Files'][0].update(BlobOffset=True), r'bad manifest \(BlobOffset is not an integer\)')
    expect(lambda m: m['Files'][0].update(BlobLength=1.0), r'bad manifest \(BlobLength is not an integer\)')
    expect(lambda m: m['Files'][0].update(StockSize=-1), r'bad manifest \(size out of range\)')
    expect(lambda m: m['Files'][0].update(ModSize=mods_pkg.MAX_ENTRY_SIZE + 1), r'bad manifest \(size out of range\)')
    expect(lambda m: m['Files'][0].update(BlobOffset=4), r'bad manifest \(blob offset or length out of range\)')
    expect(lambda m: m['Files'][0].update(Ranges=[[0, 20, 1]]), r'bad manifest \(Ranges is not a list')
    expect(lambda m: m['Files'][0].update(Ranges=[[0, 20.5]]), r'bad manifest \(Ranges is not a list')
    expect(lambda m: m['Files'][0].update(ModSha256='xyz'), r'bad manifest \(bad ModSha256')
    expect(lambda m: m['Files'][0].update(ModSha256=123), r'bad manifest \(bad ModSha256')
    expect(lambda m: m['Files'][0].update(Action='copy'), r'bad manifest \(unknown action copy for ')
    expect(lambda m: m['Files'][0].update(Path=12), r'bad manifest \(path is not text\)')


@pytest.mark.parametrize('bad_path', [
    '..\\escape', '/abs', 'C:\\x', 'game\\x:y', 'game\\..\\x', 'game\\foo\\eboot.bin', 'game\\a.orig',
    'game\\x.ot24-mod-new', 'game\\x.ot24-mod-restore', 'other\\x', 'game\\Data\\CON', 'game\\Data\\CON.txt',
    'game\\Data\\x.', 'game\\Data\\x ', 'game\\Data\\.', 'game\\Data\\\\x',
    'game\\sce_sys\\param.sfo', 'game\\package.mft', 'game\\sce_sys', 'game-UPDATE\\sce_sys',
    'game-UPDATE\\sce_sys\\param.sfo', 'game-UPDATE\\package.mft', '\\\\server\\share\\x',
])
def test_unsafe_paths(tmp_path, bad_path):
    p = _mutated(tmp_path, lambda m: m['Files'][0].update(Path=bad_path))
    with pytest.raises(ModsError, match=r'^This mod package has an unsafe path: '):
        mods_pkg.read_package(str(p))


def test_duplicate_paths_case_insensitive(tmp_path):
    def dup(m):
        m['Files'].append(copy.deepcopy(m['Files'][0]))
        m['Files'][1]['Path'] = m['Files'][0]['Path'].lower()
    p = _mutated(tmp_path, dup)
    with pytest.raises(ModsError, match=r'bad manifest \(two entries for '):
        mods_pkg.read_package(str(p))


def test_per_action_hash_and_field_requirements(tmp_path):
    def expect(files, mutate, pattern):
        p = fake_mods.make_package(tmp_path / 'x.cimspkg', files, mutate=mutate)
        with pytest.raises(ModsError, match=pattern):
            mods_pkg.read_package(str(p))

    patch = [{'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch', 'stock_bytes': b'A' * 10,
              'mod_bytes': b'A' * 5 + b'B' * 5}]
    expect(patch, lambda m: m['Files'][0].update(ModSha256=None), r'bad manifest \(patch needs stock and mod hashes')
    expect(patch, lambda m: m['Files'][0].update(StockSha256=None), r'bad manifest \(patch needs stock and mod hashes')
    expect(patch, lambda m: m['Files'][0].update(StockSize=0), r'bad manifest \(patch needs stock and mod hashes')
    add = [{'path': 'game\\Data\\Gen4b\\new.bin', 'action': 'add', 'mod_bytes': b'NEW'}]
    expect(add, lambda m: m['Files'][0].update(ModSha256=None), r'bad manifest \(add has wrong stock or mod fields')
    expect(add, lambda m: m['Files'][0].update(StockSize=1), r'bad manifest \(add has wrong stock or mod fields')
    expect(add, lambda m: m['Files'][0].update(StockSha256='a' * 64), r'bad manifest \(add has wrong stock or mod fields')
    put = [{'path': 'game\\Data\\Gen4b\\put.bin', 'action': 'put', 'mod_bytes': b'PUT'}]
    expect(put, lambda m: m['Files'][0].update(ModSha256=None), r'bad manifest \(put has wrong stock fields')
    expect(put, lambda m: m['Files'][0].update(StockSize=4), r'bad manifest \(put has wrong stock fields')
    delete = [{'path': 'game\\Data\\Gen4b\\gone.bin', 'action': 'delete', 'stock_bytes': b'BYE'}]
    expect(delete, lambda m: m['Files'][0].update(StockSha256=None), r'bad manifest \(delete has wrong fields')
    expect(delete, lambda m: m['Files'][0].update(ModSize=1), r'bad manifest \(delete has wrong fields')
    expect(delete, lambda m: m['Files'][0].update(BlobLength=2), r'bad manifest \(delete has wrong fields')
    expect(delete, lambda m: m['Files'][0].update(Ranges=[[0, 1]]), r'bad manifest \(delete has wrong fields')


def test_range_and_blob_rules(tmp_path):
    def expect(files, mutate, pattern):
        p = fake_mods.make_package(tmp_path / 'r.cimspkg', files, mutate=mutate)
        with pytest.raises(ModsError, match=pattern):
            mods_pkg.read_package(str(p))

    patch = [{'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch', 'stock_bytes': b'A' * 20,
              'mod_bytes': b'A' * 10 + b'B' * 10}]
    expect(patch, lambda m: m['Files'][0].update(Ranges=[[-1, 5]]),
           r'overlapping or out-of-range file data: game\\Data\\Gen4b\\a\.bin\.')
    expect(patch, lambda m: m['Files'][0].update(Ranges=[[0, 0]]),
           r'overlapping or out-of-range file data')
    expect(patch, lambda m: m['Files'][0].update(Ranges=[[15, 10]]),
           r'overlapping or out-of-range file data')
    expect(patch, lambda m: m['Files'][0].update(Ranges=[[0, 5], [5, 5]]),
           r'overlapping or out-of-range file data')
    expect(patch, lambda m: m['Files'][0].update(Ranges=[[0, 6], [5, 5]]),
           r'overlapping or out-of-range file data')
    expect(patch, lambda m: m['Files'][0].update(BlobLength=0),
           r'overlapping or out-of-range file data')
    expect([{'path': 'game\\Data\\Gen4b\\n.bin', 'action': 'add', 'mod_bytes': b'ABC'}],
           lambda m: m['Files'][0].update(Ranges=[[0, 2]]), r'bad manifest \(add has wrong stock or mod fields')
    # blob region tiling: gap, overlap, out-of-order
    two = [{'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'add', 'mod_bytes': b'AAA'},
           {'path': 'game\\Data\\Gen4b\\b.bin', 'action': 'add', 'mod_bytes': b'BBB'}]

    def gap(m):
        m['Files'][1]['BlobOffset'] += 1
    expect(two, gap, r'overlapping or out-of-range file data: .*r\.cimspkg\.')

    def overlap(m):
        m['Files'][1]['BlobOffset'] -= 1
    expect(two, overlap, r'overlapping or out-of-range file data: .*r\.cimspkg\.')

    def order(m):
        f = m['Files']
        f[0]['BlobOffset'], f[1]['BlobOffset'] = f[1]['BlobOffset'], f[0]['BlobOffset']
    expect(two, order, r'overlapping or out-of-range file data: .*r\.cimspkg\.')


def test_soft_link_not_followed_but_manifest_and_size_are_checked(tmp_path):
    p = one_file(tmp_path, 'id.cimspkg')
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    # mtime change alone passes
    os.utime(p, (1, 1))
    mods_pkg.verify_package_identity(str(p), snap)
    # blob bytes changed (same size/manifest) still passes: blobs are not read
    raw = bytearray(p.read_bytes())
    n = int.from_bytes(raw[-16:-8], 'little', signed=True)
    start = len(raw) - 16 - n
    raw[8] ^= 0xFF
    raw[8:start] = bytes([raw[8]]) + raw[9:start]
    p.write_bytes(raw)
    mods_pkg.verify_package_identity(str(p), snap)
    # manifest character changed: same size, hash differs
    raw = bytearray(p.read_bytes())
    at = raw.index(b'Center Ice mod')
    raw[at] = ord('X')
    p.write_bytes(raw)
    with pytest.raises(ModsError, match=r'^The mod package changed or is no longer there\. Pick it again in the Mods tab\.$'):
        mods_pkg.verify_package_identity(str(p), snap)
    # file size mismatch
    p2 = one_file(tmp_path, 'id2.cimspkg')
    pkg2 = mods_pkg.read_package(str(p2))
    snap2 = mods_pkg.snapshot_model(pkg2)
    with open(p2, 'ab') as f:
        f.write(b'X')
    with pytest.raises(ModsError, match=r'^The mod package changed or is no longer there'):
        mods_pkg.verify_package_identity(str(p2), snap2)
    with pytest.raises(ModsError, match=r'^The mod package changed or is no longer there'):
        mods_pkg.verify_package_identity(str(tmp_path / 'missing.cimspkg'), snap2)


def test_invalid_package_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    p = one_file(tmp_path)
    bad = tmp_path / 'bad.cimspkg'
    raw = bytearray(p.read_bytes())
    raw[0] = 0
    bad.write_bytes(raw)
    before = sorted(x.relative_to(tmp_path).as_posix() for x in tmp_path.rglob('*'))
    with pytest.raises(ModsError):
        mods_pkg.read_package(str(bad))
    after = sorted(x.relative_to(tmp_path).as_posix() for x in tmp_path.rglob('*'))
    assert before == after
    assert not (tmp_path / 'app').exists()
