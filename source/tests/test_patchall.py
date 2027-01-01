"""The Patch page's one engine (app/patchall_ctl.py) on a copy of a real roster, with made-up pages: every mix of Roster,
Ratings, Ages and Prospects, a failure at every step, Cancel, Undo, the targets and the choices it must respect.
Skipped without OT24_TEST_SAVES (a folder holding RosterCustom0); only copies are written, nothing reaches the internet."""
import hashlib
import itertools
import os
import pathlib
import pickle
import shutil
import sys

import nhl24_core as core
import pytest
from nhl24_core import centre_ice, players, prospect_update, slots, sources, timeshift
from nhl24_core.update import CODES

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'core24'))
from test_update import FakeWeb  # noqa: E402

from jobwait import settle  # noqa: E402
from overtime_roster.app import update_together  # noqa: E402
from overtime_roster.window import main as app_main  # noqa: E402

SAVES = os.environ.get('OT24_TEST_SAVES', '')
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(SAVES, 'RosterCustom0', 'DATA')),
                                reason='OT24_TEST_SAVES is not set')
STEPS = ('roster', 'ratings', 'ages', 'prospects')
MIXES = [list(m) for n in range(1, 5) for m in itertools.combinations(STEPS, n)]
MADE = {}


def tree(top):
    return {str(p.relative_to(top)): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in sorted(pathlib.Path(top).rglob('*')) if p.is_file() and p.name != '.overtime-lock'}


class App:
    def __init__(self, savedata, ctl, api, web):
        self.savedata, self.ctl, self.api, self.web = savedata, ctl, api, web

    def call(self, name, *args):
        reply = getattr(self.api, name)(*args)
        settle(self.ctl, 600)
        return reply

    def view(self):
        return self.ctl.host.sources['patchall']()

    def step(self, ident):
        return next(s for s in self.view()['steps'] if s['id'] == ident)

    @property
    def roster(self):
        return self.ctl.session.roster

    def db(self, slot):
        return bytes(core.open_slot(str(self.savedata), slot)._db)

    def state(self):
        """Everything a failed run must leave alone."""
        return (tree(self.savedata), self.ctl.session.slot, bytes(self.roster._db),
                [e['id'] for e in self.roster.edits()], self.ctl.prefs.get('patchall', {}).get('done'),
                self.ctl.prefs.get('rosterupdate', {}).get('done'))


def players_of(roster):
    """What a save holds of every player (the file's own check numbers differ from the open roster's bytes)."""
    w = roster._world
    return {p: (w.name(p), w.club(p), w.overall(p), w.bio(p, 'sVRt'), w.bio(p, 'YKzW')) for p in w.named()}, \
        {p: players.birth(w, p) for p in w.named()}


def said(step):
    return ' '.join(w['text'] for w in step['warnings'])


def names_in(step, words):
    return [n for w in step['warnings'] if words in w['text'] for n in w['names']]


def draft_pages(roster):
    """Who holds which drafted player, as NHL.com's pages would say it, made from the roster's own draft fields."""
    w, holders, picks = roster._world, [], {}
    for p in w.named():
        year, club, n = 1903 + w.bio(p, 'YKzW'), CODES.get(w.bio(p, 'dbBW'), ''), w.bio(p, 'tTfW')
        if 2019 <= year <= 2026 and club and 1 <= n <= 224:
            holders.append((w.name(p), club, False))
            picks.setdefault(year, []).append({'first': w.first(p), 'last': w.last(p), 'club': club, 'pick': (n - 1) % 32 + 1,
                                               'round': (n - 1) // 32 + 1, 'overall': n})
    return {'holders': holders, 'prospects': [], 'picks': picks, 'saved': None, 'notes': []}


def changed_pages(roster):
    """Today's pages made from the roster, with a few things different: two men on the move, two new numbers."""
    web = FakeWeb(roster)
    a, b = web.clubs['BOS'], web.clubs['ANA']
    forwards = [p for p in a if p['position'] in ('C', 'LW', 'RW')]
    b.append(forwards[0])
    a.remove(forwards[0])
    other = [p for p in b if p['position'] in ('C', 'LW', 'RW')][0]
    a.append(other)
    b.remove(other)
    taken = {p['number'] for p in web.clubs['TOR']}
    free = [n for n in range(98, 1, -1) if n not in taken]
    web.clubs['TOR'][0]['number'], web.clubs['TOR'][1]['number'] = free[0], free[1]
    return web


@pytest.fixture
def app(two_builds, tmp_path, monkeypatch):
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    for old in savedata.glob('RosterCustom*'):
        shutil.rmtree(old)
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), savedata / 'RosterCustom0')
    monkeypatch.setattr(slots, 'process_names', lambda: ['explorer.exe'])
    core.use_cache_dir(str(tmp_path / 'cache'))
    if 'web' not in MADE:
        first = core.open_slot(str(savedata), 'RosterCustom0')
        MADE['web'] = pickle.dumps((changed_pages(first), draft_pages(first)))
    web, rights = pickle.loads(MADE['web'])
    monkeypatch.setattr(sources, '_get', web.get)
    monkeypatch.setattr(sources.time, 'sleep', lambda s: None)
    monkeypatch.setattr(core.prospect_rights, 'gather', lambda *_a, **_k: rights)
    _host, ctl, api = app_main.build(reopen=False)
    api.rosters_open('RosterCustom0')
    settle(ctl, 60)
    return App(savedata, ctl, api, web)


def ok(app, *args):
    assert app.call('patchall_run', *args) == {'ok': True}
    assert app.view()['failed'] is None, app.view()['failed']
    return app.view()


def counts(view):
    return {s['id']: s['count'] for s in view['steps']}


@pytest.mark.parametrize('mix', MIXES, ids=['-'.join(m) for m in MIXES])
def test_every_mix_saves_once_and_a_second_check_finds_nothing(app, mix):
    first = app.db('RosterCustom0')
    before = tree(app.savedata / 'RosterCustom0')
    assert not app.view()['patched_before']
    assert app.call('patchall_check', mix) == {'ok': True}
    checked = counts(app.view())
    assert app.view()['failed'] is None and bytes(app.roster._db) == first and not app.ctl.session.dirty
    v = ok(app, mix)                                        # never patched: a missing target makes a new roster
    assert v['saved']['slot'] == 'RosterCustom1' and app.ctl.session.slot == 'RosterCustom1'
    assert tree(app.savedata / 'RosterCustom0') == before
    assert players_of(core.open_slot(str(app.savedata), 'RosterCustom1')) == players_of(app.roster)
    assert bytes(app.roster._db) != first and not app.ctl.session.dirty
    assert counts(v) == checked, (counts(v), checked)
    for s in v['steps']:
        assert s['status'] == ('done' if s['id'] in mix else 'skipped')
        assert s['count'] == len(s['rows']) and (s['count'] > 0) == (s['id'] in mix), (s['id'], s['count'])
    warned = said(next(s for s in v['steps'] if s['id'] == 'prospects'))
    assert ('Without Ages' in warned) == ('prospects' in mix and 'ages' not in mix)
    assert v['patched_before'] and v['can_undo']
    assert app.call('patchall_check', mix) == {'ok': True}
    again = app.view()
    assert again['failed'] is None and set(counts(again).values()) == {0}, \
        [(s['id'], s['count'], s['rows'][:5]) for s in again['steps']]


def test_ages_after_prospects_makes_the_prospects_again(app):
    ok(app, ['prospects'], {'new': 'First'})
    pp = app.ctl.parts['prospectupdate']
    moved = update_together.twin(app.roster)                # what moving the ages alone would leave to do
    app.ctl.parts['ages'].move_on(moved, timeshift.default_offset())
    left = pp.plan_for(moved._world, {})['plan']['counts']
    assert left['update'] > 0, left
    made = counts(app.view())['prospects']
    assert made and timeshift.default_offset() in app.ctl.parts['ages'].calendar().others.values()
    app.ctl.remember(patchall={})                           # as after the earlier version's card: only the roster tells
    v = ok(app, ['ages'], {'slot': app.ctl.session.slot})
    pros = next(s for s in v['steps'] if s['id'] == 'prospects')
    assert pros['status'] == 'done' and pros['count'] == left['add'] + left['update'] and 'made again' in said(pros)
    assert app.call('patchall_check', ['ages', 'prospects']) == {'ok': True}
    assert set(counts(app.view()).values()) == {0}, counts(app.view())


def raising(*_a, **_k):
    raise RuntimeError('broken here')


def break_step(app, monkeypatch, step):
    if step == 'roster':
        def get(url, *a, **k):
            if '/roster/BOS/' in url:
                raise OSError('no connection')
            return app.web.get(url, *a, **k)
        monkeypatch.setattr(sources, '_get', get)
    elif step == 'ratings':
        monkeypatch.setattr(centre_ice, 'plan_estimated', raising)
    elif step == 'ages':
        monkeypatch.setattr(timeshift, 'apply_to_roster', raising)
    elif step == 'prospects':
        monkeypatch.setattr(app.ctl.parts['prospectupdate'], 'edit_plan', raising)
    else:
        monkeypatch.setattr(slots, 'write_and_read', raising)


@pytest.mark.parametrize('step', [*STEPS, 'save'])
def test_a_failure_at_any_step_saves_nothing_and_names_it(app, monkeypatch, step):
    before = app.state()
    with monkeypatch.context() as broken:
        break_step(app, broken, step)
        assert app.call('patchall_run', list(STEPS)) == {'ok': True}
    v = app.view()
    assert v['failed']['step'] == step and v['failed']['why'] and v['saved'] is None, v['failed']
    assert app.state() == before and not app.ctl.session.dirty
    status = {s['id']: s['status'] for s in v['steps']}
    at = [*STEPS, 'save'].index(step)
    assert all(status[s] == ('done' if i < at else 'failed' if i == at else 'skipped') for i, s in enumerate(STEPS)), status
    assert 'nothing was saved' in app.ctl.status['text'] and v['running'] == ''


def test_ratings_that_the_model_skips_count_as_a_failure(app, monkeypatch):
    def odd(*_a, **_k):
        raise ValueError('odd')
    monkeypatch.setattr(centre_ice, 'plan_estimated', odd)
    before = app.state()
    assert app.call('patchall_run', ['ratings']) == {'ok': True}
    assert app.view()['failed']['step'] == 'ratings' and app.state() == before


@pytest.mark.parametrize('when', ['download', 'prospects'])
def test_cancel_changes_nothing(app, monkeypatch, when):
    patch = app.ctl.parts['patchall']
    if when == 'download':
        def get(url, *a, **k):
            patch.cancel()
            return app.web.get(url, *a, **k)
        monkeypatch.setattr(sources, '_get', get)
    else:
        pp = app.ctl.parts['prospectupdate']
        real = pp.plan_for

        def plan_for(*a, **k):
            patch.cancel()
            return real(*a, **k)
        monkeypatch.setattr(pp, 'plan_for', plan_for)
    before = app.state()
    assert app.call('patchall_run', list(STEPS)) == {'ok': True}
    v = app.view()
    assert v['cancelled'] and v['failed'] is None and v['saved'] is None and app.state() == before
    assert 'Cancelled' in app.ctl.status['text']


def test_the_game_running_refuses_the_save(app, monkeypatch):
    before = app.state()
    with monkeypatch.context() as running:
        running.setattr(slots, 'process_names', lambda: ['nhl24.exe'])
        assert 'error' in app.call('patchall_run', ['ages'])
    assert app.state() == before
    pp = app.ctl.parts['prospectupdate']                    # started while the steps were at work
    real = pp.edit_plan

    def start_the_game(*a, **k):
        monkeypatch.setattr(slots, 'process_names', lambda: ['nhl24.exe'])
        return real(*a, **k)
    monkeypatch.setattr(pp, 'edit_plan', start_the_game)
    assert app.call('patchall_run', ['ages', 'prospects']) == {'ok': True}
    assert app.view()['failed']['step'] == 'save' and app.state() == before


def test_a_patched_roster_needs_a_target_and_replacing_backs_up(app):
    ok(app, ['ages'], {'slot': 'RosterCustom0'})            # over the open one
    backups = lambda: list(pathlib.Path(os.environ['OT24_APP_DIR'], 'backups').rglob('DATA'))  # noqa: E731
    assert app.ctl.session.slot == 'RosterCustom0' and len(backups()) == 1
    before = app.state()
    reply = app.call('patchall_run', ['ratings'])
    assert 'patched before' in reply['error'] and app.state() == before
    assert 'error' in app.call('patchall_run', ['ratings'], {'slot': 'RosterCustom9'})
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), app.savedata / 'RosterCustom3')
    old = (app.savedata / 'RosterCustom3' / 'DATA').read_bytes()
    v = ok(app, ['ratings'], {'slot': 'RosterCustom3'})
    assert v['saved']['slot'] == 'RosterCustom3' and v['saved']['backup']
    assert old in [p.read_bytes() for p in backups()]
    assert players_of(core.open_slot(str(app.savedata), 'RosterCustom3')) == players_of(app.roster)
    assert app.view()['patched_before']


def test_undo_takes_the_whole_run_back(app):
    first = app.db('RosterCustom0')
    ok(app, list(STEPS), {'slot': 'RosterCustom0'})
    assert app.view()['can_undo']
    assert app.call('patchall_undo') == {'ok': True}
    assert bytes(app.roster._db) == first and app.ctl.session.dirty and not app.view()['can_undo']
    app.call('save')
    assert app.db('RosterCustom0') == first
    assert not app.view()['patched_before']                 # gone from the disk again, anchors and all
    ok(app, list(STEPS))
    assert app.call('patchall_check', list(STEPS)) == {'ok': True}
    assert set(counts(app.view()).values()) == {0}, counts(app.view())


def test_switches_picked_clubs_and_hand_changes_are_respected(app):
    player = app.roster.team('TOR')['players'][0]
    mine = next(n for n in range(2, 99) if n in app.roster.player(player['id'])['free_numbers']
                and n not in {p['number'] for p in app.web.clubs['TOR']})
    assert app.ctl.edit(lambda r: r.edit_player(player['id'], {'number': mine}))['changed']
    assert app.call('patchall_check', ['roster']) == {'ok': True}
    assert any(c['name'] == player['name'] for c in app.step('roster')['conflicts']), app.step('roster')['conflicts']
    app.call('rosterupdate_club', 'BOS', False)
    app.call('rosterupdate_option', 'lines', False)
    v = ok(app, ['roster'])
    rows = next(s for s in v['steps'] if s['id'] == 'roster')['rows']
    assert rows and not [r for r in rows if r['team'] == 'BOS' or 'spots change' in r['text']]
    assert app.roster.player(player['id'])['number'] == mine
    assert v['text'].startswith(f"Roster: {len(rows):,}\n")


# --- a few bad rows are warnings, never a reason to stop --------------------------------------------------------------
def set_dates(app, who, year=0, month=0, day=0):
    """Give players a stored birth date (year - 1900, month - 1, day - 1); all zero is the blank one."""
    def work(world):
        for p in who:
            for tag, value in (('qFnd', year), ('JKLp', month), ('Kswi', day)):
                world.set_bio(p, tag, value)
        return 'Test dates.', [], list(who)
    assert app.ctl.edit(lambda r: r._edit('test', work), in_job=True)['changed']


def born(app, p):
    return players.birth(app.roster._world, p)


def again_finds_nothing(app, steps=STEPS):
    assert app.call('patchall_check', list(steps)) == {'ok': True}
    v = app.view()
    assert v['failed'] is None and set(counts(v).values()) == {0}, \
        [(s['id'], s['count'], s['rows'][:5]) for s in v['steps']]


def test_some_players_without_a_birth_date(app):
    some = [p['id'] for code in ('TOR', 'MTL') for p in app.roster.team(code)['players'][:3]]
    names = {app.roster._world.name(p) for p in some}
    clubs = {p: app.roster._world.club(p) for p in some}
    set_dates(app, some)
    n = len(app.roster._world.named())
    v = ok(app, list(STEPS))
    w = app.roster._world
    ages = next(s for s in v['steps'] if s['id'] == 'ages')
    assert ages['status'] == 'done' and ages['count'] and names <= set(names_in(ages, 'no birth date'))
    assert [born(app, p) for p in some] == ['1900-01-01'] * len(some)
    assert {p: w.club(p) for p in some} == clubs
    assert not [x for x in list(w.named())[n:] if w.name(x) in names]            # nobody is made a second time
    assert v['warning_count'] and v['failed'] is None
    again_finds_nothing(app)


def test_every_birth_date_missing(app):
    everybody = list(app.roster._world.named())
    names = {app.roster._world.name(p) for p in everybody}
    set_dates(app, everybody)
    v = ok(app, list(STEPS))
    status = {s['id']: (s['status'], s['count']) for s in v['steps']}
    assert all(x[0] == 'done' for x in status.values()) and status['ages'][1] == 0, status
    ages = next(s for s in v['steps'] if s['id'] == 'ages')
    assert 'no birth date was moved' in said(ages) and len(names_in(ages, 'no birth date')) == len(everybody)
    w = app.roster._world
    assert all(born(app, p) == '1900-01-01' for p in everybody)
    assert not [p for p in w.named() if p not in set(everybody) and w.name(p) in names]
    again_finds_nothing(app)


def test_a_csv_row_without_a_birth_date_and_a_bad_one(app, tmp_path):
    from test_prospect_csv_app import _mine
    mine = tmp_path / 'mine'
    mine.mkdir()
    lines = _mine('prospects.csv').splitlines()
    head, forward = lines[0], lines[1]
    blank = forward.replace('my-forward-2009', 'my-blank-2009').replace('My Forward', 'No Birthday')
    blank = blank.replace('2009-03-14', '')
    bad = forward.replace('my-forward-2009', 'my-bad-2009').replace('My Forward', 'Bad Date')
    bad = bad.replace('2009-03-14', '2009-14-03')
    (mine / 'prospects.csv').write_text('\n'.join([*lines, blank, bad]) + '\n', encoding='utf-8')
    for name in ('season_stats.csv', 'rankings.csv', 'tournaments.csv'):
        (mine / name).write_text(_mine(name), encoding='utf-8')
    assert head.startswith('\ufeffprospect_id') or head.startswith('prospect_id')
    assert app.api.prospectupdate_csv(str(mine)) == {'ok': True}
    v = ok(app, ['prospects'])
    step = next(s for s in v['steps'] if s['id'] == 'prospects')
    assert step['status'] == 'done' and step['count']
    assert any('birth_date' in x for x in names_in(step, 'CSV folder'))
    assert 'No Birthday' in names_in(step, 'no birth date')
    assert any(r['name'] == 'My Forward' for r in step['rows'])
    again_finds_nothing(app, ['prospects'])
    shutil.rmtree(mine)                                     # gone: the app's own list still counts
    v = ok(app, ['prospects'], {'new': 'Second'})
    assert 'was not used' in said(next(s for s in v['steps'] if s['id'] == 'prospects'))


def test_a_bad_row_on_the_nhl_list(app, monkeypatch):
    club = app.web.clubs['BOS']
    man = next(p for p in club if p['position'] != 'G')
    man['birth'] = ''
    before = app.roster._world.club(man['id'])
    v = ok(app, ['roster', 'ratings'])
    step = next(s for s in v['steps'] if s['id'] == 'roster')
    assert f"{man['first']} {man['last']} (BOS)" in names_in(step, 'no birth date')
    assert app.roster._world.club(man['id']) == before
    again_finds_nothing(app, ['roster', 'ratings'])


def test_one_player_the_ratings_model_cannot_read(app, monkeypatch):
    who = app.roster.team('TOR')['players'][0]
    real = centre_ice._bio_of

    def bio(world, w, p):
        if w == who['id']:
            raise ValueError('odd row')
        return real(world, w, p)
    monkeypatch.setattr(centre_ice, '_bio_of', bio)
    v = ok(app, ['ratings'])
    step = next(s for s in v['steps'] if s['id'] == 'ratings')
    assert step['count'] and who['name'] in names_in(step, 'could not be rated')
    again_finds_nothing(app, ['ratings'])


def test_one_date_the_ages_cannot_move(app):
    who = app.roster.team('TOR')['players'][0]
    set_dates(app, [who['id']], 99, 1, 30)                  # 31 February
    v = ok(app, ['ages'])
    step = next(s for s in v['steps'] if s['id'] == 'ages')
    assert step['count'] > 8000 and who['name'] in names_in(step, 'cannot hold')
    assert born(app, who['id']) == '1999-02-31'
    again_finds_nothing(app, ['ages'])


def test_one_prospect_that_cannot_be_written(app, monkeypatch):
    real = prospect_update._write_prospect
    broken = []

    def write(world, w, prospect, *a, **k):
        if not broken or broken[0] == prospect['prospect_id']:
            broken[:] = [prospect['prospect_id']]
            raise ValueError('odd record')
        return real(world, w, prospect, *a, **k)
    monkeypatch.setattr(prospect_update, '_write_prospect', write)
    v = ok(app, ['prospects'])
    step = next(s for s in v['steps'] if s['id'] == 'prospects')
    assert step['count'] > 100 and len(names_in(step, 'could not be written')) == 1


def test_two_presses_at_once_only_one_run_and_its_report(app, monkeypatch):
    """Two start presses at the same moment: one is refused, and the one that runs keeps its own report."""
    import threading
    from concurrent.futures import ThreadPoolExecutor
    patch = app.ctl.parts['patchall']
    lock, count, captured = threading.Lock(), [0], {}
    started, two, original = threading.Event(), threading.Event(), app.ctl.job

    def wrapped(*a, **k):
        me = threading.get_ident()
        with lock:
            count[0] += 1
            captured[me] = id(patch.report)
            if count[0] == 1:
                started.set()
            else:
                two.set()
        if count[0] == 1:
            two.wait(2.0)
        with lock:
            stored = id(patch.report)
        if captured[me] == stored:          # the press whose report is stored arrives last and loses
            threading.Event().wait(0.3)     # real time: this test's app fixture makes time.sleep a no-op
        return original(*a, **k)

    monkeypatch.setattr(app.ctl, 'job', wrapped)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(app.api.patchall_run, ['ages'], {'new': 'Race'})
        assert started.wait(2.0)
        second = pool.submit(app.api.patchall_run, ['ages'], {'new': 'Race'})
        replies = [first.result(timeout=30), second.result(timeout=30)]
    settle(app.ctl, 60)
    assert sum(1 for r in replies if r == {'ok': True}) == 1, replies
    assert any('error' in r for r in replies), replies
    v = app.view()
    assert v['failed'] is None, v['failed']
    assert v['saved'] is not None, (v['saved'], [(s['id'], s['status'], s['count']) for s in v['steps']], app.ctl.status)
    assert all(s['status'] in ('done', 'skipped') for s in v['steps']), [(s['id'], s['status']) for s in v['steps']]


def test_old_settings_start_with_the_same_cards_ticked(app):
    """An old roster-only player keeps their cards: no ratings and no prospects ticked until they choose them."""
    app.ctl.remember(patchall={}, rosterupdate={'mode': 'roster', 'options': {'ratings': False}},
                     prospectupdate={'enabled': False})
    ticks = {s['id']: s['ticked'] for s in app.view()['steps']}
    assert ticks == {'roster': True, 'ratings': False, 'ages': True, 'prospects': False}, ticks
    app.ctl.remember(patchall={}, rosterupdate={'mode': 'ratings', 'options': {'ratings': True}},
                     prospectupdate={'enabled': True})
    ticks = {s['id']: s['ticked'] for s in app.view()['steps']}
    assert ticks == {'roster': True, 'ratings': True, 'ages': True, 'prospects': True}, ticks
