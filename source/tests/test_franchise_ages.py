"""The Franchise ages card and real ages on a moved roster, through the page's own calls. The tests on a real save need
OT24_TEST_SAVES (a folder with a copied RosterCustom0, copied again here); the others need no roster."""

import os
import pathlib
import shutil
import sys

import pytest

import nhl24_core as core
from nhl24_core import players, prospect_update, sources, timeshift
from overtime_roster.app import ages_ctl, sheets_xlsx as xlsx
from overtime_roster.window import main as app_main

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'core24'))
from test_roster_tab import App, real, SAVES, skater      # noqa: E402

SHIFT = 3
MCDAVID = '1997-01-13'


@pytest.fixture(autouse=True)
def this_season(monkeypatch):
    monkeypatch.setattr(timeshift, 'default_offset', lambda today=None: SHIFT)


# --- the calendar --------------------------------------------------------------------------------------------------------
def test_a_roster_on_real_dates_is_left_as_it_is():
    cal = ages_ctl.Calendar('real', 0, {1: 0, 2: 4})
    assert cal.real(2, '2000-05-05') == '2000-05-05' and cal.stored(None, '2000-05-05') == '2000-05-05'


def test_a_moved_roster_shows_and_takes_real_dates():
    cal = ages_ctl.Calendar('moved', 3, {1: 3, 2: 0, 3: 6})
    assert cal.real(1, '1994-01-13') == MCDAVID and cal.stored(1, MCDAVID) == '1994-01-13'
    assert cal.real(9, '2001-06-01') == '2004-06-01' and cal.stored(None, '2004-06-01') == '2001-06-01'
    assert cal.real(2, '2008-03-03') == '2008-03-03'        # written with a real date after the move
    assert cal.real(3, '1994-01-13') == MCDAVID             # a well-known player whose year was retyped
    assert cal.span() == ('1903-01-01', '2023-12-31')


def test_a_mixed_roster_reads_each_known_player_on_its_own():
    cal = ages_ctl.Calendar('mixed', 3, {1: 0})
    assert cal.years(1) == 0 and cal.years(2) == 3


def test_a_stand_in_without_birth_dates_is_taken_as_real():
    assert ages_ctl.measure(object()).state == 'real'


def test_without_a_roster_the_card_is_closed(two_builds):
    host, ctl, api = app_main.build(reopen=False)
    assert host.sources['ages']() == {'open': False, 'busy': False}
    assert api.ages_check()['error'] and api.ages_apply()['error'] and api.ages_back()['error']


# --- a real roster -------------------------------------------------------------------------------------------------------
@pytest.fixture
def app(two_builds, monkeypatch, tmp_path):
    from nhl24_core import slots
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), savedata / 'RosterCustom0')
    _make_movable(savedata, tmp_path / 'first-backups')
    return App(savedata)


def _make_movable(savedata, backups):
    """The game's roster has a few players born around 1900, whose moved date the save cannot hold, so the engine refuses
    the whole move. Their dates are pushed up in this copy; nothing to do when the engine handles them itself."""
    r = core.open_slot(str(savedata), 'RosterCustom0')
    blocked = timeshift.plan(r._world, SHIFT, refs=timeshift.default_references())['blocked']
    if not blocked:
        return

    def work(world):
        for x in blocked:
            players.set_birth(world, x['id'], '1910' + x['before'][4:])
        return 'test', [], [x['id'] for x in blocked]
    r._edit('test', work)
    r.save(backups=str(backups))


def find(app, first, last):
    w = app.roster._world
    return max((p for p in w.named() if (w.first(p), w.last(p)) == (first, last)), key=lambda p: w.overall(p) or 0)


def stored(app, w):
    return players.birth(app.roster._world, w)


def births(app):
    return {w: stored(app, w) for w in app.roster._world.named()}


def answer(app, what='go'):
    app.api.answer(app.view('question')['id'], what)
    app.settle()


def check(app):
    app.api.ages_check()
    app.settle()
    return app.view('ages')


def move(app):
    check(app)
    app.api.ages_apply()
    answer(app)


def card(app, w):
    app.api.roster_show(None, w)
    return app.view('roster')['card']


def row(app, w):
    team = app.roster.player(w)['team']
    app.api.roster_show(team, w)
    return next(r for r in app.api.roster_rows()['rows'] if r[0] == w)


def disk(app):
    return (app.savedata / 'RosterCustom0' / 'DATA').read_bytes()


@real
def test_check_is_a_dry_run(app):
    before, on_disk = app.bytes(), disk(app)
    view = check(app)
    r = view['report']
    assert view['calendar'] == 'real' and 'Real birth dates' in view['text']
    assert r['move'] > 8000 and r['young_after'] < r['young_now'] and not r['blocked']
    mc = next(x for x in r['samples'] if x['name'] == 'Connor McDavid')
    assert (mc['before'], mc['after']) == (26, 29) and mc['real'] == players.age(MCDAVID)
    assert view['can'] == {'check': True, 'apply': True, 'back': False}
    assert app.bytes() == before and disk(app) == on_disk and app.edits == 0


@real
def test_apply_asks_first_is_one_step_and_saves_nothing(app):
    w = find(app, 'Connor', 'McDavid')
    was, on_disk, before = row(app, w), disk(app), app.bytes()
    check(app)
    app.api.ages_apply()
    assert app.view('question')['title'] == 'Move the birth dates for Franchise?' and app.edits == 0
    answer(app, 'no')
    assert app.edits == 0 and app.bytes() == before
    app.api.ages_apply()
    answer(app)
    view = app.view('ages')
    assert app.edits == 1 and disk(app) == on_disk
    assert view['calendar'] == 'moved' and view['report'] is None
    assert view['can'] == {'check': True, 'apply': False, 'back': True}
    assert stored(app, w) == '1994-01-13'
    # the app goes on showing the real age and birth date
    assert row(app, w)[5] == was[5] == players.age(MCDAVID)
    c = card(app, w)
    assert c['values']['birth'] == MCDAVID and c['sub'].startswith(f'{players.age(MCDAVID)} years')
    app.api.edits_open(True)
    assert 'Franchise ages: birth dates of' in app.view('save')['edits'][0]['label']
    assert app.ctl.parts['ages'].calendar().offset == SHIFT
    after = app.bytes()
    app.api.edits_undo()
    assert app.bytes() == before and app.view('ages')['calendar'] == 'real' and row(app, w)[5] == was[5]
    app.api.edits_redo()
    assert app.bytes() == after and app.view('ages')['calendar'] == 'moved' and row(app, w)[5] == was[5]


@real
def test_back_puts_the_real_dates_back(app):
    start = births(app)
    move(app)
    app.api.ages_back()
    assert app.view('question')['title'] == 'Go back to real birth dates?' and app.edits == 1
    answer(app)
    assert app.edits == 2 and app.view('ages')['calendar'] == 'real'
    changed = {w for w, born in births(app).items() if born != start[w]}
    assert all(start[w].endswith('02-29') for w in changed)       # 28 February is what a move leaves of the 29th
    app.api.edits_undo()
    assert app.view('ages')['calendar'] == 'moved'


@real
def test_a_typed_birth_date_is_the_real_one(app):
    move(app)
    w = find(app, 'Connor', 'McDavid')
    card(app, w)
    assert not app.api.roster_apply(w, {'birth': MCDAVID}).get('applied')       # as it is
    reply = app.api.roster_apply(w, {'birth': '1996-02-10'})
    assert reply['applied'] and stored(app, w) == '1993-02-10'
    assert card(app, w)['values']['birth'] == '1996-02-10'
    assert '1997-01-13 -> 1996-02-10' in app.roster.edits()[0]['message']
    app.api.roster_undo(w)                                                      # the newest edit
    assert stored(app, w) == '1994-01-13' and card(app, w)['values']['birth'] == MCDAVID


@real
def test_undo_my_edit_after_another_edit_sets_the_real_date_again(app):
    move(app)
    w, other = skater(app), skater(app, at=1)
    real_born, was = card(app, w)['values']['birth'], stored(app, w)
    app.api.roster_apply(w, {'birth': '1999-03-04'})
    app.api.roster_apply(other, {'speed': '61'})
    app.api.roster_undo(w)
    assert stored(app, w) == was and card(app, w)['values']['birth'] == real_born


@real
def test_a_birth_date_the_save_cannot_hold_is_refused(app):
    move(app)
    w = skater(app)
    before = app.bytes()
    reply = app.api.roster_apply(w, {'birth': '1902-01-01'})
    assert not reply['applied'] and '1903-01-01' in reply['problems'][0]['text'] and app.bytes() == before


@real
def test_a_new_player_is_given_the_real_date(app):
    move(app)
    assert app.api.newplayer_options()['birth']['high'] == '2023-12-31'
    made = app.api.newplayer_make({'first': 'Young', 'last': 'Tester', 'position': 'C', 'birth': '2008-05-01',
                                   'overall': '60', 'team': 0})
    w = made['id']
    assert stored(app, w) == '2005-05-01' and card(app, w)['values']['birth'] == '2008-05-01'
    p = app.roster.player(w)
    assert p['potential'] == players.potential(players.POTENTIAL_VALUE[players.usual_potential(players.age('2008-05-01'))])
    assert app.ctl.parts['ages'].calendar().offset == SHIFT


@real
def test_the_spreadsheet_has_real_ages_and_birth_dates(app, tmp_path):
    move(app)
    w = find(app, 'Connor', 'McDavid')
    out = tmp_path / 'out'
    out.mkdir()
    app.api.sheets_export(str(out))
    app.settle()
    path = next(out.glob('*.xlsx'))
    table = xlsx.read(path.read_bytes())['Skaters']
    head = table[0]
    mine = next(r for r in table[1:] if str(r[0]) == str(w))
    assert mine[head.index('Born')] == MCDAVID and int(mine[head.index('Age')]) == players.age(MCDAVID)
    app.api.sheets_import_path(str(path))
    app.settle()
    seen = app.view('sheets')
    assert seen['changes_count'] == 0 and not any('birth date' in n for n in seen['notes'])
    rows = [list(r) for r in table]
    next(r for r in rows[1:] if str(r[0]) == str(w))[head.index('Born')] = '1990-01-01'
    other = out / 'changed.xlsx'
    with open(other, 'wb') as f:
        xlsx.write(f, [('Skaters', rows)])
    app.api.sheets_import_path(str(other))
    app.settle()
    assert any('1 row has another birth date' in n for n in app.view('sheets')['notes'])


@real
def test_prospects_on_a_moved_roster_add_nobody_twice(app):
    move(app)
    app.api.prospectupdate_toggle(True)
    app.api.prospectupdate_check()
    app.settle()
    first = app.view('prospectupdate')
    assert first['checked'] and not first['problem']
    app.api.prospectupdate_apply()
    app.settle()
    assert app.edits == 2 and app.view('ages')['calendar'] == 'moved'
    app.api.prospectupdate_check()
    app.settle()
    again = app.view('prospectupdate')
    assert again['counts']['add'] == 0 and again['counts']['update'] == 0
    w = app.roster._world
    seen = [(w.first(p), w.last(p), stored(app, p)) for p in w.named()]
    dataset = timeshift.references()
    names = {(r['first'], r['last']) for r in dataset if r['source'] == 'prospect'}
    mine = [(a, b) for a, b, _born in seen if (a, b) in names]
    assert len(mine) - len(set(mine)) <= 2                          # namesakes the seed itself has
    app.api.edits_undo()
    assert app.view('ages')['calendar'] == 'moved'


@real
def test_the_roster_update_sees_a_moved_roster_as_the_same_one(app, monkeypatch):
    from test_update import FakeWeb
    web = FakeWeb(app.roster)                                       # today's NHL, made from the roster on real dates
    monkeypatch.setattr(sources, '_get', web.get)
    monkeypatch.setattr(sources.time, 'sleep', lambda s: None)

    def plan():
        app.api.rosterupdate_check()
        app.settle()
        view = app.view('rosterupdate')['plan']
        assert view, app.view('rosterupdate')['state']
        return view['total'], len(view['conflicts'])
    on_real = plan()
    move(app)
    assert app.view('rosterupdate')['plan']['old']
    assert plan() == on_real
    assert app.view('ages')['calendar'] == 'moved'


@real
def test_the_calendar_is_measured_once_for_each_state(app, monkeypatch):
    calls = []
    detect = timeshift.detect
    monkeypatch.setattr(timeshift, 'detect', lambda *a: calls.append(1) or detect(*a))
    app.ctl.parts['ages']._measured = (None, None, None)
    for _ in range(3):
        app.api.roster_rows()
        app.view('roster')
        app.view('ages')
    assert len(calls) == 1
    app.api.roster_apply(skater(app), {'speed': '61'})
    app.api.roster_rows()
    app.view('ages')
    assert len(calls) == 2
    app.api.edits_undo()
    app.view('ages')
    assert len(calls) == 3


def old_prospects_run(app, most=None):
    """Prospects added with real birth dates on top of a moved roster, as an old-style run would."""
    plan = prospect_update.preview(app.roster._world)
    if most:
        plan['changes'] = [c for c in plan['changes'] if c['action'] == 'add'][:most]
    app.ctl.edit(lambda r: r._edit('test', lambda world: ('old run', [], prospect_update.apply(world, plan)['ids'])))


@real
def test_additions_that_outvote_the_nhl_players_stop_the_move(app):
    move(app)
    old_prospects_run(app)
    view = app.view('ages')
    assert view['calendar'] == 'conflict' and view['can'] == {'check': False, 'apply': False, 'back': False}
    assert app.api.ages_back()['error']
    app.api.ages_check()
    app.settle()
    assert app.view('ages')['report'] is None and app.edits == 2
    w = find(app, 'Connor', 'McDavid')
    assert card(app, w)['values']['birth'] == MCDAVID


@real
def test_a_mixed_roster_is_put_on_one_calendar(app):
    move(app)
    old_prospects_run(app, most=20)
    view = app.view('ages')
    assert view['calendar'] == 'mixed' and view['can']['back']
    r = check(app)['report']
    assert any('some are moved' in w for w in r['warnings']) and r['move']
    app.api.ages_apply()
    answer(app)
    assert app.view('ages')['calendar'] == 'moved'
    assert check(app)['report']['move'] == 0


@real
def test_a_plan_the_save_cannot_hold_is_told_and_not_applied(app, monkeypatch):
    plan = timeshift.plan

    def blocked(*a, **k):
        out = plan(*a, **k)
        out['blocked'] = [{'id': 1, 'name': 'Old Timer', 'field': 'birth', 'before': '1901-01-01', 'after': None,
                           'reason': ''}]
        return out
    monkeypatch.setattr(timeshift, 'plan', blocked)
    view = check(app)
    assert not view['can']['apply'] and 'Old Timer (born 1901-01-01)' in view['report']['warnings'][0]
    assert 'Old Timer' in app.api.ages_apply()['error'] and app.edits == 0


@real
def test_an_edit_between_the_question_and_the_answer_moves_nothing(app):
    check(app)
    app.api.ages_apply()
    app.api.roster_show(None, skater(app))
    app.api.roster_apply(skater(app), {'speed': '61'})
    answer(app)
    assert app.edits == 1 and app.view('ages')['calendar'] == 'real'
