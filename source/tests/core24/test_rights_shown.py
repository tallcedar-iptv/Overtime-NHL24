"""The NHL club that holds a player's rights, as the Roster tab shows it (players.rights_club): display only."""
import types

import pytest

from nhl24_core import players

LEAGUES = {0: 'free', 111: 'ohl', 160: 'shl', 289: 'classic'}


class World:
    """One player on `club` whose rights field says `owner`."""
    def __init__(self, club, owner):
        self._club, self._owner = club, owner

    def club(self, _w):
        return self._club

    def bio(self, _w, tag):
        assert tag == 'dbBW'
        return self._owner

    def league(self, number):
        return types.SimpleNamespace(key='nhl' if 1 <= number <= 32 else 'ahl' if 37 <= number <= 68 else LEAGUES[number])


@pytest.mark.parametrize('club, owner, shown', [
    (111, 11, 11),          # Michael Hage: Ottawa of the OHL, Detroit's
    (160, 23, 23),          # Utah's in Sweden
    (111, 0, 0),            # nobody's
    (111, 40, 0),           # no NHL club: not guessed
    (11, 11, 0), (45, 11, 0),   # on an NHL club, on its AHL club: he has signed
    (0, 11, 0),             # a free agent
    (289, 11, 0)])          # an all-time team
def test_only_outside_the_nhl_and_the_ahl_and_only_an_nhl_club(club, owner, shown):
    assert players.rights_club(World(club, owner), 1) == shown


def test_on_a_real_roster(roster):
    """The game's own players carry the field too: outside the NHL and the AHL it is an NHL club or nothing."""
    world, seen = roster._world, 0
    for w in world.at:
        club = world.club(w)
        if club > players.AHL_LAST:
            assert 0 <= world.bio(w, 'dbBW') <= 32
        p = players.row(world, w)
        assert bool(p['rights']) == bool(players.rights_club(world, w))
        if p['rights']:
            seen += 1
            assert p['parent'] and p['team'] > players.AHL_LAST
    assert seen > 100
    held = next(w for w in world.at if players.rights_club(world, w) == 23)
    roster.set_utah_display(True)
    assert players.row(world, held)['rights'] == 'Utah'
