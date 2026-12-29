"""Utah textures and colours are applied only by pressing Apply Utah update to all builds; nothing writes them by itself."""
import pathlib

import pytest

from overtime_roster.app import builds as B, paths, setup_ctl, suite_engine
from test_setup_download import (STOCK_EXE, add_hilals, add_vram, dds_names, fresh, pin_exe, set_textures, settle,  # noqa: F401
                                 stock_hash, web)


def _roots_by_build(monkeypatch):
    """Every build plays its own game folder; the colour step records which folder it was asked for."""
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root',
                        lambda self, build=None: '/games/' + (build or self.ctl.builds.current).id)
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    asked = []

    def fake(self, root=None):
        asked.append(root)
        return {'state': 'applied', 'root': root, 'result': {'counts': {'nhl_game': 1}, 'dir': 'd'}}
    monkeypatch.setattr(setup_ctl.SetupCtl, '_apply_utah_colours', fake)
    return asked


@pytest.mark.colours
def test_look_start_and_refresh_never_apply_utah_by_themselves(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, hroot = add_hilals(home, ctl, textures=False)
    vram, vroot = add_vram(home, ctl)
    set_textures(vram, ())
    set_textures(hajdeo_build := ctl.builds.get('hajdeo'), ())
    asked = _roots_by_build(monkeypatch)
    for _ in range(3):
        api.setup_look()
        settle(ctl)
    ctl.parts['setup'].ready()
    settle(ctl)
    api.setup_refresh()
    settle(ctl)
    api.setup_look()
    settle(ctl)
    assert dds_names(vram) == [] and dds_names(hilals) == [] and dds_names(hajdeo_build) == []
    assert (hroot / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (hroot / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert asked == []
    assert 'utah' not in (ctl.prefs.get('setup') or {})


def test_a_hilals_only_pc_is_never_updated_by_a_look(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, hroot = add_hilals(home, ctl, textures=False)
    api.setup_look()
    settle(ctl)
    assert dds_names(hilals) == [] and not ctl.busy and 'setup' not in ctl.prefs or 'utah' not in ctl.prefs.get('setup', {})


def test_the_result_keeps_added_repaired_and_unchanged_apart(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    set_textures(ctl.builds.get('hajdeo'), ('a.dds', 'b.dds'))           # both right
    hilals, hroot = add_hilals(home, ctl, textures=False)
    set_textures(hilals, ('a.dds',))                       # a is right, b is missing
    vram, vroot = add_vram(home, ctl)
    set_textures(vram, ('a.dds', 'b.dds'))
    pathlib.Path(vram.user_dir, 'texture_override', 'a.dds').write_bytes(b'someone else')   # a differs: repaired
    api.setup_utah()
    settle(ctl)
    state = ctl.prefs['setup']['utah']
    assert state['added'] == ['b.dds']
    assert state['repaired'] == ['a.dds']
    assert state['unchanged'] == ['a.dds', 'b.dds']
    assert state['backed_up'] and all(isinstance(x, str) for x in state['backed_up'])


def _games(monkeypatch, plan):
    """plan: build id -> game folder name ('' for no game). The colour step answers by folder name."""
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root',
                        lambda self, build=None: (lambda n: '/games/' + n if n else '')(plan.get((build or self.ctl.builds.current).id, '')))
    calls = []

    def fake(self, root=None):
        calls.append(root)
        if root.endswith('wrong'):
            return {'state': 'problem', 'root': root, 'problem': f'The game folder layout was not recognised in {root}.'}
        if root.endswith('old'):
            return {'state': 'noupdate', 'root': root,
                    'note': 'Utah team colours need the 01.60 update (game-UPDATE folder), which this game does not have.'}
        return {'state': 'applied', 'root': root, 'result': {'counts': {'nhl_game': 2, 'stadiumlighting': 3}, 'dir': 'bk-' + root[-4:]}}
    monkeypatch.setattr(setup_ctl.SetupCtl, '_apply_utah_colours', fake)
    return calls


def _all_three(home, ctl):
    hilals, hroot = add_hilals(home, ctl, app_ver='01.60', textures=False)
    vram, vroot = add_vram(home, ctl)
    hajdeo = ctl.builds.get('hajdeo')
    for b in (hilals, vram, hajdeo):
        set_textures(b, ())
    return hilals, vram, hajdeo


@pytest.mark.colours
def test_the_button_does_textures_and_colours_for_every_build_with_its_own_backups(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    hilals, vram, hajdeo = _all_three(home, ctl)
    set_textures(hajdeo, ('a.dds',)).joinpath('a.dds').write_bytes(b'mine')   # a file the update must back up
    calls = _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'two'})
    ctl.remember(setup={'utah_restored': True,
                        'utah_colours': {'state': 'problem', 'problem_root': '/games/one', 'last_problem': 'old trouble'}})
    api.setup_utah()
    settle(ctl)
    for b in (hilals, vram, hajdeo):
        assert dds_names(b) == ['a.dds', 'b.dds']
    assert sorted(calls) == ['/games/one', '/games/two']            # once per game folder, not per build
    setup = ctl.prefs['setup']
    assert setup['utah_restored'] is True                 # old setting is left unread and untouched
    col = setup['utah_colours']
    assert 'state' not in col and 'problem_root' not in col and 'last_problem' not in col
    assert col['applied'] is True
    assert {r['root'] for r in col['roots']} == {'/games/one', '/games/two'}
    assert setup['utah']['builds'] and set(setup['utah']['builds']) == {hilals.name, vram.name, hajdeo.name}
    backups = pathlib.Path(paths.app_dir(paths.BACKUPS)) / 'utah'
    assert list((backups / 'hajdeo').rglob('*a.dds*'))              # the build's own backup folder
    assert not (backups / 'hilals').exists() or not list((backups / 'hilals').rglob('*a.dds*'))
    text = ctl.status['text']
    assert ctl.status['tone'] == 'good', text
    assert f'{hajdeo.name} and {hilals.name}: Utah team colours applied' in text or f'{hilals.name} and {hajdeo.name}: Utah team colours applied' in text
    assert f'{vram.name}: Utah team colours applied' in text
    assert 'in the game databases and the arena lighting' in text


@pytest.mark.colours
def test_a_wrong_game_root_or_a_game_without_the_update_is_a_line_not_a_failed_run(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    hilals, vram, hajdeo = _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'wrong', 'hajdeo': 'old', B.VRAM: 'good'})
    api.setup_utah()
    settle(ctl)
    for b in (hilals, vram, hajdeo):
        assert dds_names(b) == ['a.dds', 'b.dds']                    # textures are everywhere
    text = ctl.status['text']
    assert ctl.status['tone'] == 'caution'
    assert f'{hilals.name}: Utah team colours were not changed: The game folder layout was not recognised in /games/wrong.' in text
    assert f'{hajdeo.name}: Utah team colours need the 01.60 update' in text
    assert f'{vram.name}: Utah team colours applied' in text
    assert text.count('press Apply Utah update') == 1
    col = ctl.prefs['setup']['utah_colours']
    assert col['applied'] is True and col['root'] == '/games/good'
    assert col['state'] == 'problem' and col['problem_root'] == '/games/wrong'


@pytest.mark.colours
def test_a_build_with_no_game_folder_says_so(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    hilals, vram, hajdeo = _all_three(home, ctl)
    calls = _games(monkeypatch, {'hilals': '', 'hajdeo': 'g', B.VRAM: 'g'})
    api.setup_utah()
    settle(ctl)
    assert calls == ['/games/g']
    assert f'{hilals.name}: no game folder was found, so its team colours were not changed.' in ctl.status['text']
    assert dds_names(hilals) == ['a.dds', 'b.dds']


def _fake_suite(monkeypatch, stacks):
    """stacks: game folder -> list of undo entries (kinds); records every folder read or undone."""
    seen = []

    def read_undo(root, backups):
        seen.append(('read', root))
        return {'entries': [{'kind': k, 'dir': f'{n}'} for n, k in enumerate(stacks.get(root, []))]}

    def undo_last(root, backups, **k):
        seen.append(('undo', root))
        stacks[root].pop()
    monkeypatch.setattr(suite_engine, 'read_undo', read_undo)
    monkeypatch.setattr(suite_engine, 'undo_last', undo_last)
    return seen


@pytest.mark.colours
def test_restore_after_the_button_undoes_every_game_the_button_touched(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    hilals, vram, hajdeo = _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'two'})
    api.setup_utah()
    settle(ctl)
    assert {r['root'] for r in ctl.prefs['setup']['utah_colours']['roots']} == {'/games/one', '/games/two'}
    # the game pointed at now is a third one: Restore must not touch it
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: '/games/third')
    stacks = {'/games/one': ['utah-colours'], '/games/two': ['utah-colours', 'utah-colours'], '/games/third': ['utah-colours']}
    seen = _fake_suite(monkeypatch, stacks)
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert stacks == {'/games/one': [], '/games/two': [], '/games/third': ['utah-colours']}
    assert all(root != '/games/third' for _, root in seen)
    for b in (hilals, vram, hajdeo):
        assert dds_names(b) == []                                    # the textures of all three builds are gone
    assert 'Stock game colours restored: 3 Utah colour changes undone' in ctl.status['text']
    assert ctl.status['tone'] == 'good', ctl.status
    assert 'utah_colours' not in ctl.prefs['setup'] and 'utah_restored' not in ctl.prefs['setup']


@pytest.mark.colours
def test_restore_names_a_game_it_could_not_undo_and_keeps_the_record(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    hilals, vram, hajdeo = _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'two'})
    api.setup_utah()
    settle(ctl)
    stacks = {'/games/one': ['utah-colours'], '/games/two': ['utah-colours', 'scorebug']}
    _fake_suite(monkeypatch, stacks)
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert stacks['/games/one'] == [] and stacks['/games/two'] == ['utah-colours', 'scorebug']
    assert ctl.status['tone'] == 'caution'
    assert '/games/two: A newer Suite change is in the way' in ctl.status['text']
    assert '1 Utah colour change undone' in ctl.status['text']
    assert ctl.prefs['setup']['utah_colours']['applied'] is True          # kept: Restore can be pressed again


def test_restore_without_a_recorded_game_never_acts_on_the_current_one(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    ctl.remember(setup={'utah_colours': {'applied': True, 'when': 'then'}})      # no root recorded
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: '/games/now')
    seen = _fake_suite(monkeypatch, {'/games/now': ['utah-colours']})
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert seen == []
    assert 'did not record which game folder' in ctl.status['text'] and ctl.status['tone'] == 'caution'


def test_the_button_tooltip_says_what_it_does():
    js = (pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'setup.js').read_text(encoding='utf-8')
    tip = js[js.index("title=\"Puts the Utah Mammoth update"):js.index('>Apply Utah update to all builds<//>')]
    for words in ('hilals, HajDEO and Tallcedar-native', "swapped for our rebuilt 1.0.2", 'version 01.00',
                  'Nothing is applied by itself', 'only when you press this button',
                  'roster saves are never changed', 'its own line'):
        assert words in tip
    assert 'on its own' not in tip


@pytest.mark.colours
def test_a_second_restore_after_a_partial_one_reports_nothing_false(fresh, web, monkeypatch):
    home, _h, ctl, api = fresh
    _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'two'})
    api.setup_utah()
    settle(ctl)
    stacks = {'/games/one': ['textures', 'utah-colours'], '/games/two': ['utah-colours', 'scorebug']}
    _fake_suite(monkeypatch, stacks)
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert 'A newer Suite change' in ctl.status['text'] and ctl.status['tone'] == 'caution'
    col = ctl.prefs['setup']['utah_colours']                  # game one is undone: only game two is still recorded
    assert [r['root'] for r in col['roots']] == ['/games/two'] and col['root'] == '/games/two' and col['applied']
    stacks['/games/two'].pop()                                # the player undoes the scorebug in Suite
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert stacks == {'/games/one': ['textures'], '/games/two': []}
    assert ctl.status['tone'] == 'good' and 'in the way' not in ctl.status['text'], ctl.status['text']
    assert not ctl.prefs['setup'].get('utah_colours')


@pytest.mark.colours
def test_restore_leaves_an_older_suite_entry_alone_without_a_false_problem(fresh, web, monkeypatch):
    home, _h, ctl, api = fresh
    _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'one'})
    api.setup_utah()
    settle(ctl)
    _fake_suite(monkeypatch, {'/games/one': ['textures', 'utah-colours']})
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert ctl.status['tone'] == 'good' and 'in the way' not in ctl.status['text']


@pytest.mark.colours
def test_the_button_clears_an_old_colour_problem_for_its_game(fresh, web, monkeypatch):
    home, _h, ctl, api = fresh
    _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'two'})
    ctl.remember(setup={'utah_colours': {'state': 'problem', 'problem_root': '/games/two', 'last_problem': 'old trouble'}})
    api.setup_utah()
    settle(ctl)
    col = ctl.prefs['setup']['utah_colours']
    assert col.get('applied') and 'state' not in col and 'problem_root' not in col and 'last_problem' not in col, col


@pytest.mark.colours
def test_no_extra_automatic_colour_job_after_the_button_when_the_vram_game_was_not_last(fresh, web, monkeypatch):
    home, _h, ctl, api = fresh
    _all_three(home, ctl)
    _games(monkeypatch, {'hilals': 'two', 'hajdeo': 'one', B.VRAM: 'two'})
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    api.setup_utah()
    settle(ctl)
    assert ctl.parts['setup']._utah_colours_need('/games/two') is False


def test_a_damaged_bundle_is_never_applied_by_look(fresh, web, monkeypatch):
    from overtime_roster.app import utah_bundle
    home, hajdeo, ctl, api = fresh
    vram, vroot = add_vram(home, ctl)
    set_textures(vram, ())
    said = []
    monkeypatch.setattr(ctl, 'say', lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', '0' * 64)
    for _ in range(3):
        api.setup_look()
        settle(ctl)
    assert dds_names(vram) == []
    assert not [x for x in said if 'Utah Mammoth textures were not installed' in x]


@pytest.mark.colours
def test_nothing_applies_utah_by_itself_and_the_button_still_covers_every_build(fresh, web, monkeypatch):
    home, hajdeo_root, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, vram, hajdeo = _all_three(home, ctl)
    calls = _games(monkeypatch, {'hilals': 'one', 'hajdeo': 'one', B.VRAM: 'two'})
    part = ctl.parts['setup']
    for _ in range(2):
        api.setup_look()
        settle(ctl)
    part.ready()
    settle(ctl)
    api.setup_refresh()
    settle(ctl)
    api.setup_look()
    settle(ctl)
    for b in (hilals, vram, hajdeo):
        assert dds_names(b) == []
    assert calls == []
    v = part.view()['utah']
    assert v['in_builds'] == [] and set(v['out_builds']) == {hilals.name, vram.name, hajdeo.name}
    ctl.remember(setup={'utah_restored': True})
    api.setup_utah()
    settle(ctl)
    for b in (hilals, vram, hajdeo):
        assert dds_names(b) == ['a.dds', 'b.dds']
    assert sorted(calls) == ['/games/one', '/games/two']
    v = part.view()['utah']
    assert set(v['in_builds']) == {hilals.name, vram.name, hajdeo.name} and v['out_builds'] == []
    assert ctl.prefs['setup']['utah_restored'] is True
    js = (pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'setup.js').read_text(encoding='utf-8')
    assert 'utah.in_builds' in js and 'Utah textures are in' in js and 'Utah textures are not in' in js
