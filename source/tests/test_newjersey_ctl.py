"""The window "Add as a new jersey": its states and what it asks the engine (suite_newjersey.py has tests of its own)."""
import threading
import time

import pytest

from overtime_roster.app import design_ctl, newjersey_ctl as N
from overtime_roster.app.suite_common import SuiteError

FREE = [{'id': 'u:2', 'team': 3, 'team_name': 'Boston', 'art': 1, 'make': 2, 'look': 4, 'style': 'Adidas, style 4', 'slot': 's', 'pic': 'p', 'why': 'No.'},
        {'id': 'u:1', 'team': 3, 'team_name': 'Calgary', 'art': 1, 'make': 2, 'look': 5, 'style': 'Adidas, style 5', 'slot': 's', 'pic': 'q', 'why': ''}]
PLAN = {'name': 'Halifax', 'team_name': 'Calgary', 'roster_name': 'RosterCustom1', 'writes': [{'label': 'Jersey'}], 'stays': ['Pants'], 'warnings': [], 'notes': ['n']}


class Suite:
    def __init__(self):
        self.jersey_game, self.did = {'teams': {5: 1, 3: 1}}, []

    def _jersey_team_name(self, _game, n):
        return {5: 'Calgary', 3: 'Boston'}[n]

    def page(self, name):
        self.did.append(name)

    def jerseys_read(self):
        self.did.append('read')


class Ctl:
    session = type('S', (), {'name': 'RosterCustom1'})

    def __init__(self):
        me = self
        self.pushed, self.logged = [], []
        self.parts = {'suite': Suite(), 'drafts': type('D', (), {'close': lambda _s: me.pushed.append('drafts closed')})()}
        self.host = type('H', (), {'log': lambda _s, text: me.logged.append(text)})()

    def changed(self, *names):
        self.pushed.append(names)

    def goto(self, tab):
        self.pushed.append(tab)


@pytest.fixture
def part(monkeypatch):
    monkeypatch.setattr(design_ctl, 'folder_of', lambda name: 'F:' + name)
    monkeypatch.setattr(N.design_folder, '_read_design', lambda _folder: {'items': [{'slot': 's'}]})
    monkeypatch.setattr(N.suite_texcat, 'classify', lambda _slot: {'team': 'cgy'})
    monkeypatch.setattr(N.suite_texcat, 'team_label', lambda _team: 'Calgary')
    monkeypatch.setattr(N.engine, 'list_free', lambda _suite, _folder: list(FREE))
    monkeypatch.setattr(N.engine, 'plan', lambda *_a: dict(PLAN))
    return N.NewJerseyCtl(Ctl())


def until(part, *states):
    end = time.time() + 5
    while time.time() < end and part.view()['state'] not in states:
        time.sleep(.01)
    assert part.view()['state'] in states, part.view()
    return part.view()


def test_a_swap_is_listed_checked_and_pressed_once(part, monkeypatch):
    rows = [{'id': 'o1', 'slot': 's', 'style': 'Adidas, home', 'title': 'Home', 'pic': 'p', 'why': ''}]
    swap = {'swap': 'o1', 'name': 'Adidas, home', 'team_name': 'Calgary', 'writes': [{'label': 'Jersey'}], 'stays': [], 'warnings': [], 'notes': []}
    monkeypatch.setattr(N.engine, 'list_outfits', lambda _suite, team, _folder: list(rows))
    monkeypatch.setattr(N.engine, 'swap_plan', lambda *_a: dict(swap))
    part.ctl.session = None                                                     # no roster: nothing to add to, a swap works
    part.open('Halifax home')
    assert until(part, 'pick')['free'] == []
    part.outfits(5)
    end = time.time() + 5
    while part.view()['outfits'] is None and time.time() < end:
        time.sleep(.01)
    assert part.view()['outfits'] == [{'id': 'o1', 'style': 'Adidas, home', 'title': 'Home', 'pic': 'p', 'why': ''}]
    part.swap_check('o1', 5)
    plan = until(part, 'ready')['plan']
    assert plan['swap'] and plan['name'] == 'Adidas, home'
    done = []
    monkeypatch.setattr(N.engine, 'apply', lambda _suite, plan: done.append(plan))
    assert part.apply() is None and done == [swap] and part.apply()['error'] and done == [swap]


def test_pick_check_add(part, monkeypatch):
    part.open('Halifax home')
    seen = until(part, 'pick')
    assert [f['id'] for f in seen['free']] == ['u:1', 'u:2'] and [t['label'] for t in seen['teams']] == ['Boston', 'Calgary'] and seen['own'] == 5
    part.check('u:1', 5, 'Halifax', 2, False)
    plan = until(part, 'ready')['plan']
    assert plan['writes'] == ['Jersey'] and plan['roster'] == 'RosterCustom1'
    done = []
    monkeypatch.setattr(N.engine, 'apply', lambda _suite, plan: done.append(plan))
    assert part.apply() is None and done == [PLAN] and part.view()['open'] is False and 'drafts closed' in part.ctl.pushed
    assert part.apply()['error'], 'a plan is used once'


def test_refusals_stay_on_the_page(part, monkeypatch):
    part.ctl.parts['suite'].jersey_game = None
    part.open('x')
    assert until(part, 'unread')['error'] == N.MSG_READ
    part.read_jerseys()
    assert part.ctl.parts['suite'].did == ['jerseys', 'read'] and part.view()['open'] is False
    part.ctl.parts['suite'].jersey_game = {'teams': {5: 1}}
    monkeypatch.setattr(N.engine, 'list_free', lambda *_a: {'error': 'Pick a roster in Settings first.'})
    part.open('x')
    assert until(part, 'refused')['error'].startswith('Pick a roster')
    monkeypatch.setattr(N.engine, 'plan', lambda *_a: {'error': 'Not free.'})
    part.check('u:1', 5, 'n', 2, False)
    assert until(part, 'pick')['error'] == 'Not free.' and part.plan is None and part.apply()['error']


def test_a_fault_ends_the_waiting(part, monkeypatch):
    def broken(*_a):
        raise KeyError('x')
    monkeypatch.setattr(N.engine, 'list_free', broken)
    part.open('x')
    assert until(part, 'refused')['error'] and part.ctl.logged

    def gone(_name):
        raise SuiteError('gone', 'x')
    monkeypatch.setattr(design_ctl, 'folder_of', gone)
    assert part.open('y') == {'error': 'gone'}


def test_an_old_answer_is_not_shown(part, monkeypatch):
    go = []

    def slow(_suite, folder):
        while folder == 'F:first' and not go:
            time.sleep(.01)
        return []
    monkeypatch.setattr(N.engine, 'list_free', slow)
    part.open('first')
    part.close()
    go.append(1)
    time.sleep(.1)
    assert part.view()['open'] is False and part.view()['state'] == ''


def _ready(part):
    part.open('Halifax home')
    until(part, 'pick')
    part.check('u:1', 5, 'Halifax', 2, False)
    until(part, 'ready')


def test_a_second_press_while_the_first_runs_does_not_reach_the_engine(part, monkeypatch):
    """REVIEW-B B01: a double click on "Add it to the game" sent the plan twice, and the refused second one undid the first."""
    _ready(part)
    calls, go = [], threading.Event()

    def slow(_suite, plan):
        calls.append(plan)
        go.wait(5)
    monkeypatch.setattr(N.engine, 'apply', slow)
    first = threading.Thread(target=part.apply)
    first.start()
    end = time.time() + 5
    while not calls and time.time() < end:
        time.sleep(.01)
    second = part.apply()
    go.set()
    first.join(5)
    assert len(calls) == 1 and second == {'error': N.engine.MSG_PLAN_OLD}


def test_a_refused_add_can_be_pressed_again(part, monkeypatch):
    """The engine refused (the game runs, say): the same plan is still there for the next press."""
    _ready(part)
    calls = []
    monkeypatch.setattr(N.engine, 'apply', lambda _suite, plan: calls.append(plan) or ({'error': 'NHL 24 is running.'} if len(calls) == 1 else None))
    assert part.apply() == {'error': 'NHL 24 is running.'} and part.view()['error'] == 'NHL 24 is running.'
    assert part.apply() is None and calls == [PLAN, PLAN] and part.view()['open'] is False


@pytest.mark.parametrize('name', ['..', '../jerseys/Halifax', '/home/someone/Downloads/x', 'C:\\Users\\x', '', None, 7])
def test_only_a_draft_by_its_name_opens(part, name):
    """REVIEW-B B08: the window took any folder, such as one in Downloads, as the design whose pictures go into the game."""
    assert part.open(name) == {'error': 'That draft is not there any more.'} and part.view()['open'] is False
