"""The Strategy tab: what it shows is what the core's evidence allows, and the whole tab on a copied NHL 24 save
(OT24_TEST_SAVES, as tests/test_real_save.py; skipped without one)."""
import pytest

import nhl24_core as core
from overtime_roster.app import strategy_ctl as S
from test_lines_tab import AHL, MTL, app, real  # noqa: F401


def view(ctl):
    return ctl.parts['strategy'].view()


def rows(ctl):
    return {r['field']: r for s in view(ctl)['sections'] for r in s['rows']}


def test_only_fields_with_evidence():
    sections, fields = S.layout()
    assert all(f['confidence'] in ('proven', 'likely') for f in fields.values())
    assert all(f['note'] for f in fields.values() if f['confidence'] == 'likely')
    assert fields['defense']['confidence'] == 'likely'
    assert list(fields) == [f['field'] for s in core.strategy_layout() for f in s['fields']] and sections
    assert not any('Penalty' in f['label'] for f in fields.values())


@real
def test_values_are_the_core_s_and_the_unsure_ones_say_so(app):  # noqa: F811
    ctl, api = app
    api.strategy_hidden(True)
    for team in (1, MTL, 22, AHL, 108):
        api.rail_team(team)
        got, want = rows(ctl), ctl.session.roster.strategy(team)
        assert {f: r['value'] for f, r in got.items()} == want['values']
        assert {f for f, r in got.items() if r['mixed']} == set(want['mixed'])
    assert got['defense']['likely'] and not got['oz_forecheck']['likely']
    api.strategy_hidden(False)
    hidden = {f for f, x in ctl.parts['strategy'].fields.items() if x['hidden']}
    assert hidden and not hidden & set(rows(ctl))


@real
def test_the_page_follows_the_core_s_list(app, monkeypatch):  # noqa: F811
    ctl, api = app
    fewer = [s for s in core.strategy_layout() if s['title'] in ('Team', 'Forward Line 1')]
    monkeypatch.setattr(core, 'strategy_layout', lambda: fewer)
    part = S.StrategyCtl(ctl)
    assert [s['title'] for s in part.view()['sections']] == ['Team strategies', 'Forward Line 1']
    assert 'error' in part.set_value('defense1_bias1', 3)


@real
def test_draft_apply_undo_and_take_back(app):  # noqa: F811
    ctl, api = app
    api.tab('strategy')
    api.rail_team(MTL)
    was = ctl.session.roster.strategy(MTL)
    change = {'oz_forecheck': (was['values']['oz_forecheck'] + 1) % 4, 'forward2_bias4': 9, 'defense3_bias1': 0}
    for f, v in change.items():
        assert api.strategy_set(f, v) == {'ok': True}
    api.rail_team(AHL)
    assert not view(ctl)['touched'] and ctl.parts['strategy'].drafts() == 'Strategies not applied yet: MTL.'
    api.strategy_set('opressure', 0, MTL)               # a late answer of the page still reaches its own team
    api.rail_team(MTL)
    assert view(ctl)['touched'] and not ctl.session.dirty
    api.strategy_set('opressure', was['values']['opressure'])
    assert api.strategy_apply() == {'ok': True}
    assert ctl.session.roster.strategy(MTL)['values'] == {**was['values'], **change} and len(ctl.session.pending()) == 1
    assert view(ctl)['mine'] and not view(ctl)['touched']
    api.edits_undo()
    assert ctl.session.roster.strategy(MTL) == was and not view(ctl)['can_undo']
    api.edits_redo()
    player = ctl.session.roster.team(1)['players'][0]['id']
    ctl.edit(lambda r: r.edit_player(player, {'number': r.player(player)['free_numbers'][0]}), team=1)
    api.strategy_undo()                                 # an edit of another team came after
    assert ctl.session.roster.strategy(MTL) == was and not view(ctl)['can_undo']


@real
def test_a_value_whose_units_differ(app):  # noqa: F811
    ctl, api = app
    nhl = ctl.session.roster.teams('nhl')
    team, field = next(((t['number'], f) for t in nhl for f in ctl.session.roster.strategy(t['number'])['mixed']), (None, None))
    if team is None:
        pytest.skip('the core offers no value that is kept for several units')
    api.rail_team(team)
    was = ctl.session.roster.strategy(team)
    assert rows(ctl)[field]['value'] is None
    api.strategy_set(field, 1)
    api.strategy_apply()
    now = ctl.session.roster.strategy(team)
    assert now['values'][field] == 1 and field not in now['mixed']
    api.strategy_undo()
    assert ctl.session.roster.strategy(team) == was


@real
@pytest.mark.parametrize('field, value', [('oz_forecheck', 4), ('oz_forecheck', -1), ('oz_forecheck', '1'), ('oz_forecheck', True),
                                          ('oz_forecheck', None), ('pk', 1)])
def test_values_the_game_does_not_have(app, field, value):  # noqa: F811
    ctl, api = app
    assert 'error' in api.strategy_set(field, value) and not ctl.parts['strategy'].held


@real
def test_free_agents_have_none(app):  # noqa: F811
    ctl, api = app
    api.rail_league('free')
    assert view(ctl)['why'].startswith('Free agents') and 'error' in api.strategy_apply()
