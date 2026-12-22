"""The Patch tab's Roster update card on a made-up roster: Check, the ticks, Apply as one step, Undo, Save and what can go
wrong. Nothing reaches the internet; nhl24_core's own update is tested in tests/core24."""
import threading
import time

import nhl24_core as core
import pytest

import fake_core
from overtime_roster.app import rosterupdate_ctl
from overtime_roster.window import main as app_main

SWITCHES = [{'key': k, 'label': k.title(), 'note': 'n', 'default': k not in ('ahl', 'ahl_create'), 'source': 'NHL.com'}
            for k in ('moves', 'create', 'releases', 'numbers', 'letters', 'lines', 'ahl', 'ahl_create')]
SWITCHES.append({'key': 'ratings', 'label': 'Rating refresh', 'note': 'n', 'default': False, 'source': 'NHL.com'})
RATINGS = [
    {'id': 11, 'name': 'Full Season', 'team': 'ANA', 'team_name': 'Anaheim', 'position': 'C', 'type': 'Playmaker',
     'bucket': 'C-PLY', 'overall': 84, 'new_overall': 86, 'confidence': 'high', 'reason': '',
     'attrs': [{'key': 'wristshotAccuracy', 'label': 'Wrist Shot Accuracy', 'old': 82, 'new': 86}]},
    {'id': 12, 'name': 'Thin Season', 'team': 'WPG', 'team_name': 'Winnipeg', 'position': 'C', 'type': 'Playmaker',
     'bucket': 'C-PLY', 'overall': 80, 'new_overall': 80, 'confidence': 'low', 'reason': 'only 40 games in the seasons used',
     'attrs': []},
    {'id': 13, 'name': 'No Season', 'team': 'WPG', 'team_name': 'Winnipeg', 'position': 'C', 'type': 'Playmaker',
     'bucket': 'C-PLY', 'overall': 70, 'new_overall': 70, 'confidence': 'skipped', 'reason': 'fewer than 2 seasons of enough NHL games',
     'attrs': []},
]


class Web:
    """What the update's downloads do in a test."""

    def __init__(self):
        self.downloads, self.problem, self.error, self.gate, self.at = 0, '', None, None, None
        self.options, self.thread = None, None


class Roster(fake_core.Roster):
    """fake_core's roster: its number is 100 in today's NHL; every step up is one change of the update."""
    web = None

    def _changes(self):
        hand = [e for e in self.done if e['kind'] == 'player']
        rows = [{'key': f'move:{n}', 'switch': 'moves', 'kind': 'move', 'id': n, 'name': f'Player {n}', 'position': 'C',
                 'team': 'ANA' if n % 2 else 'WPG', 'text': 'Boston -> Anaheim', 'reason': ''} for n in range(self.value, 10)]
        mine = [{**rows[0], 'key': 'letter:1', 'reason': 'You moved him'}] if hand and rows else []
        return rows, mine

    def preview_update(self, options=None, refresh=True, teams=None, progress=None, bases=None):
        w = self.web
        w.options = options
        if refresh:
            w.downloads += 1
            w.at = threading.current_thread()
            for n in range(5):
                if w.gate:
                    w.gate(n)
                progress('NHL.com rosters', n, 5)
            if w.error:
                raise w.error
        self.planned = True
        rows, mine = self._changes() if options['moves'] else ([], [])
        if options.get('ratings') and not getattr(self.fake, 'ratings_applied', False):
            ratings = RATINGS
        elif options.get('ratings'):            # already applied: every player matches his rating
            ratings = [{**r, 'new_overall': r['overall'], 'attrs': []} for r in RATINGS]
        else:
            ratings = []
        self.rating_rows = ratings
        counts = {'moves': len(rows)}
        if ratings:
            counts['ratings'] = sum(1 for r in ratings if r['attrs'])
        return {'options': options, 'sources': [{'key': 'nhl', 'name': 'NHL.com rosters', 'as_of': '2026-12-19 09:00',
                                                 'saved': bool(w.problem), 'problem': w.problem if refresh else ''}],
                'changes': rows, 'conflicts': mine, 'notes': [], 'counts': counts, 'ratings': ratings,
                'teams': [{'code': c, 'name': n, 'game': 20, 'real': 20, 'matching': 20 - len(rows), 'after': 20}
                          for c, n in (('ANA', 'Anaheim'), ('WPG', 'Winnipeg'))]}

    def apply_update(self, skip=(), take=(), progress=None):
        rows, mine = self._changes()
        n = sum(r['key'] not in skip for r in rows) + sum(r['key'] in take for r in mine)
        made = self.add(n)
        if n:
            made['kind'] = self.done[-1]['kind'] = 'update'
        done = {'moves': n} if n else {}
        hit = sum(1 for r in getattr(self, 'rating_rows', []) if r['attrs'] and f"rating:{r['id']}" not in skip)
        if hit:
            done['ratings'] = hit
            self.fake.ratings_applied = True
        return {**made, 'message': f"Updated to today's NHL: {n} changes.", 'done': done, 'failed': []}


@pytest.fixture
def web(monkeypatch):
    made = Web()
    monkeypatch.setattr(Roster, 'web', made)
    return made


@pytest.fixture
def app(two_builds, web, monkeypatch):
    fake = fake_core.Fake().install(monkeypatch)
    monkeypatch.setattr(core, 'open_slot', lambda savedata, slot: Roster(fake, savedata, slot))
    monkeypatch.setattr(core, 'open_folder', lambda folder: Roster(fake, folder, 'RosterCustom0'))
    monkeypatch.setattr(core, 'update_options', lambda: SWITCHES)
    _host, ctl, api = app_main.build(reopen=False)
    api.rosters_open('RosterCustom0')
    settle(ctl)
    return ctl, api, fake


def settle(ctl):
    end, calm = time.monotonic() + 5, 0
    while calm < 4 and time.monotonic() < end:
        time.sleep(.005)
        calm = 0 if ctl.busy else calm + 1
    assert not ctl.busy


def view(ctl, name='rosterupdate'):
    return ctl.host.sources[name]()


def run(ctl, call, *args):
    reply = call(*args)
    settle(ctl)
    return reply


def test_without_a_roster_it_says_so(two_builds, web):
    _host, ctl, api = app_main.build(reopen=False)
    assert view(ctl)['roster'] is None and view(ctl, 'rosterupdate_list') == {'open': False}
    assert api.rosterupdate_check() == {'error': 'Pick a roster in Setup first.'}
    assert 'error' in api.rosterupdate_apply() and 'error' in api.rosterupdate_undo() and web.downloads == 0


def test_check_apply_undo_apply_save_and_open_again(app, web):
    ctl, api, fake = app
    assert web.downloads == 0 and view(ctl)['plan'] is None and view(ctl, 'patch')['next'] == 'check'
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert web.downloads == 1 and s['chosen'] == 9 and s['now']['left']['total'] == 9 and not ctl.session.dirty
    assert [(c['code'], c['total']) for c in s['plan']['clubs']] == [('ANA', 5), ('WPG', 4)]
    assert view(ctl, 'patch')['next'] == 'apply'
    run(ctl, api.rosterupdate_apply)
    s = view(ctl)
    assert ctl.session.roster.value == 10 and view(ctl, 'save')['edits_count'] == 1 and s['waiting'] and s['can_undo']
    assert s['now']['left']['total'] == 0 and s['now']['updated'] == '' and fake.saves == []
    assert view(ctl, 'patch')['next'] == ''                             # Enter never saves
    run(ctl, api.rosterupdate_undo)
    assert ctl.session.roster.value == 1 and view(ctl)['plan']['total'] == 9 and not view(ctl)['waiting']
    run(ctl, api.rosterupdate_apply)
    run(ctl, api.save)
    s = view(ctl)
    assert fake.disk['RosterCustom0'] == 10 and s['now']['updated'].startswith('today') and s['now']['updated_count'] == 9
    assert not s['can_undo'] and s['unsaved'] == 0 and s['state']['tone'] == 'good'
    run(ctl, api.rosters_open, 'RosterCustom1')
    assert view(ctl)['now']['updated'] == '' and view(ctl)['plan'] is None      # the other roster was not updated
    run(ctl, api.rosters_open, 'RosterCustom0')
    assert view(ctl)['now']['updated'].startswith('today') and web.downloads == 1


def test_update_and_save_does_check_apply_and_save_in_one_step(app, web):
    ctl, api, fake = app
    run(ctl, api.rosterupdate_run)
    s = view(ctl)
    assert web.downloads == 1
    assert ctl.session.roster.value == 10 and fake.disk['RosterCustom0'] == 10
    assert s['now']['updated'].startswith('today') and s['now']['updated_count'] == 9
    assert s['unsaved'] == 0 and s['state']['tone'] == 'good' and not s['can_undo']
    assert 'saved' in ctl.status['text'].lower()
    # a second one-click run finds nothing to change and saves nothing
    run(ctl, api.rosterupdate_run)
    assert web.downloads == 2 and ctl.session.roster.value == 10
    assert 'already' in ctl.status['text']


def test_an_update_taken_back_and_saved_is_not_called_updated(app):
    ctl, api, fake = app
    run(ctl, api.rosterupdate_check)
    run(ctl, api.rosterupdate_apply)
    run(ctl, api.save)
    assert view(ctl)['now']['updated']
    with ctl.lock:
        ctl.session.undo()
    run(ctl, api.save)
    assert fake.disk['RosterCustom0'] == 1 and view(ctl)['now']['updated'] == ''


def test_clubs_and_single_changes_can_be_left_out(app):
    ctl, api, _fake = app
    run(ctl, api.rosterupdate_check)
    api.rosterupdate_club('WPG', False)
    api.rosterupdate_list('ANA')
    rows = view(ctl, 'rosterupdate_list')['rows']
    assert len(rows) == 5 and all(r['on'] for r in rows)
    api.rosterupdate_pick(rows[0]['key'], False)
    s = view(ctl)
    assert s['chosen'] == 4 and [(c['code'], c['on']) for c in s['plan']['clubs']] == [('ANA', 4), ('WPG', 0)]
    run(ctl, api.rosterupdate_apply)
    assert ctl.session.roster.value == 5
    api.rosterupdate_list(None)
    assert view(ctl, 'rosterupdate_list') == {'open': False}


def test_what_the_player_did_by_hand_is_only_changed_when_ticked(app, web):
    ctl, api, _fake = app
    ctl.edit(lambda r: r.add(1))
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert s['chosen'] == 8 and [c['on'] for c in s['plan']['conflicts']] == [False]
    api.rosterupdate_take('letter:1', True)
    assert view(ctl)['chosen'] == 9
    run(ctl, api.rosterupdate_apply)
    assert ctl.session.roster.value == 11


def test_a_switch_is_remembered_and_compares_again_without_a_download(app, web):
    ctl, api, _fake = app
    run(ctl, api.rosterupdate_check)
    run(ctl, api.rosterupdate_option, 'moves', False)
    assert view(ctl)['plan']['total'] == 0 and web.downloads == 1 and web.options['moves'] is False
    assert not next(w for w in view(ctl)['switches'] if w['key'] == 'moves')['on']
    assert next(w for w in view(ctl)['switches'] if w['key'] == 'ahl_create')['locked']
    _host, again, _api = app_main.build(reopen=False)
    assert again.parts['rosterupdate'].options()['moves'] is False
    assert 'error' in api.rosterupdate_option('nonsense', True)


def test_edits_made_after_the_check_are_compared_again_when_the_tab_shows(app, web):
    ctl, api, _fake = app
    run(ctl, api.rosterupdate_check)
    ctl.edit(lambda r: r.add(3))
    assert view(ctl)['plan']['old'] and view(ctl)['now']['left']['old']
    api.tab('roster')
    run(ctl, api.tab, 'patch')
    assert view(ctl)['plan']['total'] == 6 and not view(ctl)['plan']['old'] and web.downloads == 1


def test_cancel_changes_nothing(app, web):
    ctl, api, _fake = app
    web.gate = lambda n: api.rosterupdate_cancel() if n == 2 else None
    run(ctl, api.rosterupdate_check)
    assert ctl.status['text'] == 'Cancelled. Nothing was changed.' and view(ctl)['plan'] is None
    web.gate = None
    run(ctl, api.rosterupdate_check)
    assert view(ctl)['plan']['total'] == 9


def test_the_window_stays_alive_during_the_download(app, web):
    ctl, api, _fake = app
    here, go = threading.Event(), threading.Event()

    def gate(n):
        here.set()
        go.wait(5)
    web.gate = gate
    api.rosterupdate_check()
    assert here.wait(5)
    assert ctl.lock.acquire(timeout=1)          # another thread holds nothing while it waits for the internet
    ctl.lock.release()
    s = view(ctl)
    assert s['run'] == {'kind': 'check', 'can_cancel': True} and s['state']['tone'] == 'info'
    assert 'Wait for this' in api.rosterupdate_apply()['error'] or 'Check first' in api.rosterupdate_apply()['error']
    go.set()
    settle(ctl)


@pytest.mark.parametrize('code, text', [('network', rosterupdate_ctl.PLAIN['network']), ('format', rosterupdate_ctl.PLAIN['format'])])
def test_offline_and_a_changed_site_are_told_in_plain_words(app, web, code, text):
    ctl, api, _fake = app
    web.error = core.SyncError('Nothing. ([Errno 11001] getaddrinfo failed)', code)
    run(ctl, api.rosterupdate_check)
    assert ctl.status == {**ctl.status, 'text': text, 'tone': 'bad'} and view(ctl)['state'] == {'tone': 'bad', 'text': text}
    assert not ctl.session.dirty and not view(ctl)['run']
    web.error, web.problem = None, 'NHL.com did not answer ([Errno 11001] x).'
    run(ctl, api.rosterupdate_check)
    source = view(ctl)['plan']['sources'][0]
    assert source['saved'] and source['problem'] == 'NHL.com did not answer.' and view(ctl)['state']['tone'] == 'caution'


def test_an_update_the_core_refuses_leaves_the_roster_alone(app, monkeypatch):
    ctl, api, _fake = app
    run(ctl, api.rosterupdate_check)

    def refuse(self, skip=(), take=(), progress=None):
        raise core.EditError('The players table is full.')
    monkeypatch.setattr(Roster, 'apply_update', refuse)
    run(ctl, api.rosterupdate_apply)
    assert view(ctl)['state'] == {'tone': 'bad', 'text': 'The players table is full.'} and not ctl.session.dirty
    assert view(ctl, 'save')['edits_count'] == 0


def test_the_rating_refresh_preview_lists_every_player_and_can_be_unticked(app, web):
    """The preview shows old and new overall, the attributes and the confidence flag for each player looked at."""
    ctl, api, fake = app
    run(ctl, api.rosterupdate_option, 'ratings', True)
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert s['plan']['rating_counts'] == {'high': 1, 'low': 1, 'skipped': 1, 'changed': 1}
    rows = s['plan']['ratings']
    assert [(r['name'], r['confidence'], r['overall'], r['new_overall'], r['on']) for r in rows] == [
        ('Full Season', 'high', 84, 86, True), ('Thin Season', 'low', 80, 80, True), ('No Season', 'skipped', 70, 70, True)]
    assert rows[0]['attrs'] == [{'key': 'wristshotAccuracy', 'label': 'Wrist Shot Accuracy', 'old': 82, 'new': 86}]
    assert [r['reason'] for r in rows[1:]] == ['only 40 games in the seasons used',
                                               'fewer than 2 seasons of enough NHL games']
    assert view(ctl, 'rosterupdate_ratings')['open'] is False
    api.rosterupdate_ratings(True)
    v = view(ctl, 'rosterupdate_ratings')
    assert v['open'] and v['counts'] == {'high': 1, 'low': 1, 'skipped': 1, 'changed': 1}
    # changed players first, then low, then skipped
    assert [r['name'] for r in v['rows']] == ['Full Season', 'Thin Season', 'No Season']
    api.rosterupdate_pick('rating:11', False)
    assert view(ctl, 'rosterupdate_ratings')['rows'][0]['on'] is False
    assert view(ctl)['plan']['ratings'][0]['on'] is False
    api.rosterupdate_pick('rating:11', True)
    assert view(ctl, 'rosterupdate_ratings')['rows'][0]['on'] is True
    api.rosterupdate_ratings(False)
    assert view(ctl, 'rosterupdate_ratings')['open'] is False


def test_the_two_modes_choose_whether_ratings_are_part_of_the_patch(app, web):
    """Roster update takes raw updates only; Roster + ratings adds the attribute-based rating refresh."""
    ctl, api, _fake = app
    s = view(ctl)
    assert s['mode'] == {'ratings': False}
    assert 'ratings' not in [w['key'] for w in s['switches']]      # the mode picks it, not the parts list
    run(ctl, api.rosterupdate_check)
    assert view(ctl)['plan']['ratings'] == [] and view(ctl)['mode']['ratings'] is False
    run(ctl, api.rosterupdate_option, 'ratings', True)
    s = view(ctl)
    assert s['mode']['ratings'] is True and s['plan']['rating_counts']['changed'] == 1
    assert s['chosen'] == 9                                     # rating refresh is not one of the ticked moves
    run(ctl, api.rosterupdate_option, 'ratings', False)
    assert view(ctl)['plan']['ratings'] == []


def test_after_a_rating_update_the_next_check_says_already_applied_up_to_date(app, web):
    """Once the rating refresh is applied, the bases are kept and a later Check finds no rating changes, offering no
    Apply: the roster says it is up to date."""
    ctl, api, fake = app
    run(ctl, api.rosterupdate_option, 'ratings', True)
    run(ctl, api.rosterupdate_check)
    assert view(ctl)['plan']['rating_counts']['changed'] == 1
    run(ctl, api.rosterupdate_apply)
    part = ctl.parts['rosterupdate']
    assert part.applied['had_ratings'] is True
    place = part._place(ctl.session)
    bases = (ctl.prefs.get('rosterupdate', {}).get('bases') or {}).get(place)
    assert bases == {'11': [84, 86]}            # id 11: rating before the refresh, and what it wrote
    run(ctl, api.save)
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert s['plan']['total'] == 0 and s['plan']['rating_counts']['changed'] == 0
    assert 'up to date' in s['state']['text'] and 'already applied' in s['state']['text']
    assert s['state']['tone'] == 'good' and view(ctl, 'patch')['next'] == 'check'
    # raw moves appearing later are still found and applied, at zero rating changes
    with ctl.lock:
        ctl.session.roster.undo()               # the roster looks like it did before the moves
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert s['plan']['total'] == 9 and s['plan']['rating_counts']['changed'] == 0
    run(ctl, api.rosterupdate_apply)
    assert ctl.session.roster.value == 10 and part.applied['had_ratings'] is False
