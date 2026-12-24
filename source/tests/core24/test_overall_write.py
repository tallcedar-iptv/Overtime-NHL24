"""Writing an overall on a made-up world (no save needed): players.write_overall, players.edit, franchise_fix."""
import random

import pytest

from nhl24_core import overall, players
from test_centre_ice_raw import FakeWorld


class CardWorld(FakeWorld):
    """FakeWorld with the bio, club and ability calls a card edit reads."""
    def __init__(self, specs):
        super().__init__(specs)
        self._bio = {}

    def bio(self, w, tag):
        return self._bio.get((w, tag), {'ypBQ': 20, 'sNZW': 80, 'qFnd': 100, 'JKLp': 0, 'Kswi': 0}.get(tag, 0))

    def set_bio(self, w, tag, value):
        self._bio[(w, tag)] = value

    def club_row(self, w):
        return None

    def ability_tags(self):
        return ['JGFa']

    def last(self, w):
        return self._p[w]['last']

    def team_name(self, number):
        return 'Team'


def world_with(pos, rnd=0, overall_=70, group_attrs=None):
    spec = {'id': 1, 'pos': pos, 'overall': overall_}
    w = CardWorld([spec])
    r = random.Random(rnd)
    for key, tag in players.tags(w.group(1)).items():
        w.set_rating(1, tag, r.randint(55, 85))
    w.set_rating(1, 'hFLF', overall_)
    return w


SMALL = ('faceoffs', 'fightingSkill', 'discipline', 'aggression')


@pytest.mark.parametrize('pos', ['LW', 'RW'])
@pytest.mark.parametrize('target', [60, 75, 88])
def test_a_winger_keeps_faceoffs_and_the_small_traits(pos, target):
    w = world_with(pos)
    before = players.attrs_of(w, 1)
    got = players.write_overall(w, 1, target)
    after = players.attrs_of(w, 1)
    assert got == target == w.overall(1) == players.franchise_overall(w, 1)
    assert all(after[k] == before[k] for k in SMALL)
    assert any(after[k] != before[k] for k in after)


def test_a_centre_may_move_faceoffs_only_by_weight_and_goalies_keep_small_traits():
    assert 'faceoffs' not in overall.default_movable('F', 'C')      # weight 0.004: too small to be worth moving
    assert 'faceoffs' not in overall.default_movable('D', 'LD')
    assert all(overall.POSITIVE['F'][k] >= overall.MIN_MOVE for k in overall.default_movable('F', 'C'))
    w = world_with('G')
    before = players.attrs_of(w, 1)
    players.write_overall(w, 1, 82)
    after = players.attrs_of(w, 1)
    assert w.overall(1) == 82 and after['pokeCheck'] == before['pokeCheck']
    assert after['puckplayingFrequency'] == before['puckplayingFrequency']


def test_legend_cards_at_the_clamp_are_not_flagged():
    w = world_with('C', overall_=96)
    for tag in players.tags('F').values():
        w.set_rating(1, tag, 99)
    assert players.franchise_overall(w, 1) == 99 and w.overall(1) == 96
    assert players.franchise_check(w) == []
    w.set_rating(1, 'hFLF', 90)                                      # a hand-edited 90 on those attributes is still flagged
    assert [r['id'] for r in players.franchise_check(w)] == [1]
    low = world_with('C', overall_=60)
    assert [r['id'] for r in players.franchise_check(low)] == [1]    # not at the clamp: flagged as before
