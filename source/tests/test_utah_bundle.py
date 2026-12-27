"""Bundled Utah textures manifest, copy/repair, backup/restore and colour patch data."""
import hashlib
import json
import pathlib

import pytest

from overtime_roster.app import setup_ctl, utah_bundle, utah_colours
from overtime_roster.app.suite_common import SuiteError

PIN = utah_bundle.MANIFEST_SHA256       # read before conftest.py switches the check off for the made-up bundles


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


def _one_file_bundle(tmp_path, monkeypatch):
    bundle = tmp_path / 'bundle'
    sha = make_bundle(bundle, {'a.dds': b'dds a'})
    monkeypatch.setattr(utah_bundle, 'DIR', str(bundle))
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', sha)
    target, backup = tmp_path / 'override', tmp_path / 'backup'
    target.mkdir()
    return utah_bundle.entries(verify_hashes=True), target, backup


def test_restore_keeps_a_file_put_in_after_the_utah_one(tmp_path, monkeypatch):
    """The player (or a texture tool) replaced the Utah file after the update: Restore must not put an older file over it."""
    entries, target, backup = _one_file_bundle(tmp_path, monkeypatch)
    (target / 'a.dds').write_bytes(b'first a')
    utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    (target / 'a.dds').write_bytes(b'newer a')
    restored = utah_bundle.restore_folder(str(target), entries, backup_dir=str(backup))
    assert (target / 'a.dds').read_bytes() == b'newer a'
    assert restored['skipped'] == ['a.dds'] and restored['restored'] == []
    assert (backup / 'a.dds').read_bytes() == b'first a'        # kept for a later Restore


def test_apply_after_restore_backs_up_the_newer_file(tmp_path, monkeypatch):
    """Apply, Restore, a new file of the player's, Apply again: that new file is what a second Restore brings back."""
    entries, target, backup = _one_file_bundle(tmp_path, monkeypatch)
    (target / 'a.dds').write_bytes(b'first a')
    utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    utah_bundle.restore_folder(str(target), entries, backup_dir=str(backup))
    assert (target / 'a.dds').read_bytes() == b'first a'
    (target / 'a.dds').write_bytes(b'newer a')
    stats = utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    assert stats['backed_up'] == ['a.dds'] and (target / 'a.dds').read_bytes() == b'dds a'
    utah_bundle.restore_folder(str(target), entries, backup_dir=str(backup))
    assert (target / 'a.dds').read_bytes() == b'newer a'


def test_apply_over_a_replaced_utah_file_loses_no_bytes(tmp_path, monkeypatch):
    """Apply, the player's own file over the Utah one, Apply again: neither of the player's files is lost."""
    entries, target, backup = _one_file_bundle(tmp_path, monkeypatch)
    (target / 'a.dds').write_bytes(b'first a')
    utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    (target / 'a.dds').write_bytes(b'newer a')
    stats = utah_bundle.sync_folder(str(target), entries, backup_dir=str(backup))
    assert stats['backed_up'] == ['a.dds'] and (target / 'a.dds').read_bytes() == b'dds a'
    kept = sorted(p.read_bytes() for p in backup.iterdir() if p.is_file())
    assert kept == [b'first a', b'newer a']
    utah_bundle.restore_folder(str(target), entries, backup_dir=str(backup))
    assert (target / 'a.dds').read_bytes() == b'newer a'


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


def test_the_shipped_bundle_passes_the_real_check(monkeypatch):
    """With the pinned hash on, as a player's copy has it: conftest.py switches it off for every other test."""
    assert len(PIN) == 64
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', PIN)
    monkeypatch.setattr(utah_bundle, 'DIR', setup_ctl.UTAH_ASSET_DIR_DEFAULT)
    assert len(utah_bundle.entries(verify_hashes=True)) >= 64


@pytest.mark.parametrize('ending', [b'\n', b'\r\n'])
def test_line_endings_do_not_make_the_list_damaged_but_a_change_does(tmp_path, monkeypatch, ending):
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', PIN)
    raw = (pathlib.Path(setup_ctl.UTAH_ASSET_DIR_DEFAULT) / 'manifest.json').read_bytes().replace(b'\r\n', b'\n')
    (tmp_path / 'manifest.json').write_bytes(raw.replace(b'\n', ending))
    assert len(utah_bundle._load_manifest(tmp_path)) >= 64
    (tmp_path / 'manifest.json').write_bytes(raw.replace(b'"size": ', b'"size": 1', 1).replace(b'\n', ending))
    with pytest.raises(utah_bundle.BundleError, match='does not match'):
        utah_bundle._load_manifest(tmp_path)


# ---- game root, skip report, retry (brief 02) ----------------------------------------------------------

class _Stub:
    """Just enough controller for SetupCtl's Utah helpers."""

    def __init__(self, eboot='', prefs=None):
        cur = type('C', (), {'eboot': eboot, 'id': 'hajdeo-vram', 'root': '', 'name': 'Tallcedar-native'})() if eboot else None
        self.builds = type('B', (), {'current': cur, 'all': lambda self: [cur] if cur else []})()
        self.prefs = prefs or {}
        self.parts = {}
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


# ---- arena lighting (stadium 22) ------------------------------------------------------------------------

def _lighting(n=3):
    stock = utah_colours.STADIUM_STOCK
    return b'{"stadium": 1, "c": {"red":0.1}}\n' + b'\n'.join(b'  ' + stock + b',' for _ in range(n)) + b'\n'


def test_stadium_patch_changes_exactly_three_same_length_and_reverses():
    stock = _lighting()
    assert len(utah_colours.STADIUM_STOCK) == len(utah_colours.STADIUM_UTAH) == 44
    new, changed = utah_colours.plan_stadium(stock)
    assert changed == 3 and len(new) == len(stock)
    assert new.count(utah_colours.STADIUM_UTAH) == 3 and utah_colours.STADIUM_STOCK not in new
    again, none = utah_colours.plan_stadium(new)          # already patched: nothing to do
    assert none == 0 and again == new
    back, n = utah_colours.plan_stadium(new, reverse=True)
    assert n == 3 and back == stock
    assert hashlib.sha256(back).hexdigest() == hashlib.sha256(stock).hexdigest()


@pytest.mark.parametrize('count', [0, 2, 4])
def test_stadium_patch_refuses_other_counts(count):
    with pytest.raises(SuiteError):
        utah_colours.plan_stadium(_lighting(count))


def test_apply_to_game_writes_dbs_and_lighting_in_one_transaction(tmp_path, monkeypatch):
    from overtime_roster.app import suite_legacy, suite_t3db
    seen = {}
    monkeypatch.setattr(suite_t3db, 'read_game_db', lambda *a, **k: b'DB')
    monkeypatch.setattr(utah_colours, 'plan_db', lambda raw, edits, **k: (b'patched-db', 5, ['kOtt']))
    monkeypatch.setattr(suite_legacy, 'read_legacy', lambda *a, **k: _lighting())
    monkeypatch.setattr(suite_legacy, 'replace_legacy',
                        lambda root, idx, files, **k: seen.update(files=files, kind=k.get('kind')) or {'changed': 1})
    res = utah_colours.apply_to_game(str(tmp_path), {}, backups_dir=str(tmp_path))
    assert seen['kind'] == 'utah-colours'
    assert set(seen['files']) == {'gamemodes/database/t3db/nhl_game.db', 'gamemodes/roster/initial_experience.db',
                                  utah_colours.STADIUM_LEGACY}
    assert seen['files'][utah_colours.STADIUM_LEGACY].count(utah_colours.STADIUM_UTAH) == 3
    assert res['counts']['stadiumlighting'] == 3


def _looking(tmp_path, monkeypatch, prefs):
    """A SetupCtl whose Setup look reaches _retry_utah_colours; install_utah calls are counted."""
    from overtime_roster.app import builds, configfile, suite_engine
    root = _fake_game(tmp_path)
    monkeypatch.setattr(builds, 'game_info', lambda eboot: {'folder': str(root / 'game')})
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    monkeypatch.setattr(configfile, 'blocked', lambda: False)
    stub = _Stub(str(root / 'game' / 'eboot.bin'), prefs)
    stub.busy = ''
    s = _setup(stub)
    s.game = type('G', (), {'running': lambda self, fresh=False: False})()
    s._utah_need_cache = None
    s._utah_need = lambda: {'colours': s._utah_colours_need(), 'textures': False, 'exe': False}
    started = []
    s.install_utah = lambda auto=False: started.append(auto)
    return s, root, started


def test_a_lasting_colour_problem_for_the_same_root_starts_no_job(tmp_path, monkeypatch):
    s, root, started = _looking(tmp_path, monkeypatch, {})
    s.ctl.prefs = {'setup': {'utah_colours': {'state': 'problem', 'problem_root': str(root),
                                              'last_problem': 'The Oodle library is needed'}}}
    for _ in range(5):
        s._retry_utah_colours()
    assert started == []
    # Another game folder retries once, and so does the old 'skipped' pref with an empty root.
    s.ctl.prefs = {'setup': {'utah_colours': {'state': 'problem', 'problem_root': str(root) + '-other'}}}
    s._retry_utah_colours()
    assert started == [True]
    s.ctl.prefs = {'setup': {'utah_colours': {'state': 'skipped', 'root': ''}}}
    s._retry_utah_colours()
    assert started == [True]                  # the same game was tried once this session
    s._utah_colours_tried = ''
    s._retry_utah_colours()
    assert started == [True, True]


def test_the_automatic_colour_step_never_touches_a_roster_save(tmp_path, monkeypatch):
    from overtime_roster.app import builds, paths, suite_engine, suite_gen4b, suite_oodle
    root = _fake_game(tmp_path)
    saves = tmp_path / 'savedata'
    saves.mkdir()
    fake = saves / 'RosterCustom0'
    fake.write_bytes(b'ARIZONA-COLOURS' * 50)
    before = fake.read_bytes()
    monkeypatch.setattr(builds, 'game_info', lambda eboot: {'folder': str(root / 'game')})
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    monkeypatch.setattr(suite_oodle, 'available', lambda: True)
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index', lambda *a, **k: {})
    monkeypatch.setattr(paths, 'app_path', lambda *a, **k: str(tmp_path / 'app'))
    monkeypatch.setattr(utah_colours, 'apply_to_game', lambda *a, **k: {'noop': False, 'dir': 'x', 'counts': {}})
    monkeypatch.setattr(utah_colours, 'apply_to_saves',
                        lambda *a, **k: pytest.fail('saves must not be written by the automatic step'))
    stub = _Stub(str(root / 'game' / 'eboot.bin'))
    stub.builds = type('B', (), {'current': stub.builds.current,
                                 'all': lambda self: [type('X', (), {'root': str(tmp_path), 'save_dir': str(saves)})()]})()
    res = _setup(stub)._apply_utah_colours()
    assert res['state'] == 'applied' and 'saves' not in res
    assert fake.read_bytes() == before


def _patched_game(monkeypatch, tmp_path, *, db_raises=None, lighting=None, lighting_error=None):
    from overtime_roster.app import suite_legacy, suite_t3db
    seen = {'replaced': 0}
    monkeypatch.setattr(suite_t3db, 'read_game_db', lambda *a, **k: b'DB')

    def plan(raw, edits, **k):
        if db_raises:
            raise db_raises
        return b'patched-db', 5, ['kOtt']
    monkeypatch.setattr(utah_colours, 'plan_db', plan)

    def read(*a, **k):
        if lighting_error:
            raise lighting_error
        return lighting
    monkeypatch.setattr(suite_legacy, 'read_legacy', read)
    monkeypatch.setattr(suite_legacy, 'replace_legacy',
                        lambda root, idx, files, **k: seen.update(files=files, replaced=seen['replaced'] + 1) or {'changed': 1})
    return seen


def test_a_non_stock_database_is_refused_with_a_plain_message_and_nothing_is_written(tmp_path, monkeypatch):
    seen = _patched_game(monkeypatch, tmp_path, lighting=_lighting(),
                         db_raises=SuiteError('Utah team colours: nhl_game row 22 field XooE has a value Overtime '
                                              'does not expect (1234). Restore stock game files or undo the other '
                                              'change first; nothing was changed.', 'utah_colours_conflict'))
    with pytest.raises(SuiteError) as err:
        utah_colours.apply_to_game(str(tmp_path), {}, backups_dir=str(tmp_path))
    assert 'does not expect' in str(err.value) and 'nothing was changed' in str(err.value)
    assert seen['replaced'] == 0


def test_a_missing_lighting_file_is_skipped_with_a_note_and_the_db_colours_apply(tmp_path, monkeypatch):
    seen = _patched_game(monkeypatch, tmp_path, lighting_error=SuiteError('stadiumlighting.json is missing', 'legacy_missing'))
    res = utah_colours.apply_to_game(str(tmp_path), {}, backups_dir=str(tmp_path))
    assert seen['replaced'] == 1 and utah_colours.STADIUM_LEGACY not in seen['files']
    assert res['counts']['stadiumlighting'] == 0 and 'lighting was left as it is' in res['notes'][0]


def test_a_non_stock_lighting_file_does_not_block_the_db_colours(tmp_path, monkeypatch):
    seen = _patched_game(monkeypatch, tmp_path, lighting=_lighting(2))      # 2 hits: another mod's file
    res = utah_colours.apply_to_game(str(tmp_path), {}, backups_dir=str(tmp_path))
    assert seen['replaced'] == 1 and utah_colours.STADIUM_LEGACY not in seen['files']
    assert res['notes'] and res['counts']['nhl_game'] == 5


def test_the_lighting_notes_never_say_nothing_was_changed(tmp_path, monkeypatch):
    for lighting in (_lighting(2), None):
        kw = {'lighting': lighting} if lighting is not None else \
            {'lighting_error': SuiteError('stadiumlighting.json is missing', 'legacy_missing')}
        seen = _patched_game(monkeypatch, tmp_path, **kw)
        res = utah_colours.apply_to_game(str(tmp_path), {}, backups_dir=str(tmp_path))
        note = ' '.join(res['notes'])
        assert note.startswith('The arena lighting was left as it is') and 'Nothing was changed' not in note
        assert 'legacy' not in note and 'Utah arena lighting:' not in note


def test_the_colour_sentence_is_true_for_every_combination():
    f = setup_ctl.colour_sentence
    assert 'game databases and the arena lighting' in f('applied', {'nhl_game': 3, 'stadiumlighting': 3})
    both_db = f('applied', {'nhl_game': 3, 'initial_experience': 1, 'stadiumlighting': 0})
    assert both_db.endswith('in the game databases.')
    light_only = f('applied', {'nhl_game': 0, 'initial_experience': 0, 'stadiumlighting': 3})
    assert light_only.startswith('Utah arena lighting applied') and 'already Utah' in light_only
    assert 'nothing was changed' in f('already', {'nhl_game': 0, 'stadiumlighting': 0})
    assert 'nothing was changed' in f('applied', {})
