"""Opening a roster, editing it, the Save bar and the rail, on fake_core's Roster (docs/CORE24.md's interface)."""
import time

import nhl24_core as core
import pytest

from fake_core import Fake
from overtime_roster.window import main as app_main


@pytest.fixture
def fake(monkeypatch):
    return Fake().install(monkeypatch)


@pytest.fixture
def app(two_builds, fake):
    _host, ctl, api = app_main.build(reopen=False)
    return ctl, api


def settle(ctl):
    """Wait until no job runs, also one started by the end of another."""
    end = time.monotonic() + 5
    calm = 0
    while calm < 4 and time.monotonic() < end:
        time.sleep(.005)
        calm = 0 if ctl.busy else calm + 1
    assert not ctl.busy


def opened(ctl, api, slot='RosterCustom0'):
    api.rosters_open(slot)
    settle(ctl)
    assert ctl.session.slot == slot


def view(ctl, name):
    return ctl.host.sources[name]()


def answer(ctl, api, what):
    q = view(ctl, 'question')
    assert what in [b['answer'] for b in q['buttons']]
    api.answer(q['id'], what)
    settle(ctl)


def test_before_a_roster_is_open_everything_says_so(app):
    ctl, api = app
    assert view(ctl, 'rail')['status'] == 'Pick a roster in Setup first.' and not view(ctl, 'rail')['loaded']
    assert view(ctl, 'save')['roster'] is None and not view(ctl, 'save')['button']['enabled']
    for tab in ('roster', 'lines', 'strategy'):
        assert view(ctl, tab)['team'] is None and view(ctl, tab)['why'] == 'Pick a roster in Setup first.'
    assert ctl.edit(lambda r: r.add(1)) == {'error': 'Pick a roster in Setup first.'}
    assert api.save() == {'error': 'Pick a roster in Setup first.'}
    assert [r['name'] for r in view(ctl, 'rosters')['rows']] == ['Custom Roster 1', 'Custom Roster 2']


def test_opening_starts_the_rail_on_the_first_club(app):
    ctl, api = app
    opened(ctl, api)
    rail = view(ctl, 'rail')
    assert [(r['code'], r['name'], r['sel'], r['number']['text']) for r in rail['rows']] == [
        ('ANA', 'Anaheim Ducks', True, '23'), ('WPG', 'Winnipeg Jets', False, '23')]
    assert rail['rows'][0]['colours'] == ['#E2621B', '#B39658']
    assert [x['label'] for x in rail['leagues']] == ['NHL', 'AHL', 'Free agents']
    assert [r['open'] for r in view(ctl, 'rosters')['rows']] == [True, False]
    api.rail_step(1)
    assert ctl.team == 2
    api.rail_step(1)                                        # the end of the list
    assert ctl.team == 2
    api.rail_league('ahl')
    assert ctl.team == 40 and view(ctl, 'rail')['rows'][0]['code'] == 'BEL'
    api.rail_league('free')
    assert ctl.team == 0 and view(ctl, 'lines')['team']['code'] == 'FA'
    api.rail_team(1)
    assert (ctl.league, ctl.team) == ('nhl', 1)
    api.rail_league('ahl')
    api.rail_league('nhl')
    assert ctl.team == 1                                    # each league keeps its pick


def test_an_edit_shows_in_the_save_bar_and_the_rail_and_undo_takes_it_back(app):
    ctl, api = app
    opened(ctl, api)
    api.tab('lines')
    assert ctl.edit(lambda r: r.add(2), team=1)['changed']
    api.edits_open(True)
    bar = view(ctl, 'save')
    assert bar['edits_count'] == 1 and bar['button'] == {'text': 'Save', 'enabled': True} and bar['can_undo']
    assert [(e['tab'], e['code'], e['label']) for e in bar['edits']] == [('Lines', 'ANA', 'Up by 2')]
    assert [r['dirty'] for r in view(ctl, 'rail')['rows']] == [True, False]
    assert ctl.status['text'] == 'Up by 2'
    assert api.edits_undo() == {'ok': True}
    assert view(ctl, 'save')['edits_count'] == 0 and view(ctl, 'save')['can_redo']
    assert 'error' in api.edits_undo()
    assert api.edits_redo() == {'ok': True} and view(ctl, 'save')['edits_count'] == 1


def test_a_refused_edit_changes_nothing_and_says_why(app):
    ctl, api = app
    opened(ctl, api)
    assert ctl.edit(lambda r: r.add(-1)) == {'error': 'It cannot go down.'}
    assert ctl.status == {'text': 'It cannot go down.', 'tone': 'bad', 'progress': None}
    assert not ctl.edit(lambda r: r.add(0))['changed'] and view(ctl, 'save')['edits_count'] == 0


def test_no_edit_while_a_job_runs_except_the_jobs_own(app):
    ctl, api = app
    opened(ctl, api)
    with ctl.working('Reading NHL.com...'):
        assert 'Reading NHL.com' in ctl.edit(lambda r: r.add(1))['error']
        assert ctl.edit(lambda r: r.add(1), in_job=True)['changed']
        assert 'Reading NHL.com' in api.save()['error']
        assert 'Reading NHL.com' in api.setup_build('hajdeo')['error']


def test_save_writes_over_the_open_roster_and_only_then(app, fake):
    ctl, api = app
    opened(ctl, api)
    assert 'Nothing to save' in api.save()['error'] and fake.saves == []
    ctl.edit(lambda r: r.add(2), team=1)
    assert fake.disk['RosterCustom0'] == 1
    api.save()
    settle(ctl)
    assert fake.disk['RosterCustom0'] == 3 and fake.saves == [('RosterCustom0', None, False)]
    bar = view(ctl, 'save')
    assert bar['edits_count'] == 0 and not bar['can_undo'] and ctl.status['text'] == 'Saved Custom Roster 1.'
    ctl.session.undo()                                      # a saved edit taken back counts as one to save
    assert [(e['message'], e['undone']) for e in ctl.session.pending()] == [('Up by 2', True)]


def test_save_as_new_leaves_the_open_roster_alone(app, fake):
    ctl, api = app
    opened(ctl, api)
    ctl.edit(lambda r: r.add(2))
    api.save_mode('new')
    assert 'Type a name' in api.save()['error']
    api.save_name('  My   season ')
    api.save()
    settle(ctl)
    assert fake.saves == [('RosterCustom2', 'My season', False)] and fake.disk['RosterCustom0'] == 1
    bar = view(ctl, 'save')
    assert bar['roster'] == {'id': 'RosterCustom2', 'name': 'My season'} and bar['mode'] == 'update'
    assert [r['open'] for r in view(ctl, 'rosters')['rows']] == [False, False, True]
    assert ctl.prefs['rosters'] == {'hilals': 'RosterCustom2'}


def _error(code, text):
    err = core.SaveError(text)
    err.code = code
    return err


def test_a_roster_the_game_saved_meanwhile_is_asked_about(app, fake):
    ctl, api = app
    opened(ctl, api)
    ctl.edit(lambda r: r.add(2))
    fake.fail = _error('changed', 'changed')
    api.save()
    settle(ctl)
    assert fake.saves == [] and view(ctl, 'question')['title'] == 'NHL 24 changed this roster'
    answer(ctl, api, 'save')
    assert fake.saves == [('RosterCustom0', None, True)]


def test_a_save_that_failed_says_so_and_keeps_the_edits(app, fake):
    ctl, api = app
    opened(ctl, api)
    ctl.edit(lambda r: r.add(2))
    fake.fail = _error('game_running', 'Close NHL 24 first.')
    api.save()
    settle(ctl)
    assert ctl.status == {'text': 'Close NHL 24 first.', 'tone': 'bad', 'progress': None}
    assert view(ctl, 'question')['lines'] == ['Close NHL 24 first.'] and view(ctl, 'save')['edits_count'] == 1


def test_unsaved_edits_are_asked_about_before_they_are_lost(app, fake):
    ctl, api = app
    opened(ctl, api)
    ctl.edit(lambda r: r.add(2))
    api.rosters_open('RosterCustom1')
    answer(ctl, api, 'cancel')
    assert ctl.session.slot == 'RosterCustom0'
    api.rosters_open('RosterCustom1')
    answer(ctl, api, 'save')                                # saves, then opens
    assert fake.disk['RosterCustom0'] == 3 and ctl.session.slot == 'RosterCustom1'
    ctl.edit(lambda r: r.add(2))
    api.setup_build('hajdeo')
    answer(ctl, api, 'lose')
    assert fake.disk['RosterCustom1'] == 5 and ctl.builds.current.id == 'hajdeo' and ctl.session is None


def test_each_build_opens_its_own_last_roster(two_builds, fake):
    _host, ctl, api = app_main.build()
    opened(ctl, api, 'RosterCustom1')
    api.setup_build('hajdeo')
    settle(ctl)
    assert ctl.session is None                              # nothing was ever open there
    api.setup_build('hilals')
    settle(ctl)
    assert ctl.session.slot == 'RosterCustom1' and ctl.session.build_id == 'hilals'
    _host, again, _api = app_main.build()
    settle(again)
    assert again.session.slot == 'RosterCustom1'


def test_typed_but_not_applied_changes_are_asked_about(app, fake, monkeypatch):
    ctl, api = app
    opened(ctl, api)
    ctl.edit(lambda r: r.add(2))
    monkeypatch.setattr(ctl.parts['lines'], 'drafts', lambda: 'Lines of ANA')
    api.save()
    assert view(ctl, 'question')['lines'][0] == 'Lines of ANA' and fake.saves == []
    answer(ctl, api, 'save')
    assert fake.saves == [('RosterCustom0', None, False)]
