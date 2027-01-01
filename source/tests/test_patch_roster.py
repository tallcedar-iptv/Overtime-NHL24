"""The Patch tab's Roster update card on a made-up roster: Check, the ticks, Apply as one step, Undo, Save and what can go
wrong. Nothing reaches the internet; nhl24_core's own update is tested in tests/core24."""
import json
import pathlib
import re
import threading
import time

import nhl24_core as core
import pytest

import fake_core
from overtime_roster.app import rosterupdate_ctl
from overtime_roster.window import main as app_main

SWITCHES = [{'key': k, 'label': k.title(), 'note': 'n', 'default': True, 'source': 'NHL.com'}
            for k in ('moves', 'create', 'releases', 'numbers', 'letters', 'lines', 'ahl', 'ahl_create')]
SWITCHES.append({'key': 'ratings', 'label': 'Ratings Model', 'note': 'n', 'default': False, 'source': 'MoneyPuck.com'})
RATINGS = [
    {'id': 11, 'name': 'Full Season', 'team': 'ANA', 'team_name': 'Anaheim', 'position': 'C', 'league': 'NHL',
     'type': 'Playmaker', 'overall': 84, 'new_overall': 86, 'confidence': 'high', 'reason': '', 'status': 'change',
     'groups': {'shoot': 85, 'puck': 85, 'sense': 85, 'skate': 85, 'physical': 80, 'defense': 80},
     'attrs': [{'key': 'wristshotAccuracy', 'label': 'Wrist Shot Accuracy', 'old': 82, 'new': 86}]},
    {'id': 12, 'name': 'Thin Season', 'team': 'WPG', 'team_name': 'Winnipeg', 'position': 'C', 'league': 'NHL',
     'type': 'Playmaker', 'overall': 80, 'new_overall': 80, 'confidence': 'low',
     'reason': 'few games played; prior rating kept', 'status': 'same', 'groups': {}, 'attrs': []},
    {'id': 13, 'name': 'No Season', 'team': 'WPG', 'team_name': 'Winnipeg', 'position': 'C', 'league': 'AHL',
     'type': 'Playmaker', 'overall': 70, 'new_overall': 70, 'confidence': 'skipped',
     'reason': 'no AHL statistics found for this player; prior rating kept', 'status': 'skipped', 'groups': {}, 'attrs': []},
]
RATING_COUNTS = {'high': 1, 'medium': 0, 'low': 1, 'skipped': 1, 'changed': 1, 'nhl': 2, 'ahl': 1,
                 'modeled': 3, 'nhl_ahl': 3, 'outside': 4, 'total': 7}


class Web:
    """What the update's downloads do in a test."""

    def __init__(self):
        self.downloads, self.problem, self.error, self.gate, self.at = 0, '', None, None, None
        self.options, self.thread = None, None
        self.raw_calls, self.raw_replans, self.raw_downloads = [], 0, 0
        self.raw_error = None


class Roster(fake_core.Roster):
    """fake_core's roster: its number is 100 in today's NHL; every step up is one change of the update."""
    web = None
    _world = object()

    def _edit(self, kind, work, hand=None):
        msg, lines, ids = work(self._world)
        self.n += 1
        edit = {'id': self.n, 'kind': kind, 'message': msg, 'changes': lines, 'players': ids, 'when': '', 'by': 1}
        self.value += 1
        self.done.append(edit)
        self.undone = []
        return {**edit, 'changed': True, 'edit_id': self.n}

    def _changes(self):
        hand = [e for e in self.done if e['kind'] == 'player']
        rows = [{'key': f'move:{n}', 'switch': 'moves', 'kind': 'move', 'id': n, 'name': f'Player {n}', 'position': 'C',
                 'team': 'ANA' if n % 2 else 'WPG', 'text': 'Boston -> Anaheim', 'reason': ''} for n in range(self.value, 10)]
        mine = [{**rows[0], 'key': 'letter:1', 'reason': 'You moved him'}] if hand and rows else []
        return rows, mine

    def preview_update(self, options=None, refresh=True, teams=None, progress=None, bases=None, cache=None, today=None,
                       used=None):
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
            counts['ratings_total'] = 7
            counts['ratings_outside'] = 4
        return {'options': options, 'sources': [{'key': 'nhl', 'name': 'NHL.com rosters', 'as_of': '2026-12-19 09:00',
                                                 'saved': bool(w.problem), 'problem': w.problem if refresh else ''}],
                'changes': rows, 'conflicts': mine,
                'notes': ['4 players outside the model scope (ECHL, European, junior, legacy, free agents) left unchanged.']
                if ratings else [], 'counts': counts, 'ratings': ratings,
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

    def undo(self):
        return super().undo()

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
    monkeypatch.setattr(core.prospect_rights, 'gather', offline)
    _host, ctl, api = app_main.build(reopen=False)
    api.rosters_open('RosterCustom0')
    settle(ctl)
    return ctl, api, fake


def offline(*_a, **_k):
    raise core.SyncError('NHL.com could not be read.')


from jobwait import settle  # noqa: E402,F401  (waits for the job threads, not only for busy)


def view(ctl, name='rosterupdate'):
    return ctl.host.sources[name]()


def run(ctl, call, *args):
    reply = call(*args)
    settle(ctl)
    return reply


def test_without_a_roster_it_says_so(two_builds, web):
    _host, ctl, api = app_main.build(reopen=False)
    assert view(ctl)['roster'] is None and view(ctl, 'rosterupdate_list') == {'open': False}
    assert api.rosterupdate_check() == {'error': 'Pick a roster in Settings first.'}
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


def test_update_and_save_after_a_failed_save_asks_and_then_saves(app):
    ctl, api, fake = app
    fake.fail = core.SaveError('NHL 24 saved this roster after it was opened here.', 'changed')
    run(ctl, api.rosterupdate_run)
    assert view(ctl, 'question')['title'] == 'NHL 24 changed this roster'
    assert ctl.session.roster.value == 10 and fake.disk['RosterCustom0'] != 10 and view(ctl)['waiting']
    api.answer(view(ctl, 'question')['id'], 'back')
    fake.fail = None
    run(ctl, api.rosterupdate_run)          # nothing new to put in, but the update made before is written
    assert fake.disk['RosterCustom0'] == 10 and not view(ctl)['waiting'] and 'saved' in ctl.status['text'].lower()


def test_update_and_save_can_take_a_conflict_alone(app, web):
    """Update & save applies a hand-edit conflict when it is the only thing ticked."""
    ctl, api, fake = app
    ctl.edit(lambda r: r.add(1))
    run(ctl, api.rosterupdate_check)
    api.rosterupdate_club('ANA', False)
    api.rosterupdate_club('WPG', False)
    api.rosterupdate_take('letter:1', True)
    assert view(ctl)['chosen'] == 1
    run(ctl, api.rosterupdate_run)
    assert ctl.session.roster.value == 3 and fake.disk['RosterCustom0'] == 3
    assert view(ctl)['now']['updated_count'] == 1 and 'saved' in ctl.status['text'].lower()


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
    assert not next(w for w in view(ctl)['switches'] if w['key'] == 'ahl_create')['locked']
    run(ctl, api.rosterupdate_option, 'ahl', False)
    assert next(w for w in view(ctl)['switches'] if w['key'] == 'ahl_create')['locked']
    run(ctl, api.rosterupdate_option, 'ahl', True)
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
    assert s['plan']['rating_counts'] == RATING_COUNTS
    rows = s['plan']['ratings']
    assert [(r['name'], r['confidence'], r['overall'], r['new_overall'], r['on']) for r in rows] == [
        ('Full Season', 'high', 84, 86, True), ('Thin Season', 'low', 80, 80, True), ('No Season', 'skipped', 70, 70, True)]
    assert rows[0]['attrs'] == [{'key': 'wristshotAccuracy', 'label': 'Wrist Shot Accuracy', 'old': 82, 'new': 86}]
    assert [r['league'] for r in rows] == ['NHL', 'NHL', 'AHL']
    assert rows[0]['groups'] == RATINGS[0]['groups'] and rows[0]['status'] == 'change'
    assert rows[2]['status'] == 'skipped' and rows[2]['league'] == 'AHL' and rows[2]['notes'] == []
    assert [r['reason'] for r in rows[1:]] == ['few games played; prior rating kept',
                                               'no AHL statistics found for this player; prior rating kept']
    assert view(ctl, 'rosterupdate_ratings')['open'] is False
    api.rosterupdate_ratings(True)
    v = view(ctl, 'rosterupdate_ratings')
    assert v['open'] and v['counts'] == RATING_COUNTS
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
    """Roster update takes raw updates only; Roster + ratings adds the raw-stat Ratings Model."""
    ctl, api, _fake = app
    s = view(ctl)
    assert s['mode'] == {'ratings': False}
    assert 'feed' not in s
    assert 'ratings' not in [w['key'] for w in s['switches']]      # the mode picks it, not the parts list
    run(ctl, api.rosterupdate_check)
    assert view(ctl)['plan']['ratings'] == [] and view(ctl)['mode']['ratings'] is False
    run(ctl, api.rosterupdate_option, 'ratings', True)
    s = view(ctl)
    assert s['mode']['ratings'] is True and s['plan'] is None and web.downloads == 1   # no fetch on a mode change
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert s['plan']['rating_counts']['changed'] == 1
    assert s['chosen'] == 9                                     # rating changes are not one of the ticked moves
    run(ctl, api.rosterupdate_option, 'ratings', False)
    assert view(ctl)['plan'] is None and view(ctl)['mode']['ratings'] is False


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
    assert 'bases' not in ctl.prefs.get('rosterupdate', {})
    assert part._load_bases_file() == {}                    # nothing is kept of an update that may be thrown away
    run(ctl, api.save)
    bases = part._load_bases_file().get(place)
    assert bases['11']['start'] == 84 and bases['11']['written'] == 86 and bases['11']['league'] == 'NHL'
    assert bases['11']['prior_g'] == RATINGS[0]['groups']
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


# --- only two modes; no ratings-file picker or feed anywhere ------------------------------------------------
def test_only_two_modes_and_no_ratings_file_feed(app):
    ctl, api, _fake = app
    assert 'ci' not in rosterupdate_ctl.RosterUpdateCtl.CALLS.values()
    assert not any('ci' in k or 'feed' in k for k in rosterupdate_ctl.RosterUpdateCtl.SLICES)
    assert not any('ci' in k or 'feed' in k for k in rosterupdate_ctl.RosterUpdateCtl.CALLS)
    assert api.rosterupdate_mode('ci') == {'error': 'There is no such mode.'}
    s = view(ctl)
    assert s['mode'] == {'ratings': False} and 'feed' not in s
    src = pathlib.Path(rosterupdate_ctl.__file__).read_text(encoding='utf-8')
    for bad in ('ratings.json', 'Ratings file', 'ratings file', 'rosterupdate_ci', 'rosterupdate_feed', 'cifeed',
                'preview_ratings_feed', 'load_ratings_feed'):
        assert bad not in src, bad
    js = ''.join(p.read_text(encoding='utf-8') for p in sorted((pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs').glob('patch*.js')))
    for bad in ('CiFeed', 'CiRow', 'rosterupdate_ci', 'ratings.json', 'ratings file', 'Ratings file', 'rosterupdate_feed'):
        assert bad not in js, bad
    assert "value: 'ci'" not in js
    assert 'Ratings Model (MoneyPuck.com + NHL Edge + NHL.com + AHL stats)' in js
    assert 'Centre Ice' not in js
    assert 'other leagues unchanged' in js and 'roster players evaluated' in js
    assert 'groupsText' in js and 'gp-rgroups' in js
    css = (pathlib.Path(__file__).parents[1] / 'overtime_roster' / 'web' / 'css' / 'tabs' / 'patch.css').read_text(
        encoding='utf-8')
    for bad in ('.gp-ci', 'gp-ci-', 'Centre Ice ratings file', 'ratings file', 'attribute-based rating refresh'):
        assert bad not in css, bad
    assert '.gp-rgroups' in css


def test_ratings_mode_check_apply_save_up_to_date_without_extra_network(app, web):
    ctl, api, fake = app
    assert web.downloads == 0
    run(ctl, api.rosterupdate_mode, 'ratings')
    s = view(ctl)
    assert s['mode'] == {'ratings': True} and web.downloads == 0       # tab show/mode change never downloads
    run(ctl, api.rosterupdate_check)
    assert web.downloads == 1 and web.options['ratings'] is True
    s = view(ctl)
    assert s['plan']['rating_counts']['changed'] == 1
    assert s['plan']['rating_counts']['nhl'] == 2 and s['plan']['rating_counts']['ahl'] == 1
    assert s['plan']['rating_counts']['modeled'] == 3 and s['plan']['rating_counts']['outside'] == 4
    assert s['plan']['rating_counts']['total'] == 7
    assert s['plan']['ratings'][0]['league'] == 'NHL'
    run(ctl, api.rosterupdate_apply)
    assert ctl.session.roster.value == 10 and ctl.session.dirty
    run(ctl, api.rosterupdate_undo)
    assert ctl.session.roster.value == 1
    run(ctl, api.rosterupdate_apply)
    run(ctl, api.save)
    run(ctl, api.rosterupdate_check)
    assert web.downloads == 2
    s = view(ctl)
    assert s['plan']['rating_counts']['changed'] == 0
    assert s['state']['tone'] == 'good' and 'up to date' in s['state']['text']


def test_an_old_ci_mode_pref_becomes_roster_plus_ratings_and_feed_prefs_are_dropped(two_builds, monkeypatch):
    """Old settings left by the removed third mode are migrated to Roster + ratings; feed/ratings-file keys are gone."""
    from overtime_roster.app import settings
    assert settings.save({'rosterupdate': {'mode': 'ci', 'options': {'moves': False, 'ratings': False},
                                            'feed': 'C:/old/ratings.json', 'ratings_file': 'C:/old/ratings.json'}})
    _host, ctl, api = app_main.build(reopen=False)
    prefs = ctl.prefs['rosterupdate']
    assert prefs['mode'] == 'ratings' and prefs['options']['ratings'] is True
    assert 'feed' not in prefs and 'ratings_file' not in prefs
    assert view(ctl)['mode'] == {'ratings': True}
    assert view(ctl)['switches'] and not any(w['key'] == 'ratings' for w in view(ctl)['switches'])
    assert api.rosterupdate_mode('ci') == {'error': 'There is no such mode.'}


def test_prospect_update_card_off_by_default_check_apply_and_undo(app, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, fake = app
    view = ctl.host.sources['prospectupdate']()
    assert view['enabled'] is False and view['changes'] == [] and view['can']['check'] is False
    assert api.prospectupdate_check() == {'error': 'Switch on the prospects update first.'}
    api.prospectupdate_toggle(True)
    view = ctl.host.sources['prospectupdate']()
    assert view['enabled'] is True and view['can']['check'] is True
    plan = {'dataset_id': 'overtime-nhl24-prospects-2027', 'as_of': '2026-12-23', 'source': 'seed',
            'target_year': 2027, 'counts': {'add': 1, 'update': 0, 'same': 0, 'skip': 1},
            'changes': [{'key': 'prospect:test-2009', 'action': 'add', 'name': 'Test Prospect', 'position': 'C',
                         'team': 'Saginaw', 'text': 'New: F overall 62'}],
            'skipped': [{'prospect_id': 'skip-2009', 'name': 'No DOB', 'reason': 'missing exact birth date'}]}
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', lambda world, csv_folder=None, **_k: plan)
    reply = api.prospectupdate_check()
    assert reply == {'ok': True}
    settle(ctl)
    view = ctl.host.sources['prospectupdate']()
    assert view['checked'] is True and view['counts']['add'] == 1 and len(view['changes']) == 1
    assert view['skipped'][0]['name'] == 'No DOB' and view['can']['apply'] is True
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply',
                        lambda world, p: {'added': [123], 'updated': [], 'failed': [], 'ids': [123]})
    assert api.prospectupdate_apply() == {'ok': True}
    settle(ctl)
    view = ctl.host.sources['prospectupdate']()
    assert view['can']['undo'] is True and view['checked'] is False
    assert ctl.session.dirty is True
    api.prospectupdate_undo()
    settle(ctl)
    assert ctl.session.dirty is False
    assert ctl.host.sources['prospectupdate']()['can']['undo'] is False


# --- one update is enough --------------------------------------------------------------------------
def test_after_an_update_the_one_step_button_has_nothing_to_do(app, web):
    ctl, api, fake = app
    assert view(ctl)['done'] == ''
    run(ctl, api.rosterupdate_run)
    text = view(ctl)['done']
    assert re.fullmatch(r'Roster updated at \d\d:\d\d\.', text), text
    run(ctl, api.rosterupdate_check)                            # still nothing: it stays off
    assert view(ctl)['done'] == text
    ctl.edit(lambda r: r.add(1))                                # an edit opens it again
    assert view(ctl)['done'] == ''
    run(ctl, api.edits_undo)
    run(ctl, api.rosters_open, 'RosterCustom1')                 # and so does another roster
    assert view(ctl)['done'] == ''


def test_a_check_that_finds_something_new_opens_the_button_again(app, web):
    ctl, api, fake = app
    run(ctl, api.rosterupdate_run)
    ctl.session.roster.value -= 1                               # the NHL moved on: one more difference
    run(ctl, api.rosterupdate_check)
    s = view(ctl)
    assert s['done'] == '' and s['chosen'] == 1


def test_the_button_says_what_it_waits_for(app, web):
    ctl, api, fake = app
    run(ctl, api.rosterupdate_check)
    assert view(ctl)['done'] == ''
    run(ctl, api.rosterupdate_apply)
    assert view(ctl)['done'] == 'Press Save to keep the update.'
    run(ctl, api.rosterupdate_undo)
    assert view(ctl)['done'] == ''
    api.rosterupdate_club('ANA', False)
    api.rosterupdate_club('WPG', False)
    assert view(ctl)['done'] == ''                              # unticked rows are still to do


def test_what_an_update_left_out_stays_unticked(app, web):
    ctl, api, fake = app
    run(ctl, api.rosterupdate_check)
    api.rosterupdate_club('WPG', False)
    real = type(ctl.session.roster).apply_update

    def partial(self, skip=(), take=(), progress=None):         # the made-up roster takes all: put the rest back
        out = real(self, skip, take, progress)
        self.value = 6
        return out
    type(ctl.session.roster).apply_update = partial
    try:
        run(ctl, api.rosterupdate_apply)
    finally:
        type(ctl.session.roster).apply_update = real
    s = view(ctl)
    assert s['plan']['total'] == 4 and s['chosen'] == 0


def test_rating_anchors_are_kept_only_for_an_update_that_is_saved(app, web):
    ctl, api, fake = app
    part = ctl.parts['rosterupdate']
    api.rosterupdate_mode('ratings')
    run(ctl, api.rosterupdate_check)
    run(ctl, api.rosterupdate_apply)
    assert part._bases(ctl.session)['11']['written'] == 86 and part._all_bases() == {}
    run(ctl, api.rosterupdate_undo)
    assert part._bases(ctl.session) == {}                       # taken back: as if it was never written
    fake.ratings_applied = False
    run(ctl, api.rosterupdate_check)
    run(ctl, api.rosterupdate_apply)
    run(ctl, api.save)
    view(ctl)
    place = part._place(ctl.session)
    assert part._all_bases()[place]['11']['written'] == 86
    part._bases_cache = None
    assert part._all_bases()[place]['11']['start'] == 84       # in the file


def bar(ctl, monkeypatch):
    """Every share the Help bar shows from now on."""
    shown, say = [], ctl.say

    def record(text, tone='info', progress=None, amount=None):
        if progress is not None and progress >= 0:
            shown.append(progress)
        say(text, tone, progress, amount)
    monkeypatch.setattr(ctl, 'say', record)
    return shown


def test_the_bar_of_check_and_of_update_and_save_only_moves_forward(app, web, monkeypatch):
    ctl, api, _fake = app
    shown = bar(ctl, monkeypatch)
    run(ctl, api.rosterupdate_check)
    assert shown[0] == 0 and shown == sorted(shown) and shown[-1] >= .9
    shown.clear()
    run(ctl, api.rosterupdate_run)
    assert shown[0] == 0 and shown == sorted(shown) and .95 < shown[-1] <= 1


def test_the_patch_tab_keeps_its_notes_short():
    """Yellow is for problems only, and no line under a button is a paragraph (those are behind the ? buttons)."""
    js = ''.join(p.read_text(encoding='utf-8') for p in sorted((pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs').glob('patch*.js')))
    notes = re.findall(r'<\$\{Note\}([^>]*)>(.*?)<//>', js)
    assert len(notes) >= 8
    for _props, text in notes:
        assert len(re.sub(r'<[^>]+>|\$\{[^}]*\}', '', text)) <= 90, text


def test_up_to_date_is_not_said_of_a_comparison_the_roster_has_moved_past(app, web):
    """An edit made while the Patch tab is open (Franchise ages, prospects, Undo) leaves the last comparison behind:
    the card no longer says in green that the update is already applied."""
    ctl, api, fake = app
    run(ctl, api.rosterupdate_run)
    assert view(ctl)['state']['tone'] == 'good'
    ctl.edit(lambda r: r.add(1))
    s = view(ctl)
    assert s['plan']['old'] and s['done'] == ''
    assert s['state']['tone'] != 'good' and 'already applied' not in s['state']['text'], s['state']
    assert 'Press Update' in s['state']['text']
