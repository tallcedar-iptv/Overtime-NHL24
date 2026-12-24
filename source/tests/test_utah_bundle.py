"""Bundled Utah textures manifest, copy/repair, backup/restore and colour patch data."""
import hashlib
import json
import pathlib

import pytest

from overtime_roster.app import setup_ctl, utah_bundle, utah_colours
from overtime_roster.app.suite_common import SuiteError


def make_bundle(folder, files):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for name, data in files.items():
        (folder / name).write_bytes(data)
        items.append({'name': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    manifest = {'bundle': utah_bundle.BUNDLE_ID, 'files': items}
    raw = (json.dumps(manifest, indent=2) + '\n').encode('utf-8')
    (folder / 'manifest.json').write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def test_bundle_sync_backup_and_restore(tmp_path, monkeypatch):
    bundle = tmp_path / 'bundle'
    sha = make_bundle(bundle, {'a.dds': b'dds a', 'b.dds': b'dds b'})
    monkeypatch.setattr(utah_bundle, 'DIR', str(bundle))
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', sha)
    entries = utah_bundle.entries(verify_hashes=True)
    assert [e['name'] for e in entries] == ['a.dds', 'b.dds']
    target = tmp_path / 'override'
    target.mkdir()
    (target / 'a.dds').write_bytes(b'old a')       # player's previous file -> backed up
    (target / 'extra.dds').write_bytes(b'extra')   # unrelated file -> left alone
    backup = tmp_path / 'backup'
    stats = utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    assert stats['repaired'] == ['a.dds'] and stats['added'] == ['b.dds']
    assert stats['backed_up'] == ['a.dds'] and stats['extra'] == ['extra.dds']
    assert (target / 'a.dds').read_bytes() == b'dds a'
    assert (target / 'b.dds').read_bytes() == b'dds b'
    assert (backup / 'a.dds').read_bytes() == b'old a'
    assert utah_bundle.quick_status(str(target))['complete'] is True
    # A second apply is idempotent (unchanged) and does not churn files.
    again = utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    assert again['unchanged'] == ['a.dds', 'b.dds'] and again['added'] == [] and again['repaired'] == []
    # Restore puts the old a.dds back, removes the newly added b.dds and keeps extra.
    restored = utah_bundle.restore_folder(str(target), entries, backup_dir=str(backup))
    assert restored['restored'] == ['a.dds'] and restored['removed'] == ['b.dds']
    assert (target / 'a.dds').read_bytes() == b'old a' and not (target / 'b.dds').exists()
    assert (target / 'extra.dds').read_bytes() == b'extra'


def test_bundle_quick_status_and_damage_refusals(tmp_path, monkeypatch):
    bundle = tmp_path / 'bundle'
    sha = make_bundle(bundle, {'a.dds': b'dds a', 'b.dds': b'dds b'})
    monkeypatch.setattr(utah_bundle, 'DIR', str(bundle))
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', sha)
    target = tmp_path / 'override'
    target.mkdir()
    (target / 'a.dds').write_bytes(b'wrong size')
    status = utah_bundle.quick_status(str(target))
    assert status['complete'] is False and status['missing'] == ['b.dds'] and status['wrong_size'] == ['a.dds']
    # Missing manifest, wrong pinned hash, bad/missing texture all raise the plain BundleError.
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', '0' * 64)
    with pytest.raises(utah_bundle.BundleError) as err:
        utah_bundle.entries()
    assert 'missing or damaged' in str(err.value)
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', sha)
    (bundle / 'b.dds').write_bytes(b'changed')
    with pytest.raises(utah_bundle.BundleError) as err:
        utah_bundle.entries(verify_hashes=True)
    assert 'b.dds' in str(err.value)


def test_colour_patch_data_is_present_and_has_no_raw_game_files():
    patch = utah_colours.load_patch()
    assert set(patch) == {'nhl_game', 'initial_experience'}
    assert len(patch['nhl_game']['edits']) == 574
    assert len(patch['initial_experience']['edits']) == 604
    first = patch['nhl_game']['edits'][0]
    assert (first['tag'], first['row'], first['field'], first['value']) == ('kOtt', 22, 'XooE', 0x4D88C0)
    with pytest.raises(SuiteError):
        utah_colours.load_patch(path='missing-colours.json')


def test_savedata_patch_data_and_db_trailer_split():
    edits = utah_colours.load_savedata_patch()
    assert len(edits) == 568
    assert {e['tag'] for e in edits} == {'kOtt', 'StEO', 'hHbv'}
    head = b'DB\x00\x08' + b'\x00' * 4 + (20).to_bytes(4, 'little') + b'x' * 8
    trailer = b'T' * 18
    assert utah_colours._split_db(head) == (head, b'')
    assert utah_colours._split_db(head + trailer) == (head, trailer)


def test_real_bundle_matches_manifest():
    # Use the default install folder, not the test fixture monkeypatch.
    entries = utah_bundle._load_manifest(folder=setup_ctl.UTAH_ASSET_DIR_DEFAULT)
    names = {e['name'] for e in entries}
    assert len(entries) >= 64
    assert {'f4e69971545beac0.dds', '5aa42af81034ef3d.dds', '7c863947a3fdd074.dds',
            '3690be5285881bd6.dds', 'dc0c3002269e44ef.dds', '5749f6bfac3acdf1.dds'} <= names


# ---- game root, skip report, retry (brief 02) ----------------------------------------------------------

class _Stub:
    """Just enough controller for SetupCtl's Utah helpers."""

    def __init__(self, eboot='', prefs=None):
        self.builds = type('B', (), {'current': type('C', (), {'eboot': eboot})() if eboot else None,
                                     'all': lambda self: []})()
        self.prefs = prefs or {}
        self.logged = []
        self.host = type('H', (), {'log': lambda s, m: self.logged.append(m)})()


def _setup(stub):
    s = setup_ctl.SetupCtl.__new__(setup_ctl.SetupCtl)
    s.ctl = stub
    return s


def _fake_game(tmp_path, update=True):
    root = tmp_path / 'root'
    (root / 'game' / 'Data').mkdir(parents=True)
    (root / 'game' / 'eboot.bin').write_bytes(b'')
    if update:
        (root / 'game-UPDATE' / 'Patch').mkdir(parents=True)
    return root


def test_utah_game_root_is_the_parent_of_game(tmp_path, monkeypatch):
    from overtime_roster.app import builds, suite_engine
    root = _fake_game(tmp_path)
    monkeypatch.setattr(builds, 'game_info', lambda eboot: {'folder': str(root / 'game')})
    s = _setup(_Stub(str(root / 'game' / 'eboot.bin')))
    assert s._utah_game_root() == str(root)
    assert suite_engine.game_facts(s._utah_game_root())['shape_ok'] is True
    assert _setup(_Stub())._utah_game_root() == ''


def test_old_skipped_pref_triggers_a_retry_once(tmp_path, monkeypatch):
    from overtime_roster.app import builds, suite_engine
    root = _fake_game(tmp_path)
    monkeypatch.setattr(builds, 'game_info', lambda eboot: {'folder': str(root / 'game')})
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    old = {'setup': {'utah_colours': {'state': 'skipped', 'root': ''}}}
    s = _setup(_Stub(str(root / 'game' / 'eboot.bin'), old))
    assert s._utah_colours_need() is True
    s.ctl.prefs = {'setup': {'utah_colours': {'applied': True, 'root': str(root)}}}
    assert s._utah_colours_need() is False


def test_bad_layout_is_a_problem_not_a_silent_skip(tmp_path, monkeypatch):
    from overtime_roster.app import builds
    root = tmp_path / 'odd'
    (root / 'game').mkdir(parents=True)
    (root / 'game' / 'eboot.bin').write_bytes(b'')   # no Data folder: not a game layout
    monkeypatch.setattr(builds, 'game_info', lambda eboot: {'folder': str(root / 'game')})
    stub = _Stub(str(root / 'game' / 'eboot.bin'))
    res = _setup(stub)._apply_utah_colours()
    assert res['state'] == 'problem'
    assert res['root'] and res['problem']
    assert stub.logged
