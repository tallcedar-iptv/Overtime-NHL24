"""Check Utah colours: reads the games' own files and never writes."""
import pytest

from overtime_roster.app import builds as B, setup_ctl, suite_engine, suite_gen4b, suite_legacy, suite_oodle, suite_t3db, \
    utah_colours
from overtime_roster.app.suite_common import SuiteError
from test_setup_download import add_hilals, add_vram, fresh, settle, web  # noqa: F401
from test_utah_bundle import _lighting

EDITS = {'nhl_game': 573, 'initial_experience': 604}


def _game(monkeypatch, left=(0, 0), lighting=None, conflict=None):
    monkeypatch.setattr(suite_t3db, 'read_game_db', lambda root, index, name, **k: name.encode())
    monkeypatch.setattr(utah_colours, 'load_patch', lambda: {n: {'edits': [{'was': 1, 'value': 1}] + [{'was': 1, 'value': 2}] * c} for n, c in EDITS.items()})

    def plan(raw, edits, **k):
        if conflict:
            raise conflict
        return raw, dict(zip(EDITS, left))[raw.decode()], []
    monkeypatch.setattr(utah_colours, 'plan_db', plan)
    stock = _lighting()
    monkeypatch.setattr(suite_legacy, 'read_legacy',
                        lambda *a, **k: lighting if lighting is not None else utah_colours.plan_stadium(stock)[0])
    monkeypatch.setattr(suite_legacy, 'replace_legacy', lambda *a, **k: pytest.fail('the check must not write'))


@pytest.mark.parametrize('left,state', [((0, 0), 'applied'), ((573, 604), 'missing'), ((3, 0), 'partly')])
def test_check_game_counts_what_apply_would_still_change(monkeypatch, left, state):
    _game(monkeypatch, left)
    got = utah_colours.check_game('root', {})
    assert (got['state'], got['left'], got['total'], got['lighting']) == (state, sum(left), 1177, 'applied')


def test_check_game_names_a_foreign_value_and_the_lighting(monkeypatch):
    _game(monkeypatch, lighting=_lighting(), conflict=SuiteError('row 22 has a value', 'utah_colours_conflict'))
    got = utah_colours.check_game('root', {})
    assert got['state'] == 'other' and 'row 22' in got['problem'] and got['lighting'] == 'missing'
    _game(monkeypatch, lighting=_lighting(2))
    assert utah_colours.check_game('root', {})['lighting'] == 'other'
    _game(monkeypatch, conflict=SuiteError('cannot save', 'utah_colours_save'))
    with pytest.raises(SuiteError):                     # not a colour question: never reported as "another mod"
        utah_colours.check_game('root', {})


@pytest.mark.colours
def test_the_button_reports_each_game_folder_and_changes_no_settings(fresh, web, monkeypatch):
    home, _hajdeo, ctl, api = fresh
    hilals, _ = add_hilals(home, ctl, textures=False)
    vram, _ = add_vram(home, ctl)
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root',
                        lambda self, build=None: '/games/' + ('two' if build.id == B.VRAM else 'one'))
    monkeypatch.setattr(suite_engine, 'game_facts', lambda r: {'shape_ok': True, 'update_present': True})
    monkeypatch.setattr(suite_oodle, 'available', lambda: True)
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index', lambda root, **k: root)
    asked = []

    def check(root, index, **k):
        asked.append(root)
        return {'state': 'applied' if root.endswith('two') else 'missing', 'left': 0, 'total': 1177,
                'lighting': 'applied' if root.endswith('two') else 'missing', 'problem': ''}
    monkeypatch.setattr(utah_colours, 'check_game', check)
    before = repr(ctl.prefs)
    api.setup_utah_check()
    settle(ctl)
    text = ctl.status['text']
    assert sorted(asked) == ['/games/one', '/games/two']           # once per game folder
    assert f'{vram.name}: the Utah team colours are in the game databases and the arena lighting.' in text
    assert 'the Utah team colours are not in the game databases. The arena lights are still Arizona red. Press Apply' in text
    assert ctl.status['tone'] == 'caution' and repr(ctl.prefs) == before


def test_counting_reads_the_same_as_planning_the_write():
    """On a copy of a real save: check_game's count-only pass agrees with what Apply would change."""
    import os
    import pathlib
    from nhl24_core import slots
    folder = pathlib.Path(os.environ.get('OT24_TEST_SAVES') or 'none') / 'RosterCustom0'
    if not folder.is_dir():
        pytest.skip('set OT24_TEST_SAVES to a copy of real saves')
    db, edits = slots.read(folder).db, utah_colours.load_savedata_patch()
    saved, changed, _tags = utah_colours.plan_db(db, edits)
    assert changed and utah_colours.plan_db(db, edits, count_only=True)[1] == changed
    assert utah_colours.plan_db(saved, edits, count_only=True)[1] == 0
    assert utah_colours.plan_db(saved, edits, reverse=True, count_only=True)[1] == changed
    with pytest.raises(SuiteError) as err:
        utah_colours.plan_db(db, [dict(edits[0], was=1, value=2)], count_only=True)
    assert err.value.code == 'utah_colours_conflict'
