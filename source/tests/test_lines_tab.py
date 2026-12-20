"""The Lines tab: the place rules on made-up lines, and the whole tab on a copied NHL 24 save (OT24_TEST_SAVES, as
tests/test_real_save.py; skipped without one)."""
import os
import pathlib
import shutil
import sys
import time

import pytest

from overtime_roster.app import lines_ctl as L
from overtime_roster.window import main as app_main

SAVES = os.environ.get('OT24_TEST_SAVES', '')
real = pytest.mark.skipif(not os.path.isfile(os.path.join(SAVES, 'RosterCustom1', 'DATA')), reason='OT24_TEST_SAVES is not set')
MTL, AHL = 16, 40


def made_up():
    return {'F': list(range(1, 13)), 'D': list(range(13, 19)), 'G': [19, 20], 'PP1': [1, 13, 2, 3, 14], 'PP2': [4, 15, 5, 6, 16],
            'PP4A': [1, 2, 13, 14], 'XA': [1, 2], 'SO': [1, 2, 3, 4, 5]}


def test_a_scratched_player_takes_every_place_of_the_one_who_goes_out():
    u = made_up()
    L.put(u, 'F:0', 99)
    assert u['F'][0] == u['PP1'][0] == u['PP4A'][0] == u['XA'][0] == u['SO'][0] == 99 and 1 not in L.flat(u).values()


def test_two_who_dress_swap_and_keep_their_other_places():
    u, was = made_up(), made_up()
    L.put(u, 'F:0', 13)                                 # a defender on the wing: allowed, as in the game
    assert (u['F'][0], u['D'][0]) == (13, 1)
    assert {k: u[k] for k in u if k not in 'FD'} == {k: was[k] for k in was if k not in 'FD'}


def test_both_units_of_the_power_play_swap_and_nobody_is_in_a_unit_twice():
    u = made_up()
    L.put(u, 'PP1:0', 4)
    assert u['PP1'][0] == 4 and u['PP2'][0] == 1 and u['PP4A'] == [1, 2, 13, 14]
    u['PP2'][1] = 2                                     # who already plays in both
    L.put(u, 'PP1:2', 5)
    assert u['PP1'][2] == 5 and u['PP2'].count(2) == 1
    assert all(len(set(row)) == len(row) for row in u.values())


# --- on a real save ---------------------------------------------------------------------------------
def settle(ctl):
    end, calm = time.monotonic() + 60, 0
    while calm < 4 and time.monotonic() < end:
        time.sleep(.01)
        calm = 0 if ctl.busy else calm + 1
    assert not ctl.busy


def open_app(two_builds, monkeypatch, slot):
    from nhl24_core import slots
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    shutil.copytree(os.path.join(SAVES, slot), savedata / slot)
    _host, ctl, api = app_main.build(reopen=False)
    api.rosters_open(slot)
    settle(ctl)
    api.tab('lines')
    return ctl, api


@pytest.fixture
def app(two_builds, monkeypatch):
    return open_app(two_builds, monkeypatch, 'RosterCustom1')


def units(ctl, team=MTL):
    return {u['key']: u['players'] for u in ctl.session.roster.lines(team)['units']}


def letters(ctl, team=MTL):
    return {p['id']: p['letter'] for p in ctl.session.roster.lines(team)['players']}


def view(ctl):
    return ctl.parts['lines'].view()


def people(ctl, team=MTL):
    """(dressed skaters, dressed goalies, scratched skaters)"""
    ps = ctl.session.roster.lines(team)['players']
    return ([p['id'] for p in ps if p['dressed'] and p['group'] != 'G'], [p['id'] for p in ps if p['dressed'] and p['group'] == 'G'],
            [p['id'] for p in ps if not p['dressed'] and p['group'] != 'G'])


@real
def test_the_rules(app):
    ctl, api = app
    api.rail_team(MTL)
    skaters, goalies, scratched = people(ctl)
    before = units(ctl)
    assert 'only goalies' in api.lines_set('G:0', skaters[0])['error']
    assert 'only in goal' in api.lines_set('F:0', goalies[0])['error']
    assert 'scratched' in api.lines_set('PP1:0', scratched[0])['error']
    other = ctl.session.roster.team(1)['players'][0]['id']
    assert 'not on this team' in api.lines_set('F:0', other)['error'] and 'error' in api.lines_set('F:99', skaters[0])
    assert 'error' in api.lines_slot('nothing') and 'error' in api.lines_page('nothing') and 'error' in api.lines_apply()
    assert units(ctl) == before and not ctl.parts['lines'].held
    api.lines_slot('G:0')
    fit = {p['id'] for p in view(ctl)['players'] if p['fits']}
    assert fit and fit <= {p['id'] for p in ctl.session.roster.lines(MTL)['players'] if p['group'] == 'G'}
    api.lines_set('G:0', before['G'][1])
    api.lines_apply()
    assert units(ctl)['G'] == before['G'][::-1]


@real
def test_letters_are_limited(app):
    ctl, api = app
    api.rail_team(MTL)
    api.lines_page('letters')
    was = letters(ctl)
    worn = [w for w in was if was[w]]
    plain = [p['id'] for p in view(ctl)['players'] if not p['letter']]
    assert len(worn) == 3
    assert 'already' in api.lines_letter(plain[0], 'A')['error']
    assert 'skater' in api.lines_letter(people(ctl)[1][0], 'A')['error'] and 'error' in api.lines_letter(plain[0], 'X')
    old = next(w for w in worn if was[w] == 'C')
    alternate = next(w for w in worn if was[w] == 'A')
    api.lines_letter(alternate, 'C')
    api.lines_letter(old, 'A')                          # they trade letters
    assert letters(ctl) == was
    api.lines_apply()
    assert letters(ctl) == {**was, alternate: 'C', old: 'A'}
    api.lines_letter(plain[0], 'C')
    api.lines_apply()
    now = letters(ctl)
    assert now == {**was, alternate: '', old: 'A', plain[0]: 'C'} and list(now.values()).count('C') == 1
    api.lines_undo()
    assert letters(ctl) == was and not ctl.session.dirty


@real
def test_a_draft_waits_over_teams_tabs_and_save(app):
    ctl, api = app
    api.rail_team(MTL)
    new, before = people(ctl)[2][0], units(ctl)
    api.lines_set('F:0', new)
    api.rail_team(AHL)
    api.tab('strategy')
    api.tab('lines')
    assert not view(ctl)['touched'] and ctl.parts['lines'].drafts() == 'Lines not applied yet: MTL.'
    api.save()
    assert 'Apply your changes first' in ctl.status['text'] and units(ctl) == before
    api.rail_team(MTL)
    assert view(ctl)['touched'] and view(ctl)['units'][0]['slots'][0]['player']['id'] == new
    api.lines_undo()
    assert not view(ctl)['touched'] and not ctl.session.dirty


@real
def test_a_roster_change_under_a_draft(app):
    ctl, api = app
    api.rail_team(MTL)
    new = people(ctl)[2][0]
    api.lines_set('F:0', new)
    d1 = units(ctl)['D'][0]
    ctl.edit(lambda r: r.edit_player(d1, {'number': r.player(d1)['free_numbers'][0]}), team=MTL)
    assert view(ctl)['touched']                         # it still fits
    ctl.edit(lambda r: r.release(new), team=MTL)
    assert not view(ctl)['touched'] and 'dropped' in ctl.status['text']


@real
def test_take_back_when_other_edits_came_after(app):
    ctl, api = app
    api.rail_team(MTL)
    before, was = units(ctl), letters(ctl)
    captain = next(w for w in before['F'][1:] if not was[w])
    api.lines_set('F:0', people(ctl)[2][0])
    api.lines_set('SO:0', next(w for w in before['D'] if w not in before['SO']))
    api.lines_letter(captain, 'C')
    api.lines_apply()
    assert view(ctl)['mine'] and units(ctl) != before
    number = ctl.session.roster.player(captain)['free_numbers'][0]
    ctl.edit(lambda r: r.edit_player(captain, {'number': number}), team=MTL, tab='roster')
    api.lines_undo()
    assert units(ctl) == before and letters(ctl) == was and not view(ctl)['can_undo']
    assert next(p for p in ctl.session.roster.team(MTL)['players'] if p['id'] == captain)['number'] == number


@real
@pytest.mark.parametrize('team', [MTL, AHL, 108, 348])
def test_dealing(app, team):
    ctl, api = app
    api.rail_team(team)
    before = units(ctl, team)
    scratched = people(ctl, team)[2]
    if scratched:
        api.lines_set('F:0', scratched[0])
    for page in ('pp', 'pk', '4v4', '3v3', 'extra', 'shootout'):
        api.lines_page(page)
        assert api.lines_deal() == {'ok': True}
        draft, _letters = ctl.parts['lines'].draft(team)
        assert all(w in L.dressed_of(draft) for row in draft.values() for w in row)
        assert all(len(set(row)) == len(row) for row in draft.values())
    api.lines_page('even')
    api.lines_deal()
    api.answer(ctl.shell.question()['id'], 'deal')
    draft, _letters = ctl.parts['lines'].draft(team)
    assert draft == ctl.session.roster.auto_lines(team)['units'] and units(ctl, team) == before
    if draft != before:
        assert api.lines_apply() == {'ok': True}
        assert units(ctl, team) == draft


@real
def test_broken_lines_are_explained_and_repaired(two_builds, monkeypatch):
    ctl, api = open_app(two_builds, monkeypatch, 'RosterCustom0')
    broken = {t['number']: t for key in ('nhl', 'ahl', 'ohl', 'whl') for t in ctl.session.roster.check_lines_health(key)}
    if not broken:
        pytest.skip('this RosterCustom0 has no broken lines')
    for team, said in broken.items():
        api.rail_team(team)
        v = view(ctl)
        assert v['broken']['problems'] == said['problems'] and v['broken']['can_repair'] == said['repair']
        assert v['shown'] == ctl.session.roster.lines(team)['readable']
        row = next(r for r in ctl.rail.view()['rows'] if r['id'] == team)
        assert row['number']['tone'] == 'caution'
        if not said['repair']:
            assert v['broken']['reason'] and 'error' in api.lines_repair()
            continue
        assert v['broken']['steps'] and api.lines_repair() == {'ok': True}
        assert view(ctl)['broken'] is None and view(ctl)['shown']
        api.lines_undo()
        assert view(ctl)['broken'] == v['broken']


@real
def test_free_agents_have_none(app):
    ctl, api = app
    api.rail_league('free')
    assert view(ctl)['why'].startswith('Free agents have no lines')
    assert 'error' in api.lines_set('F:0', 1) and 'error' in api.lines_fill()


@real
def test_daily_faceoff(app, monkeypatch):
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).parent / 'core24'))
    monkeypatch.delitem(sys.modules, 'conftest', raising=False)
    from test_update import FakeWeb

    from nhl24_core import sources
    ctl, api = app
    web = FakeWeb(ctl.session.roster)
    monkeypatch.setattr(sources, '_get', web.get)
    monkeypatch.setattr(sources.time, 'sleep', lambda s: None)
    api.rail_team(MTL)
    before = units(ctl)
    page = web.pages['MTL']                             # the site has the first two centres the other way round
    page[1], page[4] = (page[4][0], *page[1][1:]), (page[1][0], *page[4][1:])
    ctl.parts['rosterupdate'].check()                   # what Patch compared must survive
    settle(ctl)
    differences = len(ctl.parts['rosterupdate'].plan['changes'])
    web.asked.clear()
    api.lines_fill()
    settle(ctl)
    assert not any('/teams/' in u and 'montreal' not in u for u in web.asked)
    q = ctl.shell.question()
    assert 'Daily Faceoff' in q['title'] and 'spots change' in q['lines'][0] and units(ctl) == before
    assert ctl.session.roster._update[1] == ctl.parts['rosterupdate'].options()
    api.answer(q['id'], 'fill')
    settle(ctl)
    now = units(ctl)
    assert (now['F'][1], now['F'][4]) == (before['F'][4], before['F'][1]) and ctl.status['tone'] == 'good'
    assert len(ctl.parts['rosterupdate'].plan['changes']) == differences - 1
    assert [e['tab'] for e in ctl.session.pending()] == ['lines']
    api.lines_fill()
    settle(ctl)
    assert 'already' in ctl.status['text'] and ctl.shell.question() is None
    api.lines_undo()
    assert units(ctl) == before and not ctl.session.dirty
    web.broken['line-combinations'] = b'<html>'         # the site changed, and no saved copy is left
    for f in pathlib.Path(sources.cache_dir()).rglob('*'):
        if f.is_file():
            f.unlink()
    api.lines_fill()
    settle(ctl)
    assert 'no lines for' in ctl.status['text'] and ctl.shell.question() is None and units(ctl) == before
    api.rail_team(AHL)
    assert not view(ctl)['can_fill'] and 'NHL clubs only' in api.lines_fill()['error']
