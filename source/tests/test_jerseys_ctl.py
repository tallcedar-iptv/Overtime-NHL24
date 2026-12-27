"""Suite, Jerseys, Match the game's jerseys: the button reads the game's own database and changes only the open roster."""
import contextlib
from types import SimpleNamespace

import pytest

import nhl24_core as core
from overtime_roster.app import jerseys_ctl, suite_jerseys
from overtime_roster.app.suite_common import SuiteError

GAME = {'lists': b'the game', 'utah': None}


class Ctl:
    """What the part needs of the Controller; a job runs at once."""

    def __init__(self, root):
        self.lock, self.busy, self.said, self.games = contextlib.nullcontext(), None, [], []
        self.kept, self.prefs = [], {}
        self.builds = SimpleNamespace(current=SimpleNamespace(name='Build'))
        self.parts = {'setup': SimpleNamespace(_utah_game_root=lambda build: root)}
        self.session = SimpleNamespace(name='My roster')
        self.made = {'changed': True, 'message': 'The jerseys now match the game: 2 more jersey entries.', 'changes': []}

    def say(self, text, tone='info', *_a):
        self.said.append((text, tone))

    def changed(self, *names):
        pass

    def edit(self, work, tab=None, in_job=False):
        assert tab == 'suite' and in_job
        work(SimpleNamespace(match_jerseys=lambda game, keep=(): (self.games.append(game), self.kept.append(keep)), jersey_lists=lambda: None))
        return self.made

    def job(self, text, work, done, failed, expected=()):
        try:
            result = work()
        except expected as err:
            failed(str(err))
        else:
            done(result)


@pytest.fixture
def ctl(tmp_path):
    return Ctl(str(tmp_path))


@pytest.fixture
def part(ctl, monkeypatch):
    part = jerseys_ctl.JerseysCtl(ctl)
    monkeypatch.setattr(part, '_read', lambda root: GAME)
    monkeypatch.setattr(suite_jerseys, 'added_here', lambda game, mine, marks: set())
    return part


def test_the_games_lists_go_into_the_open_roster(ctl, part):
    assert part.match() is None
    assert ctl.games == [b'the game']
    text, tone = ctl.said[-1]
    assert tone == 'good' and text.startswith('My roster: The jerseys now match') and 'Press Save' in text


def test_nothing_to_do_does_not_ask_for_save(ctl, part):
    ctl.made = {'changed': False, 'message': 'This roster already has the same jerseys as the game.', 'changes': []}
    part.match()
    assert 'Press Save' not in ctl.said[-1][0]


@pytest.mark.parametrize('break_it, why', [
    (lambda c: setattr(c, 'busy', 'Installing'), 'Wait for this'),
    (lambda c: setattr(c, 'session', None), 'Pick a roster'),
    (lambda c: c.parts.update(setup=SimpleNamespace(_utah_game_root=lambda b: '')), 'game folder was not found'),
])
def test_refusals_read_nothing(ctl, part, break_it, why):
    break_it(ctl)
    assert why in part.match()['error'] and ctl.games == []


def test_a_game_that_cannot_be_read_is_said_plainly(ctl, part, monkeypatch):
    def broken(root):
        raise SuiteError('The game database could not be read.')
    monkeypatch.setattr(part, '_read', broken)
    part.match()
    assert ctl.said[-1] == ('The game database could not be read.', 'bad') and part.view()['problem']
    part.roster_changed()
    assert not part.view()['problem']


def test_another_roster_opened_meanwhile_is_left_alone(ctl, part, monkeypatch):
    def slow(root):
        ctl.session = SimpleNamespace(name='Other')
        return GAME
    monkeypatch.setattr(part, '_read', slow)
    part.match()
    assert ctl.games == [] and 'Another roster' in ctl.said[-1][0]


def test_a_refused_edit_is_an_error(ctl, part):
    ctl.made = {'error': 'This roster has no room.'}
    part.match()
    assert ctl.said[-1] == ('This roster has no room.', 'bad')
    assert issubclass(core.EditError, core.CoreError)


def test_utah_is_not_turned_back_to_arizona():
    """The game is stock for a moment after a Revert: a roster with the Utah colours, or a package's list, keeps Utah."""
    from overtime_roster.app.utah_colours import pick_lists

    def lists(*rows):
        return {'xjgw': ((), 1, [b'x']), 'hHbv': ((), 1, list(rows))}
    stock, utah = lists(b'a', b'red', b'c'), lists(b'a', b'blue', b'c')
    assert pick_lists(utah, stock, utah) is utah
    assert pick_lists(lists(b'a', b'n', b'red', b'c'), stock, utah) is utah         # a package's longer list
    assert pick_lists(stock, stock, utah) is stock                                  # the player's roster is Arizona's
    assert pick_lists(utah, stock, None) is stock                                   # nothing to add: the game has its own


def test_jerseys_the_player_added_stay(ctl, part, monkeypatch):
    monkeypatch.setattr(suite_jerseys, 'added_here', lambda game, mine, marks: {(3, 9)})
    part.match()
    assert ctl.games == [GAME['lists']] and ctl.kept == [{(3, 9)}]
