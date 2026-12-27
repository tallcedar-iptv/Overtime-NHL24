"""Patch, Jerseys in this roster: the button reads the game's own database and changes only the open roster."""
import contextlib
from types import SimpleNamespace

import pytest

import nhl24_core as core
from overtime_roster.app import jerseys_ctl
from overtime_roster.app.suite_common import SuiteError


class Ctl:
    """What the part needs of the Controller; a job runs at once."""

    def __init__(self, root):
        self.lock, self.busy, self.said, self.games = contextlib.nullcontext(), None, [], []
        self.builds = SimpleNamespace(current=SimpleNamespace(name='Build'))
        self.parts = {'setup': SimpleNamespace(_utah_game_root=lambda build: root)}
        self.session = SimpleNamespace(name='My roster')
        self.made = {'changed': True, 'message': 'The jerseys now match the game: 2 more jersey entries.', 'changes': []}

    def say(self, text, tone='info', *_a):
        self.said.append((text, tone))

    def changed(self, *names):
        pass

    def edit(self, work, tab=None, in_job=False):
        assert tab == 'patch' and in_job
        work(SimpleNamespace(match_jerseys=self.games.append))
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
    monkeypatch.setattr(part, '_read', lambda root: b'the game')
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
        return b'the game'
    monkeypatch.setattr(part, '_read', slow)
    part.match()
    assert ctl.games == [] and 'Another roster' in ctl.said[-1][0]


def test_a_refused_edit_is_an_error(ctl, part):
    ctl.made = {'error': 'This roster has no room.'}
    part.match()
    assert ctl.said[-1] == ('This roster has no room.', 'bad')
    assert issubclass(core.EditError, core.CoreError)
